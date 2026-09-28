"""Application engine: shared state and the ask/drift orchestration.

This module wires the retrieval and generation pieces into the two end-to-end flows the
product exposes (answering a question and detecting documentation drift) as async generators of
SSE-shaped events. Keeping the orchestration here (rather than inside route handlers) lets the
FastAPI endpoints and the typer CLI share exactly the same logic, and lets tests drive it with
injected fake models instead of downloading the real ones.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from glowfin.config import Config, get_config
from glowfin.drift.checker import DriftChecker
from glowfin.drift.extractor import ClaimExtractor
from glowfin.drift.reporter import DriftReporter
from glowfin.generation.llm import create_llm_client
from glowfin.generation.prompt import (
    NOT_FOUND_MARKER,
    build_system_prompt,
    build_user_message,
    select_context,
)
from glowfin.generation.redact import redact_excerpts
from glowfin.generation.scorer import GroundingScorer
from glowfin.generation.validator import (
    CitationValidator,
    drop_uncited,
    normalize_citations,
    parse_citations,
    split_answer,
)
from glowfin.ingestion.bm25 import BM25Indexer
from glowfin.ingestion.embedder import CodeEmbedder
from glowfin.models import EMBEDDER, embedder_fingerprint, fingerprint
from glowfin.retrieval.expander import GraphExpander
from glowfin.retrieval.hybrid import HybridRetriever
from glowfin.retrieval.reranker import CrossEncoderReranker
from glowfin.storage.graph import GraphStore
from glowfin.storage.metadata import INDEX_FORMAT_VERSION, MetadataStore, RepoRecord
from glowfin.storage.paths import bm25_path, embedding_cache_dir
from glowfin.storage.pipeline import IndexingPipeline
from glowfin.storage.vector import VectorStore
from glowfin.utils.cache import DiskCache
from glowfin.utils.logger import get_logger

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from glowfin.generation.llm.base import BaseLLMClient
    from glowfin.ingestion.chunker import IndexChunk

logger = get_logger("api.engine")

LLMFactory = Callable[[], "BaseLLMClient"]
# Splits an answer into output tokens (a word plus its trailing whitespace) for SSE streaming.
_TOKEN_RE = re.compile(r"\S+\s*")


def sse(event: str, data: dict[str, Any]) -> dict[str, str]:
    """Build an sse-starlette event payload."""
    return {"event": event, "data": json.dumps(data)}


@dataclass
class AppState:
    """Process-wide shared state: config, stores, and (heavy) models loaded once."""

    config: Config
    metadata: MetadataStore
    pipeline: IndexingPipeline
    embedder: CodeEmbedder
    reranker: CrossEncoderReranker
    scorer: GroundingScorer
    llm_factory: LLMFactory
    index_queues: dict[str, asyncio.Queue[dict[str, Any]]] = field(default_factory=dict)

    @property
    def data_dir(self) -> Any:
        return self.config.data_dir

    def build_retriever(
        self, repo_id: str, llm_client: BaseLLMClient | None = None
    ) -> HybridRetriever:
        return HybridRetriever(
            vector_store=VectorStore(repo_id, self.data_dir),
            bm25_indexer=BM25Indexer.load(bm25_path(self.data_dir, repo_id)),
            embedder=self.embedder,
            llm_client=llm_client,
            config=self.config,
        )

    def build_expander(self, repo_id: str) -> GraphExpander:
        return GraphExpander(
            GraphStore(repo_id, self.data_dir), VectorStore(repo_id, self.data_dir)
        )


def build_state(
    config: Config | None = None,
    *,
    embedder: CodeEmbedder | None = None,
    reranker: CrossEncoderReranker | None = None,
    scorer: GroundingScorer | None = None,
    llm_factory: LLMFactory | None = None,
) -> AppState:
    """Construct an :class:`AppState`, defaulting to real (lazily-loaded) models."""
    config = config or get_config()
    embedder = embedder or CodeEmbedder(
        model_name=config.index.embedding_model,
        cache=DiskCache(embedding_cache_dir(config.data_dir), namespace="embeddings"),
    )
    reranker = reranker or CrossEncoderReranker()
    scorer = scorer or GroundingScorer()
    llm_factory = llm_factory or (lambda: create_llm_client(config))
    return AppState(
        config=config,
        metadata=MetadataStore(config.data_dir),
        pipeline=IndexingPipeline(data_dir=config.data_dir, config=config, embedder=embedder),
        embedder=embedder,
        reranker=reranker,
        scorer=scorer,
        llm_factory=llm_factory,
    )


def _match_symbol(file: str, start: int, chunks: list[IndexChunk]) -> str | None:
    """Find the symbol of the chunk a citation falls within, for the citation event."""
    for chunk in chunks:
        if chunk.file_path == file and chunk.start_line <= start <= chunk.end_line:
            return chunk.symbol_name or None
    return None


def _sentence_premises(answer: str, validator: CitationValidator) -> list[tuple[str, list[str]]]:
    """Pair each claim sentence with the exact lines it cites (its NLI premises)."""
    pairs: list[tuple[str, list[str]]] = []
    for sentence in split_answer(answer):
        if not sentence.is_claim:
            continue
        premises = [text for c in sentence.citations if (text := validator.read_span(c))]
        pairs.append((sentence.raw, premises))
    return pairs


class IndexOutdatedError(RuntimeError):
    """The repository's index must be rebuilt before it can answer (message is user-facing)."""


# Indexes built before index versioning existed (RepoLens 0.1) used the PyTorch export of the
# default embedder. Its ONNX fp32 export produces the same vectors, so those indexes remain valid
# exactly when that export is the configured embedder.
LEGACY_EMBEDDER = fingerprint(EMBEDDER)


def _model_label(model_fingerprint: str) -> str:
    name, _, rest = model_fingerprint.partition("@")
    return f"{name} (8-bit)" if "quant" in rest or "int8" in rest else name


def index_problem(state: AppState, repo: RepoRecord) -> str | None:
    """Why ``repo``'s index can't serve questions as it is, or ``None`` when it is current."""
    rebuild = f"Rebuild it with: glowfin index {repo.source}"
    if repo.index_version > INDEX_FORMAT_VERSION:
        return f"{repo.name} was indexed by a newer Glowfin release. Upgrade Glowfin, or {rebuild[0].lower()}{rebuild[1:]}"
    built_with = repo.embedder or LEGACY_EMBEDDER
    current = embedder_fingerprint(state.config.index.embedding_model)
    if built_with != current:
        return (
            f"{repo.name} was indexed with a different embedding model "
            f"({_model_label(built_with)}, now {_model_label(current)}), so its vectors can't be "
            f"compared with new questions. {rebuild}"
        )
    return None


class LLMUnavailableError(RuntimeError):
    """Raised when the LLM backend can't be used. The message is already user-facing."""


def friendly_llm_error(exc: Exception) -> tuple[str, str]:
    """Map an LLM/backend exception to a user-facing ``(message, type)``.

    Keeps provider failures (missing key, rate limits, outages) from surfacing as a raw 500
    with a stack trace. The verdict ``type`` lets the UI distinguish causes.
    """
    text = str(exc).lower()
    status_code = getattr(exc, "status_code", None)
    if isinstance(exc, ValueError) and "not set" in text:
        return ("The LLM API key is not configured on the server.", "llm_unconfigured")
    if status_code in (401, 403) or "invalid api key" in text or "invalid_api_key" in text:
        return (
            "The LLM provider rejected the API key. Check the key for the configured backend.",
            "llm_unconfigured",
        )
    if status_code == 404 or (
        "model" in text and ("does not exist" in text or "not found" in text)
    ):
        # Providers retire models; retrying can't help, so say exactly what to change.
        return (
            "The configured model is not available from the LLM provider (it may have been "
            "retired). Set `llm_model` under [generation] in .glowfin.toml to a current model.",
            "llm_model_unavailable",
        )
    if status_code == 429 or "rate limit" in text or "rate_limit" in text:
        return (
            "The language model is rate-limited right now. Please wait and try again.",
            "rate_limited",
        )
    return ("The language model is currently unavailable. Please try again.", "llm_error")


async def answer_events(
    state: AppState, repo: RepoRecord, query: str
) -> AsyncIterator[dict[str, str]]:
    """Yield SSE events answering ``query`` against ``repo``: token/citation/grounding/done/error.

    Generation is buffered and validated *before* any token is emitted, so an answer with a bad
    citation is regenerated (up to ``max_retries``) rather than shown.
    """
    problem = index_problem(state, repo)
    if problem:
        yield sse("error", {"message": problem, "type": "reindex_required"})
        return
    try:
        llm = state.llm_factory()
    except Exception as exc:
        message, etype = friendly_llm_error(exc)
        logger.warning("LLM unavailable for ask: %s", exc)
        yield sse("error", {"message": message, "type": etype})
        return
    retrieval = state.config.retrieval
    retriever = state.build_retriever(repo.id, llm_client=llm)

    chunks = await retriever.retrieve(query, top_k=retrieval.top_k_dense)
    if chunks:
        chunks = await asyncio.to_thread(
            state.reranker.rerank, query, chunks, retrieval.top_k_rerank
        )
        chunks = state.build_expander(repo.id).expand(chunks, hops=retrieval.graph_expansion_hops)
    if not chunks:
        yield sse(
            "error",
            {"message": "No relevant code found in this repository.", "type": "not_found"},
        )
        return

    excerpts = select_context(chunks, max_tokens=retrieval.max_context_tokens)
    if redacts_secrets(state):
        excerpts, masked = redact_excerpts(excerpts)
        if masked:
            logger.info("Masked %d secret(s) in the excerpts sent to the LLM", masked)
    allowed_spans = [e.span for e in excerpts]
    system = build_system_prompt()
    user = build_user_message(query, excerpts)
    validator = CitationValidator(repo.source)

    answer = ""
    validated = False
    reason = "validation failed"
    messages: list[dict[str, str]] = [{"role": "user", "content": user}]
    attempts = state.config.generation.max_retries + 1
    # The NLI checker is needed right after the answer; load it while the LLM is writing.
    nli_ready = asyncio.ensure_future(asyncio.to_thread(_warm_up, state.scorer))
    for attempt in range(attempts):
        try:
            answer = normalize_citations((await llm.complete(messages, system)).strip())
        except Exception as exc:
            message, etype = friendly_llm_error(exc)
            logger.warning("LLM generation failed: %s", exc)
            yield sse("error", {"message": message, "type": etype})
            return
        if NOT_FOUND_MARKER in answer and len(answer) < len(NOT_FOUND_MARKER) + 40:
            yield sse("error", {"message": "Not found in this codebase.", "type": "not_found"})
            return
        result = validator.validate(answer, allowed_spans=allowed_spans)
        if result.ok:
            validated = True
            break
        reason = result.reason
        logger.info("Answer attempt %d rejected: %s", attempt + 1, reason)
        if attempt == attempts - 1 and result.droppable:
            # Last chance: every citation checks out and the only problem is trailing filler
            # without a citation. Drop those sentences rather than the whole answer.
            trimmed = drop_uncited(answer, result.uncited_sentences)
            if validator.validate(trimmed, allowed_spans=allowed_spans).ok:
                answer, validated = trimmed, True
                break
        messages = [
            {"role": "user", "content": user},
            {"role": "assistant", "content": answer},
            {"role": "user", "content": result.feedback()},
        ]

    if not validated:
        yield sse("error", {"message": reason, "type": "validation_failed"})
        return

    citations = parse_citations(answer)
    for token in _TOKEN_RE.findall(answer):
        yield sse("token", {"text": token})
    for cit in citations:
        yield sse(
            "citation",
            {
                "file": cit.file,
                "start": cit.start,
                "end": cit.end,
                "symbol": _match_symbol(cit.file, cit.start, chunks),
            },
        )
    await nli_ready
    grounding = await asyncio.to_thread(
        state.scorer.score_claims, _sentence_premises(answer, validator)
    )
    threshold = state.config.generation.grounding_threshold
    yield sse(
        "grounding",
        {
            "score": round(grounding.score, 4),
            "verdict": grounding.verdict,
            "below_threshold": grounding.score < threshold,
        },
    )
    yield sse("done", {"total_citations": len(citations)})


def _warm_up(scorer: GroundingScorer) -> None:
    """Load the NLI model ahead of use; a failure is reported by the real call instead."""
    with contextlib.suppress(Exception):
        _ = scorer.model


def redacts_secrets(state: AppState) -> bool:
    """Secrets are masked for hosted LLM backends; a local Ollama model sees code as is."""
    generation = state.config.generation
    return generation.redact_secrets and generation.llm_backend != "ollama"


def _drift_llm(state: AppState) -> BaseLLMClient:
    """An LLM client for drift: many narrow extraction/verdict calls, so low reasoning effort
    keeps a full run within free-tier daily token limits."""
    llm = state.llm_factory()
    llm.effort = "low"
    return llm


def _drift_checker(state: AppState, repo: RepoRecord, llm: BaseLLMClient) -> DriftChecker:
    return DriftChecker(
        state.build_retriever(repo.id),
        state.scorer,
        top_k=state.config.retrieval.top_k_rerank,
        reranker=state.reranker,
        llm=llm,
        redact_secrets=redacts_secrets(state),
    )


async def run_drift(state: AppState, repo: RepoRecord) -> DriftReporter:
    """Run the full drift detection for ``repo`` and cache the report on ``state``.

    Raises:
        IndexOutdatedError: the index must be rebuilt first (user-facing message).
        LLMUnavailableError: with an already user-facing message if the LLM backend can't
            be reached (missing key, rate limit, outage), never the raw provider exception.
    """
    problem = index_problem(state, repo)
    if problem:
        raise IndexOutdatedError(problem)
    try:
        llm = _drift_llm(state)
        claims = await ClaimExtractor(llm).extract_repo(repo.source)
        findings = await _drift_checker(state, repo, llm).check_all(claims)
    except Exception as exc:
        message, _etype = friendly_llm_error(exc)
        logger.warning("Drift check failed for %s: %s", repo.id, exc)
        raise LLMUnavailableError(message) from exc
    reporter = DriftReporter(findings, repo_name=repo.name)
    state.metadata.save_drift_report(repo.id, reporter.to_json())
    return reporter


async def drift_events(state: AppState, repo: RepoRecord) -> AsyncIterator[dict[str, str]]:
    """Yield SSE progress events while detecting drift, ending with the full report."""
    problem = index_problem(state, repo)
    if problem:
        yield sse("error", {"message": problem, "type": "reindex_required"})
        return
    try:
        llm = _drift_llm(state)
        yield sse("progress", {"stage": "extract", "message": "Extracting documentation claims"})
        claims = await ClaimExtractor(llm).extract_repo(repo.source)
    except Exception as exc:
        message, etype = friendly_llm_error(exc)
        logger.warning("Drift stream failed for %s: %s", repo.id, exc)
        yield sse("error", {"message": message, "type": etype})
        return

    checker = _drift_checker(state, repo, llm)
    yield sse("progress", {"stage": "check", "message": "Checking claims", "total": len(claims)})
    findings = []
    for i, claim in enumerate(claims, start=1):
        try:
            findings.append(await checker.check(claim))
        except Exception as exc:
            message, etype = friendly_llm_error(exc)
            logger.warning("Drift check failed for %s: %s", repo.id, exc)
            yield sse("error", {"message": message, "type": etype})
            return
        yield sse("progress", {"stage": "check", "current": i, "total": len(claims)})

    reporter = DriftReporter(findings, repo_name=repo.name)
    report = reporter.to_json()
    state.metadata.save_drift_report(repo.id, report)
    yield sse("done", report)
