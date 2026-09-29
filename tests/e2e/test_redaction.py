"""Secrets in retrieved code never reach a hosted LLM; a local Ollama model sees code as is."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from glowfin.api.engine import answer_events, build_state
from glowfin.config import Config, GenerationConfig
from glowfin.generation.redact import MASK
from glowfin.generation.scorer import GroundingScorer
from glowfin.ingestion.embedder import CodeEmbedder
from glowfin.retrieval.reranker import CrossEncoderReranker
from tests.e2e.conftest import _DIM, FakeCrossEncoder, FakeEncoder, FakeLLM, FakeNLI

KEY = "gs" + "k_" + "Zq8Xw7Vu6Ts5Rq4Po3Nm2Lk1Ji0Hg9Fe8Dc"  # assembled: not a real token
ANSWER = "make_client builds the client from a hard-coded api_key [client.py:1-3]."


class CapturingLLM(FakeLLM):
    """Records every prompt it is sent."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.prompts: list[str] = []

    async def stream(self, messages: Any, system: str | None = None):  # type: ignore[override]
        self.prompts.append("\n".join(m["content"] for m in messages))
        yield self.text


@pytest.mark.parametrize(("backend", "masked"), [("groq", True), ("ollama", False)])
async def test_secrets_are_masked_for_hosted_backends_only(
    tmp_path: Path, backend: str, masked: bool
) -> None:
    repo = tmp_path / "svc"
    repo.mkdir()
    (repo / "client.py").write_text(
        "def make_client():\n"
        f'    api_key = "{KEY}"\n'
        "    return Client(api_key=api_key)\n",
        encoding="utf-8",
    )
    llm = CapturingLLM(ANSWER)
    config = Config(  # type: ignore[call-arg]
        data_dir=tmp_path / "data", generation=GenerationConfig(llm_backend=backend)
    )
    state = build_state(
        config,
        embedder=CodeEmbedder(dimension=_DIM, model=FakeEncoder()),
        reranker=CrossEncoderReranker(model=FakeCrossEncoder()),
        precise_reranker=CrossEncoderReranker(model=FakeCrossEncoder()),
        scorer=GroundingScorer(model=FakeNLI()),
        llm_factory=lambda: llm,
    )
    repo_id = state.pipeline.index(repo, name="svc").repo_id
    record = state.metadata.get_repo(repo_id)
    assert record is not None

    events = [e async for e in answer_events(state, record, "how is the groq client made?")]

    # The retriever may call the LLM first (query rewriting); check the answer prompt itself.
    prompt = next(p for p in llm.prompts if "Code excerpts" in p)
    assert (KEY not in prompt) is masked
    assert (MASK in prompt) is masked
    # Line numbers are untouched, so the cited span still validates and the answer goes out.
    assert events[-1]["event"] == "done"
