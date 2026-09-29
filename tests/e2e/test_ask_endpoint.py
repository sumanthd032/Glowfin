"""End-to-end tests for the repos + ask endpoints."""

from __future__ import annotations

from pathlib import Path

import httpx

from glowfin.generation.llm.base import BaseLLMClient, Message
from glowfin.server import create_app
from tests.e2e.conftest import FakeLLM, collect_sse, index_demo, make_state

_GROUNDED = "The handle_route function dispatches to resolve [router.py:1-2]."
_BAD_CITATION = "Routing happens somewhere [router.py:999]."


def client_for(app: object) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")


async def test_list_repos_empty(tmp_path: Path) -> None:
    state = make_state(tmp_path, _GROUNDED)
    async with client_for(create_app(state=state)) as client:
        resp = await client.get("/api/repos")
    assert resp.status_code == 200
    assert resp.json() == []


async def test_indexed_repo_listed_and_ready(tmp_path: Path) -> None:
    state = make_state(tmp_path, _GROUNDED)
    repo_id = index_demo(state, tmp_path)
    async with client_for(create_app(state=state)) as client:
        resp = await client.get(f"/api/repos/{repo_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ready"
    assert body["num_files"] == 2  # router.py and README.md (docs are indexed too)
    assert body["languages"] == ["python"]


async def test_ask_streams_grounded_answer(tmp_path: Path) -> None:
    state = make_state(tmp_path, _GROUNDED)
    repo_id = index_demo(state, tmp_path)
    async with client_for(create_app(state=state)) as client:
        events = await collect_sse(
            client, "POST", f"/api/repos/{repo_id}/ask", json={"query": "how does routing work"}
        )

    kinds = [e for e, _ in events]
    assert "token" in kinds
    assert "citation" in kinds
    assert "grounding" in kinds
    assert kinds[-1] == "done"

    # The streamed tokens reconstruct the answer.
    text = "".join(d["text"] for e, d in events if e == "token")
    assert "handle_route" in text

    # The citation resolves to the real file/symbol.
    citation = next(d for e, d in events if e == "citation")
    assert citation["file"] == "router.py"
    assert citation["start"] == 1
    assert citation["symbol"] == "handle_route"

    grounding = next(d for e, d in events if e == "grounding")
    assert 0.0 <= grounding["score"] <= 1.0
    assert grounding["verdict"] in {"high", "medium", "low", "none"}


async def test_ask_bad_citation_is_rejected(tmp_path: Path) -> None:
    # The model only ever returns a citation to a non-existent line; after retries the answer
    # must be rejected, not streamed.
    state = make_state(tmp_path, _BAD_CITATION)
    repo_id = index_demo(state, tmp_path)
    async with client_for(create_app(state=state)) as client:
        events = await collect_sse(
            client, "POST", f"/api/repos/{repo_id}/ask", json={"query": "routing"}
        )

    kinds = [e for e, _ in events]
    assert "token" not in kinds
    error = next(d for e, d in events if e == "error")
    assert error["type"] == "validation_failed"


async def test_ask_llm_rate_limited_emits_clean_error(tmp_path: Path) -> None:
    # Regression: when the LLM backend errors (e.g. a 429 rate limit), the ask stream must
    # emit a structured error event, not crash the request with a 500 + stack trace.
    state = make_state(tmp_path, _GROUNDED)
    repo_id = index_demo(state, tmp_path)

    class _RateLimit(Exception):
        status_code = 429

    class RateLimitedLLM(BaseLLMClient):
        def __init__(self) -> None:
            super().__init__("fake")

        async def stream(self, messages, system=None):  # type: ignore[no-untyped-def]
            raise _RateLimit("rate limit reached")
            yield ""  # unreachable; makes this an async generator

    state.llm_factory = lambda: RateLimitedLLM()
    async with client_for(create_app(state=state)) as client:
        events = await collect_sse(
            client, "POST", f"/api/repos/{repo_id}/ask", json={"query": "how does routing work"}
        )

    kinds = [e for e, _ in events]
    assert "token" not in kinds
    error = next(d for e, d in events if e == "error")
    assert error["type"] == "rate_limited"


async def test_ask_unknown_repo_404(tmp_path: Path) -> None:
    state = make_state(tmp_path, _GROUNDED)
    async with client_for(create_app(state=state)) as client:
        resp = await client.post("/api/repos/nope/ask", json={"query": "x"})
    assert resp.status_code == 404


async def test_ask_empty_query_422(tmp_path: Path) -> None:
    state = make_state(tmp_path, _GROUNDED)
    repo_id = index_demo(state, tmp_path)
    async with client_for(create_app(state=state)) as client:
        resp = await client.post(f"/api/repos/{repo_id}/ask", json={"query": "   "})
    assert resp.status_code == 422


class _ScriptedLLM(FakeLLM):
    """Returns scripted answers in order (HyDE prompts get an empty snippet) and records calls."""

    def __init__(self, answers: list[str]) -> None:
        super().__init__("unused")
        self.answers = answers
        self.calls: list[list[Message]] = []

    async def stream(self, messages: list[Message], system: str | None = None):  # type: ignore[override]
        if system and "code search" in system:
            yield ""
            return
        self.calls.append(messages)
        yield self.answers[min(len(self.calls) - 1, len(self.answers) - 1)]


async def _ask(tmp_path: Path, llm: _ScriptedLLM, *, merge: bool = True) -> list[tuple[str, dict]]:
    state = make_state(tmp_path, "unused")
    state.llm_factory = lambda: llm  # type: ignore[assignment]
    if not merge:
        state.pipeline.chunker.merge_tokens = 0  # keep each function its own chunk
    repo_id = index_demo(state, tmp_path)
    async with client_for(create_app(state=state)) as client:
        return await collect_sse(
            client, "POST", f"/api/repos/{repo_id}/ask", json={"query": "how does routing work"}
        )


async def test_ask_retries_with_feedback_and_streams_the_fixed_answer(tmp_path: Path) -> None:
    llm = _ScriptedLLM(
        [
            "The handle_route function calls resolve [router.py:1-2]. It also logs every request.",
            _GROUNDED,
        ]
    )
    events = await _ask(tmp_path, llm)

    assert len(llm.calls) == 2
    retry = llm.calls[1]
    assert [m["role"] for m in retry] == ["user", "assistant", "user"]
    assert "has no citation" in retry[-1]["content"]
    text = "".join(d["text"] for e, d in events if e == "token")
    assert text == _GROUNDED


async def test_ask_drops_uncited_filler_after_last_attempt(tmp_path: Path) -> None:
    filler = "Overall this is a robust and elegant design."
    llm = _ScriptedLLM([f"{_GROUNDED} {filler}"])
    events = await _ask(tmp_path, llm)

    text = "".join(d["text"] for e, d in events if e == "token")
    assert text == _GROUNDED
    assert filler not in text
    assert not [d for e, d in events if e == "error"]


async def test_ask_rejects_citations_to_lines_the_model_never_saw(tmp_path: Path) -> None:
    # Lines 3-4 exist in router.py but sit between the two retrieved functions.
    llm = _ScriptedLLM(["Routing has a gap between functions [router.py:3-4]."])
    events = await _ask(tmp_path, llm, merge=False)

    assert "token" not in [e for e, _ in events]
    error = next(d for e, d in events if e == "error")
    assert error["type"] == "validation_failed"
    assert "wasn't retrieved" in error["message"]
