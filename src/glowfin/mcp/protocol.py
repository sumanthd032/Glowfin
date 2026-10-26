"""The Model Context Protocol over stdio: JSON-RPC 2.0, one message per line.

The client starts the server, sends ``initialize`` (the server answers with the protocol version
both understand, its capabilities and how to use its tools), then ``tools/list`` and
``tools/call``. Tool calls run concurrently; ``notifications/cancelled`` stops one, and a call
that carries a progress token gets ``notifications/progress`` while it runs. A tool's failure
is returned as a result with ``isError`` (the model reads it and can correct itself), not as a
protocol error.

Stdout carries protocol messages only: :func:`run_stdio` points the process's own stdout at
stderr before anything else runs, so a stray print or a library's progress bar can't corrupt
the stream. Clients show stderr in their logs.

The server asks the client one thing: its roots (the workspace folders it has open), when the
client offers them, so "this repository" means the project the user is working in even when
the client started the server somewhere else.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import os
import sys
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from glowfin.utils.logger import get_logger

logger = get_logger("mcp")

# Newest first. A client asking for one of these gets it; any other gets the newest, and the
# client decides whether it can work with that.
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
# Tool results carry ``structuredContent`` from this version on.
STRUCTURED_SINCE = "2025-06-18"

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

Send = Callable[[dict[str, Any]], Awaitable[None]]


class ToolError(Exception):
    """A tool couldn't do what was asked; the message tells the model why and what to do."""


class RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class ToolResult:
    """What a tool returns: ``text`` for the model to read, and the same as ``data`` for
    clients that use structured results."""

    text: str
    data: dict[str, Any] | None = None
    is_error: bool = False


class Progress:
    """Reports a tool's progress, when the client asked for it with a progress token. Values
    only ever increase, as the protocol requires, and a new message goes out at once while
    updates to the same one are sent at most every :attr:`interval` seconds."""

    interval = 0.5

    def __init__(self, send: Send | None = None, token: str | int | None = None) -> None:
        self._send = send
        self._token = token
        self._last = 0.0
        self._sent_at = 0.0
        self._stage = ""

    async def __call__(self, done: float, total: float | None = None, message: str = "") -> None:
        if self._send is None or self._token is None:
            return
        now = time.monotonic()
        stage = message.split(" (", 1)[0]
        if stage == self._stage and now - self._sent_at < self.interval:
            return
        self._stage, self._sent_at = stage, now
        value = float(done) if done > self._last else self._last + 0.001
        self._last = value
        params: dict[str, Any] = {"progressToken": self._token, "progress": value}
        if total is not None and total >= value:
            params["total"] = float(total)
        if message:
            params["message"] = message
        await self._send({"jsonrpc": "2.0", "method": "notifications/progress", "params": params})


@dataclass
class Tool:
    """A tool the server offers. ``read_only``: it changes nothing outside Glowfin's own data;
    ``open_world``: it may reach outside this machine (the configured LLM provider, GitHub, a
    clone URL)."""

    name: str
    title: str
    description: str
    input_schema: dict[str, Any]
    run: Callable[[dict[str, Any], Progress], Awaitable[ToolResult]]
    read_only: bool = True
    open_world: bool = False

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": self.input_schema,
            "annotations": {
                "title": self.title,
                "readOnlyHint": self.read_only,
                "destructiveHint": False,
                "idempotentHint": self.read_only,
                "openWorldHint": self.open_world,
            },
        }


_TYPES: dict[str, Callable[[Any], bool]] = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, int | float) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
}


def invalid_arguments(args: Any, schema: dict[str, Any]) -> str | None:
    """Why ``args`` don't fit ``schema`` (the JSON Schema subset the tools use), or ``None``."""
    if not isinstance(args, dict):
        return "the arguments must be an object"
    properties: dict[str, dict[str, Any]] = schema.get("properties", {})
    for name in schema.get("required", []):
        if args.get(name) in (None, ""):
            return f"`{name}` is required"
    for name, value in args.items():
        spec = properties.get(name)
        if spec is None:
            if schema.get("additionalProperties") is False:
                known = ", ".join(f"`{p}`" for p in properties) or "none"
                return f"there is no argument `{name}` (arguments: {known})"
            continue
        if value is None:
            continue
        kind = spec.get("type", "")
        if kind in _TYPES and not _TYPES[kind](value):
            article = "an" if kind == "integer" else "a"
            return f"`{name}` must be {article} {kind}"
        if "enum" in spec and value not in spec["enum"]:
            return f"`{name}` must be one of {', '.join(map(str, spec['enum']))}"
        if kind in ("integer", "number"):
            if "minimum" in spec and value < spec["minimum"]:
                return f"`{name}` must be at least {spec['minimum']}"
            if "maximum" in spec and value > spec["maximum"]:
                return f"`{name}` must be at most {spec['maximum']}"
        if kind == "string" and len(value) > spec.get("maxLength", len(value)):
            return f"`{name}` must be at most {spec['maxLength']} characters"
    return None


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def root_paths(roots: Any) -> list[Path]:
    """The local folders among a ``roots/list`` result's ``file://`` URIs."""
    folders = []
    for root in roots if isinstance(roots, list) else []:
        uri = root.get("uri") if isinstance(root, dict) else None
        parsed = urlparse(uri) if isinstance(uri, str) else None
        if parsed is not None and parsed.scheme == "file":
            path = unquote(parsed.path)
            if len(path) > 2 and path[0] == "/" and path[2] == ":":  # file:///C:/work on Windows
                path = path[1:]
            folders.append(Path(path))
    return folders


class Server:
    """One client's session: answers its requests and runs its tool calls."""

    shutdown_grace = 10.0

    def __init__(
        self,
        tools: list[Tool],
        *,
        name: str,
        version: str,
        title: str = "",
        instructions: str = "",
        write: Callable[[bytes], None],
    ) -> None:
        self.tools = {tool.name: tool for tool in tools}
        self.info = {"name": name, "title": title or name, "version": version}
        self.instructions = instructions
        self.protocol = PROTOCOL_VERSIONS[0]
        self.client: dict[str, Any] = {}
        self.capabilities: dict[str, Any] = {}  # the client's
        self.roots: list[Path] | None = None  # the client's workspace folders, if it says
        self._write = write
        self._lock = asyncio.Lock()
        self._running: dict[Any, asyncio.Task[None]] = {}
        self._asked: dict[str, asyncio.Future[Any]] = {}
        self._ids = itertools.count(1)
        self._background: set[asyncio.Task[Any]] = set()

    async def send(self, message: dict[str, Any]) -> None:
        line = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
        async with self._lock:
            await asyncio.to_thread(self._write, line)

    async def request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        """Ask the client something and wait for its answer (:class:`RpcError` if it fails)."""
        request_id = f"glowfin-{next(self._ids)}"
        answer: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._asked[request_id] = answer
        message: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            message["params"] = params
        try:
            await self.send(message)
            return await answer
        finally:
            self._asked.pop(request_id, None)

    async def serve(self, lines: asyncio.Queue[bytes | None]) -> None:
        """Handle messages until the client closes its end. Calls still running then get
        :attr:`shutdown_grace` seconds to send their results; the rest are cancelled (an
        indexing run stops cleanly at its next step)."""
        while (raw := await lines.get()) is not None:
            if raw.strip():
                await self.receive(raw)
        for future in self._asked.values():
            future.cancel()  # no answer can arrive any more
        if self._running:
            await asyncio.wait(list(self._running.values()), timeout=self.shutdown_grace)
        left = [*self._running.values(), *self._background]
        for task in left:
            task.cancel()
        await asyncio.gather(*left, return_exceptions=True)

    async def receive(self, raw: bytes | str) -> None:
        try:
            message = json.loads(raw)
        except ValueError:
            await self.send(_error(None, PARSE_ERROR, "Parse error: not valid JSON"))
            return
        if isinstance(message, list):  # a batch (protocol 2025-03-26): one array of responses
            if not message:
                await self.send(_error(None, INVALID_REQUEST, "Empty batch"))
                return
            replies = [r for item in message if (r := await self._handle(item)) is not None]
            if replies:
                line = json.dumps(replies, ensure_ascii=False, separators=(",", ":")).encode()
                async with self._lock:
                    await asyncio.to_thread(self._write, line + b"\n")
            return
        if (
            isinstance(message, dict)
            and message.get("method") == "tools/call"
            and "id" in message
            and message["id"] not in self._running
        ):
            # Tool calls run alongside other requests, and can be cancelled.
            request_id = message["id"]
            task = asyncio.create_task(self._reply(message))
            self._running[request_id] = task
            task.add_done_callback(lambda _t: self._running.pop(request_id, None))
            return
        await self._reply(message)

    async def _reply(self, message: Any) -> None:
        response = await self._handle(message)
        if response is not None:
            await self.send(response)

    async def _handle(self, message: Any) -> dict[str, Any] | None:
        """The response to one message (``None`` for notifications and responses)."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            request_id = message.get("id") if isinstance(message, dict) else None
            return _error(request_id, INVALID_REQUEST, "Invalid request: not JSON-RPC 2.0")
        method = message.get("method")
        if not isinstance(method, str):
            self._answered(message)
            return None
        params = message.get("params") or {}
        if not isinstance(params, dict):
            if "id" not in message:
                return None
            return _error(message["id"], INVALID_PARAMS, "Invalid params: must be an object")
        if "id" not in message:
            self._notified(method, params)
            return None
        request_id = message["id"]
        try:
            result = await self._method(method, params)
        except RpcError as exc:
            return _error(request_id, exc.code, exc.message)
        except asyncio.CancelledError:
            return None  # cancelled by the client: no response is expected
        except Exception:
            logger.exception("MCP request %s failed", method)
            return _error(request_id, INTERNAL_ERROR, f"Internal error in {method}")
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _answered(self, message: dict[str, Any]) -> None:
        """The client's response to one of :meth:`request`'s questions."""
        answer = self._asked.get(message.get("id"))  # type: ignore[arg-type]
        if answer is None or answer.done():
            return
        if "error" in message:
            error = message["error"] if isinstance(message["error"], dict) else {}
            answer.set_exception(
                RpcError(int(error.get("code", INTERNAL_ERROR)), str(error.get("message", "")))
            )
        else:
            answer.set_result(message.get("result"))

    def _notified(self, method: str, params: dict[str, Any]) -> None:
        if method == "notifications/cancelled":
            task = self._running.get(params.get("requestId"))
            if task is not None:
                logger.info("Cancelled by the client: %s", params.get("reason") or "no reason")
                task.cancel()
        elif method in ("notifications/initialized", "notifications/roots/list_changed"):
            if "roots" in (self.capabilities or {}):
                task = asyncio.create_task(self._fetch_roots())
                self._background.add(task)
                task.add_done_callback(self._background.discard)

    async def _fetch_roots(self) -> None:
        try:
            result = await asyncio.wait_for(self.request("roots/list"), timeout=10)
        except (RpcError, TimeoutError) as exc:
            logger.info("The client didn't list its roots: %s", exc)
            return
        self.roots = root_paths((result or {}).get("roots"))
        logger.info("Client roots: %s", ", ".join(map(str, self.roots)) or "none")

    async def _method(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "initialize":
            return self._initialize(params)
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": [tool.describe() for tool in self.tools.values()]}
        if method == "tools/call":
            return await self._call(params)
        raise RpcError(METHOD_NOT_FOUND, f"Method not found: {method}")

    def _initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        requested = params.get("protocolVersion")
        self.protocol = requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
        self.client = params.get("clientInfo") or {}
        self.capabilities = params.get("capabilities") or {}
        logger.info(
            "MCP client %s %s, protocol %s",
            self.client.get("name", "?"),
            self.client.get("version", ""),
            self.protocol,
        )
        result: dict[str, Any] = {
            "protocolVersion": self.protocol,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": self.info,
        }
        if self.instructions:
            result["instructions"] = self.instructions
        return result

    async def _call(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        tool = self.tools.get(name) if isinstance(name, str) else None
        if tool is None:
            raise RpcError(INVALID_PARAMS, f"Unknown tool: {name}")
        args = params.get("arguments") or {}
        problem = invalid_arguments(args, tool.input_schema)
        if problem:
            return self._result(ToolResult(f"Invalid arguments for {name}: {problem}.", None, True))
        token = (params.get("_meta") or {}).get("progressToken")
        try:
            result = await tool.run(args, Progress(self.send, token))
        except ToolError as exc:
            result = ToolResult(str(exc), None, True)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Tool %s failed", name)
            result = ToolResult(f"{name} failed: {exc}", None, True)
        return self._result(result)

    def _result(self, result: ToolResult) -> dict[str, Any]:
        out: dict[str, Any] = {
            "content": [{"type": "text", "text": result.text}],
            "isError": result.is_error,
        }
        if result.data is not None and self.protocol >= STRUCTURED_SINCE:
            out["structuredContent"] = result.data
        return out


def run_stdio(make_server: Callable[[Callable[[bytes], None]], Server]) -> None:
    """Serve one client on stdin and stdout until it closes stdin."""
    sys.stdout.flush()
    channel = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())  # anything else printed goes to stderr
    source = sys.stdin.buffer

    def write(line: bytes) -> None:
        channel.write(line)
        channel.flush()

    async def main() -> None:
        loop = asyncio.get_running_loop()
        lines: asyncio.Queue[bytes | None] = asyncio.Queue()

        def read() -> None:
            try:
                for line in iter(source.readline, b""):
                    loop.call_soon_threadsafe(lines.put_nowait, line)
            finally:
                loop.call_soon_threadsafe(lines.put_nowait, None)

        threading.Thread(target=read, name="mcp-stdin", daemon=True).start()
        await make_server(write).serve(lines)

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    finally:
        try:
            channel.close()
        except OSError:
            pass
