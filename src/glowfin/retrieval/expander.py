"""Graph neighbours: the callers and callees of the best candidates.

Understanding code often needs its neighbourhood: what a matched function calls and what calls
it. :class:`GraphExpander` looks those up in the symbol table (calls resolved through the same
file and imports, never by a bare common name) for the top first-stage candidates and returns
their chunks. They join the candidates *before* reranking, so a neighbour reaches the prompt only
if the reranker also finds it relevant to the question.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from glowfin.utils.logger import get_logger

if TYPE_CHECKING:
    from glowfin.ingestion.chunker import IndexChunk
    from glowfin.storage.chunks import ChunkStore
    from glowfin.storage.symbols import SymbolTable

logger = get_logger("retrieval.expander")

DEFAULT_SEEDS = 5
DEFAULT_PER_SEED = 3
DEFAULT_LIMIT = 15


class GraphExpander:
    """Finds the chunks around retrieved chunks in the call graph."""

    def __init__(self, symbols: SymbolTable, store: ChunkStore) -> None:
        self.symbols = symbols
        self.store = store

    def neighbours(
        self,
        chunks: list[IndexChunk],
        *,
        seeds: int | None = None,
        per_seed: int | None = None,
        limit: int | None = None,
    ) -> list[IndexChunk]:
        """Callees and callers of the first ``seeds`` chunks that aren't in ``chunks`` already."""
        seeds = DEFAULT_SEEDS if seeds is None else seeds
        per_seed = DEFAULT_PER_SEED if per_seed is None else per_seed
        limit = DEFAULT_LIMIT if limit is None else limit
        seen = {c.chunk_id for c in chunks}
        ids: list[str] = []
        for chunk in chunks[:seeds]:
            related = self.symbols.callees(chunk.chunk_id, per_seed)
            related += self.symbols.callers(chunk.chunk_id, per_seed)
            for chunk_id in related:
                if chunk_id not in seen:
                    seen.add(chunk_id)
                    ids.append(chunk_id)
        found = self.store.get_by_ids(ids[:limit]) if ids else []
        logger.debug("Graph expansion found %d neighbour chunks", len(found))
        return found
