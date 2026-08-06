"""Errors that reach a real boundary (LLM unavailable, unexpected crash) must be presented
to the user as a short, friendly message — never a raw exception or a stack trace.
"""

from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest

from repolens import cli
from repolens.server import create_app
from tests.e2e.conftest import collect_sse, index_demo, make_state


def _boom_llm() -> None:
    raise ValueError("ANTHROPIC_API_KEY is not set")


def client_for(app: object) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_drift_post_reports_friendly_message_when_llm_unavailable(tmp_path: Path) -> None:
    state = make_state(tmp_path, "unused")
    repo_id = index_demo(state, tmp_path)
    state.llm_factory = _boom_llm  # type: ignore[assignment]

    async with client_for(create_app(state=state)) as client:
        resp = await client.post(f"/api/repos/{repo_id}/drift")

    assert resp.status_code == 502
    detail = resp.json()["detail"]
    assert "not set" not in detail  # the raw provider message must not leak through
    assert "api key" in detail.lower()


async def test_drift_stream_yields_error_event_when_llm_unavailable(tmp_path: Path) -> None:
    state = make_state(tmp_path, "unused")
    repo_id = index_demo(state, tmp_path)
    state.llm_factory = _boom_llm  # type: ignore[assignment]

    async with client_for(create_app(state=state)) as client:
        events = await collect_sse(client, "GET", f"/api/repos/{repo_id}/drift/stream")

    kinds = [e for e, _ in events]
    assert kinds == ["error"]
    message = events[0][1]["message"]
    assert "not set" not in message
    assert "api key" in message.lower()


def test_cli_drift_prints_friendly_message_when_llm_unavailable(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    state = make_state(tmp_path, "unused")
    repo_id = index_demo(state, tmp_path)
    state.llm_factory = _boom_llm  # type: ignore[assignment]
    monkeypatch.setattr(cli, "build_state", lambda: state)
    monkeypatch.setattr(sys, "argv", ["repolens", "drift", "--repo", repo_id])

    with pytest.raises(SystemExit) as exc_info:
        cli.main()

    assert exc_info.value.code == 1
    out = capsys.readouterr().out
    # The one-line WARNING log may legitimately name the raw cause for operators; what
    # matters is that the user-facing message is the friendly one and there's no traceback.
    assert "The LLM API key is not configured on the server." in out
    assert "Traceback" not in out


def test_cli_main_turns_unexpected_crash_into_clean_panel(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Regression test for the original bug report: an exception raised deep inside a
    command (e.g. a route-registration AssertionError at server startup) must never reach
    the user as a raw multi-frame traceback."""

    def _boom() -> None:
        raise AssertionError("Status code 204 must not have a response body")

    monkeypatch.setattr(cli, "app", _boom)

    with pytest.raises(SystemExit) as exc_info:
        cli.main()

    assert exc_info.value.code == 1
    out = capsys.readouterr().out
    assert "Status code 204 must not have a response body" in out
    assert "Traceback" not in out
    assert "site-packages" not in out


def test_cli_main_passes_through_typer_exit_cleanly(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Expected control flow (e.g. 'repo not found') must stay a single clean line, not
    get caught and re-wrapped by the generic crash handler."""
    state = make_state(tmp_path, "unused")
    monkeypatch.setattr(cli, "build_state", lambda: state)
    monkeypatch.setattr(sys, "argv", ["repolens", "ask", "hello", "--repo", "nope"])

    with pytest.raises(SystemExit) as exc_info:
        cli.main()

    assert exc_info.value.code == 1
    out = capsys.readouterr().out
    assert "not found" in out.lower()
    assert "Traceback" not in out
