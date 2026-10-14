"""Hybrid retrieval: dense vectors, BM25 keywords and exact symbol names, fused by rank.

:class:`HybridRetriever` is the first stage of query-time retrieval. Three channels each rank the
repository's chunks for the question:

* **dense**: nearest neighbours of the question's embedding (meaning, paraphrase);
* **keywords**: BM25 over identifier-aware tokens, with symbol and file names boosted (exact
  words, rare identifiers);
* **symbols**: definitions whose name the question spells out, as written (``select_context``,
  ``NonError.wrap``) or as words (``drift checker`` -> ``DriftChecker``), from the symbol table;
* **exact text**: chunks holding text the question quotes, character for character (a route such
  as ``/federate``, an error message in quotes, a ``--flag``), wherever the words around it point.

Their rankings are merged with weighted **Reciprocal Rank Fusion**, so a chunk ranked highly by
any channel surfaces without the scores needing a common scale. While a repository is still being
embedded, the dense channel ranks the chunks embedded so far, and before the first vector it is
skipped (the question isn't embedded at all). Each chunk's fused score is then
scaled by how much its kind (code, docs, config) counts for this question
(:mod:`glowfin.retrieval.router`).

Optionally an LLM drafts a hypothetical code snippet that answers the question (HyDE) and that is
embedded instead of the bare question. It costs an LLM call, so it is off unless a client is given.
"""

from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from glowfin.config import Config, get_config
from glowfin.ingestion.keywords import QUERY_STOPWORDS
from glowfin.retrieval.router import QueryPlan, plan_query
from glowfin.utils.logger import get_logger

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Sequence

    import numpy as np

    from glowfin.ingestion.chunker import IndexChunk
    from glowfin.ingestion.embedder import CodeEmbedder
    from glowfin.storage.chunks import ChunkStore
    from glowfin.storage.symbols import DefRow, SymbolTable

logger = get_logger("retrieval.hybrid")

DEFAULT_RRF_K = 60
# Channel weights in fusion. Exact symbol matches count extra when the question names code.
DENSE_WEIGHT = 1.0
KEYWORD_WEIGHT = 1.0
SYMBOL_WEIGHT = 1.2
SYMBOL_WEIGHT_LOOKUP = 1.5
LITERAL_WEIGHT = 1.5
_MAX_SYMBOL_HITS = 12
_MAX_LITERAL_HITS = 12
_PHRASE_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*")

_HYDE_SYSTEM = (
    "You are a code search assistant. Given a question about a codebase, write a short, "
    "plausible code snippet (with a one-line comment) that would answer it. Output only code, "
    "no prose, no markdown fences. If unsure, write a representative function signature."
)
_HYDE_USER = "Question: {query}\n\nWrite the code snippet that would answer this:"


@runtime_checkable
class HyDEClient(Protocol):
    """Minimal async LLM interface needed for HyDE (satisfied by ``BaseLLMClient``)."""

    def stream(
        self, messages: list[dict[str, str]], system: str | None = None
    ) -> AsyncIterator[str]: ...


def reciprocal_rank_fusion(
    ranked_lists: Sequence[Sequence[str]],
    k: int = DEFAULT_RRF_K,
    weights: Sequence[float] | None = None,
) -> list[tuple[str, float]]:
    """Fuse ranked id lists into one ``(id, score)`` ranking via (weighted) RRF.

    Each list contributes ``weight / (k + rank)`` to an id's score, with ``rank`` starting at 1.
    Ids present in multiple lists accumulate score, so agreement across signals wins.
    """
    weights = weights or [1.0] * len(ranked_lists)
    scores: dict[str, float] = defaultdict(float)
    for ranked, weight in zip(ranked_lists, weights, strict=True):
        for rank, chunk_id in enumerate(ranked, start=1):
            scores[chunk_id] += weight / (k + rank)
    return sorted(scores.items(), key=lambda pair: pair[1], reverse=True)


def symbol_matches(question: str, plan: QueryPlan, symbols: SymbolTable) -> list[str]:
    """Chunk ids of definitions the question names, most specific first."""
    hits: list[str] = []

    def add(defs: Sequence[DefRow], limit: int) -> None:
        for d in defs[:limit]:
            if d.chunk_id and d.chunk_id not in hits:
                hits.append(d.chunk_id)

    for identifier in plan.identifiers:
        add(symbols.lookup(identifier), 5)
    words = [w for w in _PHRASE_WORD_RE.findall(question.lower()) if w not in QUERY_STOPWORDS]
    for size in (3, 2):
        for i in range(len(words) - size + 1):
            defs = symbols.by_norm.get("".join(words[i : i + size]), [])
            if 0 < len(defs) <= 3:
                add(defs, 3)
    for word in words:
        defs = symbols.by_norm.get(word, [])
        if len(word) >= 6 and 0 < len(defs) <= 2:
            add(defs, 2)
    return hits[:_MAX_SYMBOL_HITS]


def rank_literal_hits(chunks: Sequence[IndexChunk], plan: QueryPlan) -> list[IndexChunk]:
    """Chunks holding the question's exact text, best first.

    More of the quoted texts first; then what counts most for the question (code before tests and
    docs, which repeat a route or a message far more often than the code that serves it); then
    the shortest, where the text is most of what the chunk is about.
    """

    def key(chunk: IndexChunk) -> tuple[int, float, int]:
        held = sum(text in chunk.body for text in plan.literals)
        return (-held, -plan.weight(chunk), len(chunk.body))

    return sorted(chunks, key=key)[:_MAX_LITERAL_HITS]


class HybridRetriever:
    """Dense + keyword + symbol retrieval fused with weighted RRF.

    Args:
        store: The repository's chunk store (vectors and full-text index).
        embedder: Embeds the (optionally HyDE-expanded) query.
        symbols: The repository's symbol table, for the exact-symbol channel (optional).
        llm_client: Optional async LLM used for HyDE; ``None`` embeds the raw query.
        config: Retrieval settings (``top_k_dense`` / ``top_k_bm25``); defaults to global config.
        rrf_k: RRF constant; larger values flatten the contribution of top ranks.
    """

    def __init__(
        self,
        store: ChunkStore,
        embedder: CodeEmbedder,
        symbols: SymbolTable | None = None,
        llm_client: HyDEClient | None = None,
        config: Config | None = None,
        rrf_k: int = DEFAULT_RRF_K,
    ) -> None:
        self.store = store
        self.embedder = embedder
        self.symbols = symbols
        self.llm_client = llm_client
        self.config = config or get_config()
        self.rrf_k = rrf_k

    async def retrieve(
        self,
        query: str,
        top_k: int = 20,
        *,
        plan: QueryPlan | None = None,
        code_only: bool = False,
    ) -> list[IndexChunk]:
        """Up to ``top_k`` chunks for ``query``, best first. ``code_only`` skips docs and config."""
        plan = plan or plan_query(query)
        where = "category = 'code'" if code_only else None
        retrieval = self.config.retrieval

        async def dense_search() -> list[IndexChunk]:
            if not await asyncio.to_thread(self.store.has_vectors):
                return []
            vector = await self._query_vector(query)
            return await asyncio.to_thread(
                self.store.search, vector, retrieval.top_k_dense, where=where
            )

        async def literal_search() -> list[IndexChunk]:
            if not plan.literals:
                return []
            hits = await asyncio.to_thread(
                self.store.search_literals, list(plan.literals), where=where
            )
            return rank_literal_hits(hits, plan)

        dense, keyword, literal = await asyncio.gather(
            dense_search(),
            asyncio.to_thread(
                self.store.search_keywords, list(plan.tokens), retrieval.top_k_bm25, where=where
            ),
            literal_search(),
        )
        known = {c.chunk_id: c for c in [*dense, *keyword, *literal]}
        symbol_ids = symbol_matches(query, plan, self.symbols) if self.symbols else []
        missing = [cid for cid in symbol_ids if cid not in known]
        if missing:
            for chunk in await asyncio.to_thread(self.store.get_by_ids, missing):
                known[chunk.chunk_id] = chunk
        if code_only:
            symbol_ids = [c for c in symbol_ids if c in known and known[c].category == "code"]

        symbol_weight = SYMBOL_WEIGHT_LOOKUP if plan.kind == "lookup" else SYMBOL_WEIGHT
        fused = reciprocal_rank_fusion(
            [
                [c.chunk_id for c in dense],
                [c.chunk_id for c in keyword],
                symbol_ids,
                [c.chunk_id for c in literal],
            ],
            k=self.rrf_k,
            weights=[DENSE_WEIGHT, KEYWORD_WEIGHT, symbol_weight, LITERAL_WEIGHT],
        )
        scored = [(cid, score * plan.weight(known[cid])) for cid, score in fused if cid in known]
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return [known[cid] for cid, _ in scored[:top_k]]

    async def _query_vector(self, query: str) -> np.ndarray:
        """Embed the query, expanding it with a HyDE snippet when an LLM is configured."""
        text = query
        if self.llm_client is not None:
            hypothetical = await self._hyde(query)
            if hypothetical:
                text = f"{query}\n{hypothetical}"
        return await asyncio.to_thread(self.embedder.embed_query, text)

    async def _hyde(self, query: str) -> str:
        """Generate a hypothetical answer snippet; return ``""`` if generation fails."""
        assert self.llm_client is not None
        messages = [{"role": "user", "content": _HYDE_USER.format(query=query)}]
        try:
            parts = [token async for token in self.llm_client.stream(messages, _HYDE_SYSTEM)]
        except Exception as exc:
            logger.warning("HyDE generation failed (%s); falling back to raw query", exc)
            logger.debug("HyDE failure detail", exc_info=True)
            return ""
        return "".join(parts).strip()
