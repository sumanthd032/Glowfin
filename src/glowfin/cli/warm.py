"""Answer through a running ``glowfin serve`` when there is one.

A server keeps the search and checking models loaded, so ``glowfin ask`` reaches the LLM in a
fraction of a second instead of loading them itself. The server is used only when it runs the
same Glowfin version on the same data folder; otherwise the CLI answers in its own process.
``GLOWFIN_SERVER_URL`` points at a server on another port (default ``http://127.0.0.1:8000``).
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from glowfin.config import Config

DEFAULT_URL = "http://127.0.0.1:8000"


class ServerError(RuntimeError):
    """The server refused the request (the message is user-facing)."""


def _headers(config: Config) -> dict[str, str]:
    headers = {"Accept": "text/event-stream"}
    if config.api_token is not None:
        headers["Authorization"] = f"Bearer {config.api_token.get_secret_value()}"
    return headers


def find_server(config: Config) -> str | None:
    """The URL of a running server that can answer for this CLI, or ``None``."""
    import httpx

    from glowfin import __version__
    from glowfin.storage.paths import data_fingerprint

    url = os.environ.get("GLOWFIN_SERVER_URL", DEFAULT_URL).rstrip("/")
    try:
        response = httpx.get(f"{url}/api/health", headers=_headers(config), timeout=0.5)
        data = response.json() if response.status_code == 200 else {}
    except (httpx.HTTPError, ValueError):
        return None
    same = (
        isinstance(data, dict)
        and data.get("name") == "Glowfin"
        and data.get("version") == __version__
        and data.get("data") == data_fingerprint(config.data_dir)
    )
    return url if same else None


async def parse_sse(lines: AsyncIterator[str]) -> AsyncIterator[dict[str, str]]:
    """Server-sent events from a stream of lines, as ``{"event", "data"}`` dicts."""
    event: str | None = None
    data: list[str] = []
    async for line in lines:
        if not line:
            if event is not None:
                yield {"event": event, "data": "\n".join(data)}
            event, data = None, []
        elif line.startswith(":"):
            continue  # keep-alive comment
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
    if event is not None:
        yield {"event": event, "data": "\n".join(data)}


async def server_events(
    url: str, config: Config, repo_id: str, body: dict[str, Any]
) -> AsyncIterator[dict[str, str]]:
    """Stream ``/ask`` events from the server, like :func:`glowfin.api.engine.answer_events`."""
    import httpx

    async with (
        httpx.AsyncClient(timeout=httpx.Timeout(10.0, read=None)) as client,
        client.stream(
            "POST", f"{url}/api/repos/{repo_id}/ask", json=body, headers=_headers(config)
        ) as response,
    ):
        if response.status_code != 200:
            await response.aread()
            try:
                detail = response.json().get("detail")
            except ValueError:
                detail = None
            raise ServerError(str(detail or f"The server answered {response.status_code}."))
        async for event in parse_sse(response.aiter_lines()):
            yield event
