"""The MCP protocol layer: lifecycle, tool calls, errors, batches, cancellation, progress, roots."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from glowfin.mcp import protocol
from glowfin.mcp.protocol import (
    PROTOCOL_VERSIONS,
    Progress,
    RpcError,
    Server,
    Tool,
    ToolError,
    ToolResult,
    invalid_arguments,
    root_paths,
)

SCHEMA = {
    "type": "object",
    "properties": {
        "query": {"type": "string", "maxLength": 10},
        "limit": {"type": "integer", "minimum": 1, "maximum": 5},
        "mode": {"type": "string", "enum": ["fast", "deep"]},
        "deep": {"type": "boolean"},
    },
    "required": ["query"],
    "additionalProperties": False,
}


class Wire:
    """The client's side of stdout: every message the server wrote."""

    def __init__(self) -> None:
        self.messages: list[Any] = []

    def write(self, line: bytes) -> None:
        assert line.endswith(b"\n") and line.count(b"\n") == 1
        self.messages.append(json.loads(line))

    def by_id(self, request_id: Any) -> dict[str, Any]:
        found = [m for m in self.messages if isinstance(m, dict) and m.get("id") == request_id]
        assert len(found) == 1, self.messages
        return found[0]


async def echo(args: dict[str, Any], progress: Progress) -> ToolResult:
    await progress(1, 2, "Echoing")
    return ToolResult(f"echo {args['query']}", {"query": args["query"]})


async def fails(args: dict[str, Any], progress: Progress) -> ToolResult:
    raise ToolError("The repository isn't indexed. Call index_repository.")


async def crashes(args: dict[str, Any], progress: Progress) -> ToolResult:
    raise RuntimeError("boom")


def make_server(*extra: Tool) -> tuple[Server, Wire]:
    wire = Wire()
    tools = [
        Tool("echo", "Echo", "Says it back.", SCHEMA, echo),
        Tool("fails", "Fails", "Always fails.", {"type": "object"}, fails),
        Tool("crashes", "Crashes", "Has a bug.", {"type": "object"}, crashes, read_only=False),
        *extra,
    ]
    server = Server(
        tools, name="glowfin", version="9.9", instructions="Use echo.", write=wire.write
    )
    return server, wire


def request(request_id: Any, method: str, params: Any = None) -> str:
    message: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    return json.dumps(message)


async def initialize(server: Server, version: str = "2025-06-18", **capabilities: Any) -> None:
    await server.receive(
        request(
            0,
            "initialize",
            {
                "protocolVersion": version,
                "capabilities": capabilities,
                "clientInfo": {"name": "test", "version": "1"},
            },
        )
    )


async def call(server: Server, request_id: Any, name: str, args: Any = None, **meta: Any) -> None:
    params: dict[str, Any] = {"name": name, "arguments": args if args is not None else {}}
    if meta:
        params["_meta"] = meta
    await server.receive(request(request_id, "tools/call", params))
    await asyncio.gather(*list(server._running.values()))


# --- lifecycle ---------------------------------------------------------------------------------


async def test_initialize_echoes_a_supported_version() -> None:
    server, wire = make_server()
    await initialize(server, "2025-03-26")
    result = wire.by_id(0)["result"]
    assert result["protocolVersion"] == "2025-03-26"
    assert result["capabilities"] == {"tools": {"listChanged": False}}
    assert result["serverInfo"] == {"name": "glowfin", "title": "glowfin", "version": "9.9"}
    assert result["instructions"] == "Use echo."
    assert server.client == {"name": "test", "version": "1"}


async def test_initialize_offers_the_newest_version_for_an_unknown_one() -> None:
    server, wire = make_server()
    await initialize(server, "1999-01-01")
    assert wire.by_id(0)["result"]["protocolVersion"] == PROTOCOL_VERSIONS[0]


async def test_ping_and_unknown_methods() -> None:
    server, wire = make_server()
    await server.receive(request(1, "ping"))
    await server.receive(request(2, "resources/list"))
    assert wire.by_id(1)["result"] == {}
    assert wire.by_id(2)["error"]["code"] == protocol.METHOD_NOT_FOUND


async def test_malformed_messages_get_json_rpc_errors() -> None:
    server, wire = make_server()
    await server.receive(b"{not json")
    await server.receive(json.dumps({"id": 3, "method": "ping"}))  # no "jsonrpc"
    await server.receive(request(4, "ping", ["not", "an", "object"]))
    assert wire.messages[0]["error"]["code"] == protocol.PARSE_ERROR
    assert wire.messages[0]["id"] is None
    assert wire.by_id(3)["error"]["code"] == protocol.INVALID_REQUEST
    assert wire.by_id(4)["error"]["code"] == protocol.INVALID_PARAMS


async def test_notifications_and_stray_responses_get_no_reply() -> None:
    server, wire = make_server()
    await server.receive(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}))
    await server.receive(json.dumps({"jsonrpc": "2.0", "id": "nobody-asked", "result": {}}))
    assert wire.messages == []


async def test_batches_are_answered_in_one_array() -> None:
    server, wire = make_server()
    batch = [
        json.loads(request(1, "ping")),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        json.loads(request(2, "nope")),
    ]
    await server.receive(json.dumps(batch))
    await server.receive("[]")
    replies = wire.messages[0]
    assert isinstance(replies, list) and [r["id"] for r in replies] == [1, 2]
    assert "result" in replies[0] and replies[1]["error"]["code"] == protocol.METHOD_NOT_FOUND
    assert wire.messages[1]["error"]["code"] == protocol.INVALID_REQUEST


# --- tools -------------------------------------------------------------------------------------


async def test_tools_list_describes_each_tool_with_annotations() -> None:
    server, wire = make_server()
    await server.receive(request(1, "tools/list"))
    tools = {t["name"]: t for t in wire.by_id(1)["result"]["tools"]}
    assert list(tools) == ["echo", "fails", "crashes"]
    assert tools["echo"]["inputSchema"] == SCHEMA
    assert tools["echo"]["annotations"] == {
        "title": "Echo",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    }
    assert tools["crashes"]["annotations"]["readOnlyHint"] is False


@pytest.mark.parametrize(
    ("version", "structured"), [("2025-11-25", True), ("2025-06-18", True), ("2025-03-26", False)]
)
async def test_structured_content_only_from_2025_06_18(version: str, structured: bool) -> None:
    server, wire = make_server()
    await initialize(server, version)
    await call(server, 1, "echo", {"query": "hi"})
    result = wire.by_id(1)["result"]
    assert result["content"] == [{"type": "text", "text": "echo hi"}]
    assert result["isError"] is False
    assert ("structuredContent" in result) is structured
    if structured:
        assert result["structuredContent"] == {"query": "hi"}


async def test_unknown_tool_is_a_protocol_error() -> None:
    server, wire = make_server()
    await call(server, 1, "delete_everything")
    assert wire.by_id(1)["error"]["code"] == protocol.INVALID_PARAMS
    assert "delete_everything" in wire.by_id(1)["error"]["message"]


async def test_invalid_arguments_are_a_tool_error_the_model_can_read() -> None:
    server, wire = make_server()
    await call(server, 1, "echo", {"query": 5})
    result = wire.by_id(1)["result"]
    assert result["isError"] is True
    assert result["content"][0]["text"] == "Invalid arguments for echo: `query` must be a string."


async def test_tool_failures_become_error_results() -> None:
    server, wire = make_server()
    await call(server, 1, "fails")
    await call(server, 2, "crashes")
    assert wire.by_id(1)["result"]["isError"] is True
    assert "index_repository" in wire.by_id(1)["result"]["content"][0]["text"]
    assert wire.by_id(2)["result"] == {
        "content": [{"type": "text", "text": "crashes failed: boom"}],
        "isError": True,
    }


async def test_progress_goes_to_the_callers_token() -> None:
    server, wire = make_server()
    await call(server, 1, "echo", {"query": "hi"}, progressToken="tok")
    progress = [m for m in wire.messages if m.get("method") == "notifications/progress"]
    assert progress == [
        {
            "jsonrpc": "2.0",
            "method": "notifications/progress",
            "params": {"progressToken": "tok", "progress": 1.0, "total": 2.0, "message": "Echoing"},
        }
    ]
    assert wire.messages[-1]["id"] == 1  # the result comes after its progress


async def test_calls_without_a_token_get_no_progress() -> None:
    server, wire = make_server()
    await call(server, 1, "echo", {"query": "hi"})
    assert [m.get("id") for m in wire.messages] == [1]


async def test_a_cancelled_call_gets_no_response() -> None:
    started = asyncio.Event()
    interrupted = asyncio.Event()

    async def slow(args: dict[str, Any], progress: Progress) -> ToolResult:
        started.set()
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            interrupted.set()
            raise
        return ToolResult("too late")

    server, wire = make_server(Tool("slow", "Slow", "Takes a while.", {"type": "object"}, slow))
    await server.receive(request(7, "tools/call", {"name": "slow", "arguments": {}}))
    task = server._running[7]
    await started.wait()
    await server.receive(request(8, "ping"))  # other requests are answered meanwhile
    cancel = {"requestId": 7, "reason": "user pressed stop"}
    await server.receive(
        json.dumps({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": cancel})
    )
    await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 5)
    assert interrupted.is_set()
    assert [m.get("id") for m in wire.messages] == [8]
    assert 7 not in server._running


async def test_closing_stdin_lets_quick_calls_answer_and_stops_slow_ones() -> None:
    started = asyncio.Event()
    stopped = asyncio.Event()

    async def forever(args: dict[str, Any], progress: Progress) -> ToolResult:
        started.set()
        try:
            await asyncio.sleep(60)
        finally:
            stopped.set()
        return ToolResult("never")

    async def quick(args: dict[str, Any], progress: Progress) -> ToolResult:
        await asyncio.sleep(0.05)
        return ToolResult("in time")

    server, wire = make_server(
        Tool("forever", "F", "Never ends.", {"type": "object"}, forever),
        Tool("quick", "Q", "Ends soon.", {"type": "object"}, quick),
    )
    server.shutdown_grace = 0.3
    lines: asyncio.Queue[bytes | None] = asyncio.Queue()
    serving = asyncio.create_task(server.serve(lines))
    lines.put_nowait(request(1, "tools/call", {"name": "forever"}).encode() + b"\n")
    lines.put_nowait(request(2, "tools/call", {"name": "quick"}).encode() + b"\n")
    await asyncio.wait_for(started.wait(), 5)
    lines.put_nowait(None)
    await asyncio.wait_for(serving, 5)
    assert stopped.is_set()
    assert [m["id"] for m in wire.messages] == [2]
    assert wire.by_id(2)["result"]["content"][0]["text"] == "in time"


# --- progress ----------------------------------------------------------------------------------


async def test_progress_is_throttled_per_stage_and_always_increases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message["params"])

    clock = [100.0]
    monkeypatch.setattr(protocol.time, "monotonic", lambda: clock[0])
    progress = Progress(send, 9)
    await progress(1, 10, "Embedding (1/10)")
    await progress(2, 10, "Embedding (2/10)")  # same stage, too soon: dropped
    clock[0] += 0.6
    await progress(3, 10, "Embedding (3/10)")
    await progress(0, None, "Storing")  # a new stage goes out at once, never going back
    await progress(1, 0.5, "Done")  # a total below the value is left out
    assert [p["message"] for p in sent] == [
        "Embedding (1/10)",
        "Embedding (3/10)",
        "Storing",
        "Done",
    ]
    values = [p["progress"] for p in sent]
    assert values == sorted(values) and len(set(values)) == len(values)
    assert values[:2] == [1.0, 3.0]
    assert sent[0]["total"] == 10.0 and "total" not in sent[2] and "total" not in sent[3]
    assert all(p["progressToken"] == 9 for p in sent)


async def test_progress_without_a_token_is_silent() -> None:
    sent: list[Any] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await Progress(send, None)(1, 2, "x")
    await Progress(None, "t")(1, 2, "x")
    assert sent == []


# --- roots -------------------------------------------------------------------------------------


async def test_roots_are_asked_for_when_the_client_offers_them() -> None:
    server, wire = make_server()
    await initialize(server, roots={"listChanged": True})
    await server.receive(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}))
    await asyncio.sleep(0.05)
    asked = wire.messages[-1]
    assert asked["method"] == "roots/list" and asked["id"].startswith("glowfin-")
    roots = [{"uri": "file:///home/me/my%20project", "name": "p"}, {"uri": "https://x.org/r"}]
    await server.receive(
        json.dumps({"jsonrpc": "2.0", "id": asked["id"], "result": {"roots": roots}})
    )
    await asyncio.gather(*server._background)
    assert server.roots == [Path("/home/me/my project")]


async def test_roots_are_not_asked_for_without_the_capability() -> None:
    server, wire = make_server()
    await initialize(server)
    await server.receive(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}))
    await asyncio.sleep(0.05)
    assert [m.get("id") for m in wire.messages] == [0]
    assert server.roots is None


async def test_a_client_error_answers_the_request_with_rpc_error() -> None:
    server, wire = make_server()
    asking = asyncio.create_task(server.request("roots/list"))
    await asyncio.sleep(0.05)
    asked = wire.messages[-1]
    error = {"code": -32601, "message": "Roots not supported"}
    await server.receive(json.dumps({"jsonrpc": "2.0", "id": asked["id"], "error": error}))
    with pytest.raises(RpcError) as caught:
        await asking
    assert caught.value.code == -32601 and caught.value.message == "Roots not supported"
    assert server._asked == {}


def test_root_paths_keeps_local_folders_only() -> None:
    roots = [
        {"uri": "file:///srv/code"},
        {"uri": "file:///C:/Users/me/work"},  # Windows
        {"uri": "file:///tmp/a%23b"},
        {"uri": "http://example.com/x"},
        {"name": "no uri"},
        "junk",
    ]
    assert root_paths(roots) == [Path("/srv/code"), Path("C:/Users/me/work"), Path("/tmp/a#b")]
    assert root_paths(None) == []


# --- argument checks ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        ({"query": "ok"}, None),
        ({"query": "ok", "limit": 3, "mode": "deep", "deep": True}, None),
        ({"query": "ok", "limit": None}, None),
        ([], "the arguments must be an object"),
        ({}, "`query` is required"),
        ({"query": ""}, "`query` is required"),
        ({"query": "x" * 11}, "`query` must be at most 10 characters"),
        ({"query": "ok", "limit": "3"}, "`limit` must be an integer"),
        ({"query": "ok", "limit": True}, "`limit` must be an integer"),
        ({"query": "ok", "limit": 0}, "`limit` must be at least 1"),
        ({"query": "ok", "limit": 6}, "`limit` must be at most 5"),
        ({"query": "ok", "mode": "slow"}, "`mode` must be one of fast, deep"),
        ({"query": "ok", "deep": 1}, "`deep` must be a boolean"),
        (
            {"query": "ok", "qeury": "typo"},
            "there is no argument `qeury` (arguments: `query`, `limit`, `mode`, `deep`)",
        ),
    ],
)
def test_invalid_arguments(args: Any, problem: str | None) -> None:
    assert invalid_arguments(args, SCHEMA) == problem
