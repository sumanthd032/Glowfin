"""Hybrid retrieval: dense vectors, BM25 keywords and exact symbol names, fused by rank.

:class:`HybridRetriever` is the first stage of query-time retrieval. Three channels each rank the
repository's chunks for the question:

* **dense**: nearest neighbours of the question's embedding (meaning, paraphrase);
* **keywords**: BM25 over identifier-aware tokens, with symbol and file names boosted (exact
  words, rare identifiers);
* **symbols**: definitions whose name the question spells out, as written (``select_context``,
  ``NonError.wrap``), as words (``drift checker`` -> ``DriftChecker``) or as a description of
  what the code does (``option value formatter`` -> ``format_option_value``), from the symbol
  table;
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
from itertools import product
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from glowfin.config import Config, get_config
from glowfin.ingestion.keywords import QUERY_STOPWORDS
from glowfin.retrieval.router import QueryPlan, plan_query
from glowfin.storage.symbols import normalise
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


# Role words and the verbs they come from: code names say what a function does
# (``format_option_value``, ``render_node``), questions often say what it is ("the option value
# formatter", "node rendering").
_ROLE_SUFFIXES = ("ers", "er", "ors", "or", "ing", "ations", "ation")


def _singular(word: str) -> str:
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("sses", "xes", "ches", "shes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us", "is")) and len(word) > 3:
        return word[:-1]
    return word


def _verb_forms(word: str) -> list[str]:
    """Verbs a role word may come from: formatter/formatting -> format, parser/parsing -> parse,
    validator/validation -> validate, initialization -> initialize, checker -> check."""
    for suffix in _ROLE_SUFFIXES:
        stem = word.removesuffix(suffix)
        if stem == word or len(stem) < 4:
            continue
        forms = [stem, stem + "e"]
        if stem[-1] == stem[-2]:  # formatt -> format
            forms.append(stem[:-1])
        if suffix.startswith("at"):  # valid(ation) -> validate
            forms.append(stem + "ate")
        return forms
    return []


def described_names(words: Sequence[str]) -> list[str]:
    """Normalised names a run of question words may describe, beyond the words as written:
    plurals made singular (``option values`` -> ``optionvalue``) and a role word at the end
    turned into the verb at the start (``option value formatter`` -> ``formatoptionvalue``)."""
    names: dict[str, None] = {}
    for size in (4, 3, 2):
        for i in range(len(words) - size + 1):
            window = words[i : i + size]
            forms = [dict.fromkeys((w, _singular(w))) for w in window]
            for parts in product(*forms):
                names.setdefault("".join(parts), None)
            for verb in _verb_forms(window[-1]):
                for parts in product(*forms[:-1]):
                    names.setdefault(verb + "".join(parts), None)
    for written in ("".join(words[i : i + n]) for n in (3, 2) for i in range(len(words) - n + 1)):
        names.pop(written, None)  # the words as written are matched first
    return list(names)


def owned_names(words: Sequence[str]) -> list[tuple[str, str]]:
    """(owner, member) pairs a question may name in words: an owner of one or two words, then
    the member within the next three words ("the pytester fixture's getitem method" ->
    ``Pytester.getitem``)."""
    pairs: dict[tuple[str, str], None] = {}
    for i in range(len(words)):
        for width in (1, 2):
            owner = "".join(_singular(w) for w in words[i : i + width])
            start = i + width
            for member in words[start : start + 3]:
                if len(member) >= 3 and member != owner:
                    pairs.setdefault((owner, member), None)
    return list(pairs)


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
    for owner, member in owned_names(words):  # "the pytester fixture's getitem method"
        defs = [
            d
            for d in symbols.by_norm.get(member, [])
            if normalise(d.parent.rsplit(".", 1)[-1]) == owner
        ]
        if 0 < len(defs) <= 3:
            add(defs, 3)
    for name in described_names(words):
        defs = symbols.by_norm.get(name, [])
        if 0 < len(defs) <= 3:
            add(defs, 3)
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
