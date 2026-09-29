"""Drift checking.

For each documentation claim, :class:`DriftChecker` decides whether the code **supports** it,
**contradicts** it, or doesn't address it (**not_found**). It works in three steps:

1. Retrieve candidates with the same hybrid engine ``ask`` uses, then rerank them with the
   cross-encoder. If nothing clears ``relevance_threshold`` the claim is ``not_found``: unrelated
   code is never allowed to "contradict" a claim, which is what made a pure NLI check noisy.
2. Show the most relevant excerpts, with line numbers, to the LLM and ask for a verdict plus the
   exact lines it rests on. A "contradicted" verdict without verifiable evidence lines is
   downgraded to ``not_found``, so every reported contradiction points at real code.
3. Without an LLM (or if its reply can't be parsed), fall back to NLI over the relevant excerpts,
   with a deliberately high bar for calling something a contradiction.

The result is one :class:`DriftFinding` per claim, pairing the doc location with the code
location, the verdict, and a one-line reason.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any, Literal

from glowfin.generation.prompt import ContextExcerpt, format_excerpt, select_context
from glowfin.generation.redact import redact_excerpts
from glowfin.generation.validator import normalize_citations, parse_citations
from glowfin.utils.logger import get_logger

if TYPE_CHECKING:
    from glowfin.drift.extractor import DocClaim
    from glowfin.generation.llm.base import BaseLLMClient
    from glowfin.generation.scorer import GroundingScorer
    from glowfin.ingestion.chunker import IndexChunk
    from glowfin.retrieval.hybrid import HybridRetriever
    from glowfin.retrieval.reranker import CrossEncoderReranker

logger = get_logger("drift.checker")

DriftStatus = Literal["supported", "contradicted", "not_found"]

# Cross-encoder logit below which a chunk is treated as unrelated to the claim. Calibrated on
# real doc claims: CI/setup/website statements score well below -2, while claims about config
# defaults or API behaviour with related code sit at -1 and up.
DEFAULT_RELEVANCE_THRESHOLD = -1.0
_CANDIDATES = 20
_MAX_EVIDENCE_LINES = 20

_JUDGE_SYSTEM = """\
You check a project's documentation against its source code. You are given one claim from the \
documentation and numbered excerpts of the code that look most related to it.

Pick a verdict:
- "supported": the excerpts clearly show the code does what the claim says.
- "contradicted": the excerpts clearly show the code does something incompatible with the \
claim, such as a different default, name, limit or behaviour.
- "not_addressed": the excerpts don't show enough to decide. Use this whenever you are unsure.

Code that is simply about something else is "not_addressed", never "contradicted". Only answer \
"contradicted" when you can point at the exact lines that disagree with the claim.

Reply with JSON only, no prose:
{"verdict": "supported" | "contradicted" | "not_addressed", "evidence": "[path:start-end]", \
"reason": "one short sentence"}
The evidence must be a line range shown in the excerpts ("" for not_addressed)."""

_JUDGE_USER = "Claim (from {doc}:{line}): {claim}\n\nCode excerpts:\n\n{excerpts}"


@dataclass
class DriftFinding:
    """The drift verdict for a single documentation claim."""

    claim: str
    doc_file: str
    doc_line: int
    status: DriftStatus
    score: float
    code_file: str | None = None
    code_start: int | None = None
    code_end: int | None = None
    code_symbol: str | None = None
    code_excerpt: str = ""
    reason: str = ""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _relevance(logit: float) -> float:
    """Map a cross-encoder logit to a 0-1 relevance for display."""
    return 1.0 / (1.0 + math.exp(-logit))


def _parse_verdict(raw: str) -> dict[str, Any] | None:
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or data.get("verdict") not in {
        "supported",
        "contradicted",
        "not_addressed",
    }:
        return None
    return data


class DriftChecker:
    """Classifies documentation claims as supported / contradicted / not found against code.

    Args:
        retriever: Hybrid retriever over the repository's index.
        nli_scorer: NLI model used when no LLM verdict is available.
        top_k: How many reranked chunks to consider per claim.
        reranker: Cross-encoder used to score relevance; without it every retrieved chunk is
            treated as relevant (only sensible in tests).
        llm: LLM that judges each claim against the excerpts; ``None`` uses NLI only.
        relevance_threshold: Minimum cross-encoder logit for a chunk to count as related.
        judge_excerpts: How many relevant excerpts the LLM sees per claim.
        judge_tokens: Token budget for those excerpts (keeps each call small).
    """

    def __init__(
        self,
        retriever: HybridRetriever,
        nli_scorer: GroundingScorer,
        top_k: int = 5,
        support_threshold: float = 0.5,
        contradict_threshold: float = 0.8,
        reranker: CrossEncoderReranker | None = None,
        llm: BaseLLMClient | None = None,
        relevance_threshold: float = DEFAULT_RELEVANCE_THRESHOLD,
        judge_excerpts: int = 3,
        judge_tokens: int = 1500,
        redact_secrets: bool = False,
    ) -> None:
        self.retriever = retriever
        self.scorer = nli_scorer
        self.top_k = top_k
        self.support_threshold = support_threshold
        self.contradict_threshold = contradict_threshold
        self.reranker = reranker
        self.llm = llm
        self.relevance_threshold = relevance_threshold
        self.judge_excerpts = judge_excerpts
        self.judge_tokens = judge_tokens
        self.redact_secrets = redact_secrets

    async def check(self, claim: DocClaim) -> DriftFinding:
        """Retrieve code for ``claim`` and classify the relationship between them."""
        # Code only: docs are what is being checked, so they can't be their own evidence.
        candidates = await self.retriever.retrieve(
            claim.claim, top_k=_CANDIDATES if self.reranker else self.top_k, code_only=True
        )
        if self.reranker is not None and candidates:
            scored = await asyncio.to_thread(
                self.reranker.rerank_with_scores, claim.claim, candidates, self.top_k
            )
            relevant = [(c, s) for c, s in scored if s >= self.relevance_threshold]
        else:
            relevant = [(c, 0.0) for c in candidates[: self.top_k]]

        if not relevant:
            return DriftFinding(
                claim=claim.claim,
                doc_file=claim.doc_file,
                doc_line=claim.doc_line,
                status="not_found",
                score=0.0,
                reason="No code related to this claim was found.",
            )
        if self.llm is not None:
            finding = await self._judge(claim, relevant)
            if finding is not None:
                return finding
        return self._nli_verdict(claim, relevant)

    async def check_all(self, claims: list[DocClaim]) -> list[DriftFinding]:
        """Check every claim and return all findings."""
        return [await self.check(claim) for claim in claims]

    async def _judge(
        self, claim: DocClaim, relevant: list[tuple[IndexChunk, float]]
    ) -> DriftFinding | None:
        assert self.llm is not None
        chunks = [chunk for chunk, _ in relevant[: self.judge_excerpts]]
        excerpts = select_context(chunks, max_tokens=self.judge_tokens, max_lines=60)
        if self.redact_secrets:
            excerpts, _ = redact_excerpts(excerpts)
        user = _JUDGE_USER.format(
            doc=claim.doc_file,
            line=claim.doc_line,
            claim=claim.claim,
            excerpts="\n\n".join(format_excerpt(e) for e in excerpts),
        )
        raw = await self.llm.complete([{"role": "user", "content": user}], _JUDGE_SYSTEM)
        verdict = _parse_verdict(raw)
        if verdict is None:
            logger.warning("Unparseable drift verdict for %r; using NLI", claim.claim[:60])
            return None

        label = str(verdict["verdict"])
        reason = str(verdict.get("reason", "")).strip()
        status: DriftStatus = (
            "supported"
            if label == "supported"
            else "contradicted"
            if label == "contradicted"
            else "not_found"
        )
        evidence = self._evidence(str(verdict.get("evidence", "")), excerpts)
        if status == "contradicted" and evidence is None:
            # A contradiction we can't point at isn't one we should report.
            status, reason = "not_found", reason or "No verifiable evidence lines were given."
        if evidence is None:
            evidence = (excerpts[0], excerpts[0].start_line, excerpts[0].end_line)

        excerpt, start, end = evidence
        logit = next(
            (
                s
                for c, s in relevant
                if c.file_path == excerpt.file_path and c.start_line <= start <= c.end_line
            ),
            relevant[0][1],
        )
        shown = excerpt.lines[start - excerpt.start_line : end - excerpt.start_line + 1]
        return DriftFinding(
            claim=claim.claim,
            doc_file=claim.doc_file,
            doc_line=claim.doc_line,
            status=status,
            score=round(_relevance(logit), 4),
            code_file=excerpt.file_path,
            code_start=start,
            code_end=min(end, start + _MAX_EVIDENCE_LINES - 1),
            code_symbol=None if excerpt.symbol == "<module>" else excerpt.symbol,
            code_excerpt="\n".join(shown[:_MAX_EVIDENCE_LINES]),
            reason=reason,
        )

    @staticmethod
    def _evidence(
        text: str, excerpts: list[ContextExcerpt]
    ) -> tuple[ContextExcerpt, int, int] | None:
        """Return the first cited range that overlaps a shown excerpt, clipped to it.

        Models often cite a range a line or two past an excerpt's edge; the overlapping part is
        still verifiable, so it is kept rather than discarding the verdict.
        """
        for cit in parse_citations(normalize_citations(text)):
            for excerpt in excerpts:
                if excerpt.file_path != cit.file:
                    continue
                start = max(cit.start, excerpt.start_line)
                end = min(cit.end, excerpt.end_line)
                if start <= end:
                    return excerpt, start, end
        return None

    def _nli_verdict(
        self, claim: DocClaim, relevant: list[tuple[IndexChunk, float]]
    ) -> DriftFinding:
        best_entail = (-1.0, relevant[0][0])
        best_contra = (-1.0, relevant[0][0])
        for chunk, _ in relevant:
            probs = self.scorer.classify(premise=chunk.body, hypothesis=claim.claim)
            if probs["entailment"] > best_entail[0]:
                best_entail = (probs["entailment"], chunk)
            if probs["contradiction"] > best_contra[0]:
                best_contra = (probs["contradiction"], chunk)

        if best_entail[0] >= self.support_threshold:
            return self._finding(claim, "supported", best_entail[0], best_entail[1])
        if best_contra[0] >= self.contradict_threshold:
            return self._finding(claim, "contradicted", best_contra[0], best_contra[1])
        return self._finding(claim, "not_found", best_entail[0], best_entail[1])

    @staticmethod
    def _finding(
        claim: DocClaim, status: DriftStatus, score: float, chunk: IndexChunk
    ) -> DriftFinding:
        return DriftFinding(
            claim=claim.claim,
            doc_file=claim.doc_file,
            doc_line=claim.doc_line,
            status=status,
            score=round(score, 4),
            code_file=chunk.file_path,
            code_start=chunk.start_line,
            code_end=chunk.end_line,
            code_symbol=chunk.symbol_name or None,
            code_excerpt=chunk.body,
        )
