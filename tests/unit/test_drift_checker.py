"""Unit tests for the drift checker's relevance gate, LLM verdicts and NLI fallback."""

from __future__ import annotations

import json

from glowfin.drift.checker import DriftChecker
from glowfin.drift.extractor import DocClaim, claim_budget, is_behaviour_doc
from glowfin.generation.llm.base import BaseLLMClient, Message
from glowfin.ingestion.chunker import IndexChunk

_CLAIM = DocClaim(claim="The default timeout is 30 seconds.", doc_file="README.md", doc_line=4)


def _chunk(path: str, start: int, body: str, symbol: str = "settings") -> IndexChunk:
    lines = body.splitlines()
    return IndexChunk(
        file_path=path,
        symbol_name=symbol,
        symbol_type="function",
        signature="",
        docstring="",
        body=body,
        start_line=start,
        end_line=start + len(lines) - 1,
        language="python",
        token_count=len(body.split()),
    )


_CONFIG = _chunk("app/config.py", 10, "def settings():\n    timeout = 60\n    return timeout")
_UNRELATED = _chunk("app/colors.py", 1, "RED = '#f00'\nBLUE = '#00f'", symbol="<module>")


class FakeRetriever:
    def __init__(self, chunks: list[IndexChunk]) -> None:
        self.chunks = chunks

    async def retrieve(
        self, query: str, top_k: int = 20, *, code_only: bool = False
    ) -> list[IndexChunk]:
        return self.chunks[:top_k]


class FakeReranker:
    def __init__(self, scores: dict[str, float]) -> None:
        self.scores = scores

    def rerank_with_scores(
        self, query: str, chunks: list[IndexChunk], top_k: int = 8
    ) -> list[tuple[IndexChunk, float]]:
        ranked = sorted(((c, self.scores[c.file_path]) for c in chunks), key=lambda p: -p[1])
        return ranked[:top_k]


class FakeLLM(BaseLLMClient):
    def __init__(self, reply: str) -> None:
        super().__init__("fake")
        self.reply = reply
        self.calls = 0

    async def stream(self, messages: list[Message], system: str | None = None):  # type: ignore[override]
        self.calls += 1
        yield self.reply


class FakeNLI:
    """Always says the pair is a contradiction, to prove the relevance gate stops it."""

    def classify(self, premise: str, hypothesis: str) -> dict[str, float]:
        return {"contradiction": 0.97, "entailment": 0.01, "neutral": 0.02}


def _checker(llm: FakeLLM | None, scores: dict[str, float]) -> DriftChecker:
    return DriftChecker(
        FakeRetriever([_CONFIG, _UNRELATED]),  # type: ignore[arg-type]
        FakeNLI(),  # type: ignore[arg-type]
        reranker=FakeReranker(scores),  # type: ignore[arg-type]
        llm=llm,
    )


async def test_unrelated_code_is_not_found_and_skips_the_llm() -> None:
    llm = FakeLLM("{}")
    finding = await _checker(llm, {"app/config.py": -6.0, "app/colors.py": -9.0}).check(_CLAIM)
    assert finding.status == "not_found"
    assert finding.code_file is None
    assert llm.calls == 0


async def test_contradiction_with_evidence_points_at_the_cited_lines() -> None:
    reply = json.dumps(
        {
            "verdict": "contradicted",
            "evidence": "[app/config.py:11-11]",
            "reason": "The code sets the timeout to 60 seconds.",
        }
    )
    finding = await _checker(FakeLLM(reply), {"app/config.py": 4.0, "app/colors.py": -9.0}).check(
        _CLAIM
    )
    assert finding.status == "contradicted"
    assert (finding.code_file, finding.code_start, finding.code_end) == ("app/config.py", 11, 11)
    assert finding.code_excerpt == "    timeout = 60"
    assert "60 seconds" in finding.reason


async def test_contradiction_without_valid_evidence_is_downgraded() -> None:
    reply = json.dumps({"verdict": "contradicted", "evidence": "[app/config.py:90-95]"})
    finding = await _checker(FakeLLM(reply), {"app/config.py": 4.0, "app/colors.py": -9.0}).check(
        _CLAIM
    )
    assert finding.status == "not_found"


async def test_supported_verdict() -> None:
    reply = json.dumps({"verdict": "supported", "evidence": "[app/config.py:10-12]"})
    finding = await _checker(FakeLLM(reply), {"app/config.py": 4.0, "app/colors.py": -9.0}).check(
        _CLAIM
    )
    assert finding.status == "supported"
    assert 0.5 < finding.score <= 1.0


async def test_unparseable_verdict_falls_back_to_nli() -> None:
    finding = await _checker(
        FakeLLM("I think it's fine"), {"app/config.py": 4.0, "app/colors.py": -9.0}
    ).check(_CLAIM)
    # FakeNLI says contradiction 0.97 >= the conservative 0.8 bar, on a *relevant* chunk.
    assert finding.status == "contradicted"
    assert finding.code_file == "app/config.py"


def test_is_behaviour_doc() -> None:
    assert is_behaviour_doc("README.md")
    assert is_behaviour_doc("docs/configuration.md")
    assert not is_behaviour_doc("CHANGELOG.md")
    assert not is_behaviour_doc("CODE_OF_CONDUCT.md")
    assert not is_behaviour_doc("LICENSE.txt")
    assert not is_behaviour_doc(".github/PULL_REQUEST_TEMPLATE.md")
    assert not is_behaviour_doc("CONTRIBUTING.md")


def test_claim_budget_scales_with_document_length() -> None:
    assert claim_budget("short\n" * 10) == 8
    assert claim_budget("line\n" * 350) == 17
    assert claim_budget("line\n" * 5000) == 30


async def test_evidence_running_past_an_excerpt_is_clipped_to_it() -> None:
    reply = json.dumps({"verdict": "contradicted", "evidence": "[app/config.py:11-15]"})
    finding = await _checker(FakeLLM(reply), {"app/config.py": 4.0, "app/colors.py": -9.0}).check(
        _CLAIM
    )
    assert finding.status == "contradicted"
    assert (finding.code_start, finding.code_end) == (11, 12)
