"""``glowfin mcp`` as a client starts it: a child process speaking JSON-RPC on stdin/stdout."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path


def test_glowfin_mcp_speaks_the_protocol_on_stdout_only(tmp_path: Path) -> None:
    messages = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "pytest", "version": "1"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        # Checked before any model or index is loaded, so this needs neither.
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "read_code"}},
        {"jsonrpc": "2.0", "id": 4, "method": "ping"},
    ]
    env = {
        **os.environ,
        "GLOWFIN_DATA_DIR": str(tmp_path / "data"),
        "GLOWFIN_LOG_LEVEL": "INFO",
        "NO_COLOR": "1",
    }
    started = time.monotonic()
    done = subprocess.run(
        [sys.executable, "-c", "from glowfin.cli import main; main()", "mcp"],
        input="".join(json.dumps(m) + "\n" for m in messages),
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=env,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert time.monotonic() - started < 30
    replies = [json.loads(line) for line in done.stdout.splitlines()]  # nothing but JSON
    by_id = {r["id"]: r for r in replies}
    assert sorted(by_id) == [1, 2, 3, 4]
    assert by_id[1]["result"]["protocolVersion"] == "2025-06-18"
    assert by_id[1]["result"]["serverInfo"]["name"] == "glowfin"
    assert len(by_id[2]["result"]["tools"]) == 9
    assert by_id[3]["result"]["isError"] is True
    assert "`path` is required" in by_id[3]["result"]["content"][0]["text"]
    assert by_id[4]["result"] == {}
    assert "MCP client pytest 1, protocol 2025-06-18" in done.stderr  # logs go to stderr
