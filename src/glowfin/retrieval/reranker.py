"""Cross-encoder reranker.

Hybrid retrieval (RRF over dense + BM25) is fast but coarse: it scores the query and each chunk
independently. :class:`CrossEncoderReranker` refines the shortlist by feeding each
``(query, chunk)`` pair *together* through a cross-encoder (``ms-marco-MiniLM-L-6-v2``), which
attends across both texts and gives a far better relevance estimate. It is the precision stage:
it reorders the ~20 hybrid candidates and keeps the top ``k`` (default 8) for generation.

The model is loaded lazily and can be injected for testing, keeping unit tests off the download.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from glowfin.utils.logger import get_logger

if TYPE_CHECKING:
    from collections.abc import Sequence

    import numpy as np

    from glowfin.ingestion.chunker import IndexChunk

logger = get_logger("retrieval.reranker")

DEFAULT_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
# Cap on the chunk text shown to the cross-encoder; its context window is small and the leading
# lines (signature + docstring + start of body) carry the relevance signal.
_MAX_CHARS = 2000


class _CrossEncoderModel(Protocol):
    """Minimal interface the reranker needs from a CrossEncoder-like model."""

    def predict(self, sentences: list[list[str]]) -> Sequence[float] | np.ndarray: ...


def chunk_preview(chunk: IndexChunk, max_chars: int = _MAX_CHARS) -> str:
    """The text shown to the reranker: the chunk's header (path, definition, kind), then its
    code, cut to ``max_chars``."""
    from glowfin.ingestion.chunker import search_text

    return search_text(chunk)[:max_chars]


class CrossEncoderReranker:
    """Reorders candidate chunks by cross-encoder relevance to the query.

    Args:
        model_name: Cross-encoder id (see :mod:`glowfin.models.registry`).
        model: Pre-built cross-encoder (injected in tests to avoid the model download).
        max_chars: Max characters of chunk text scored per pair.
    """

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        model: _CrossEncoderModel | None = None,
        max_chars: int | None = None,
    ) -> None:
        self.model_name = model_name
        self._max_chars = max_chars
        self._model = model

    @property
    def relevance_threshold(self) -> float:
        """Score above which a chunk counts as related to the query, for this model."""
        from glowfin.models.registry import resolve

        return resolve(self.model_name, "cross-encoder").relevance_threshold

    @property
    def model(self) -> _CrossEncoderModel:
        """Load the cross-encoder on first use (downloading it once if needed)."""
        if self._model is None:
            from glowfin.models import load_cross_encoder

            self._model = load_cross_encoder(self.model_name)
        return self._model

    def rerank(self, query: str, chunks: list[IndexChunk], top_k: int = 8) -> list[IndexChunk]:
        """Return the ``top_k`` chunks most relevant to ``query``, best first."""
        return [chunk for chunk, _ in self.rerank_with_scores(query, chunks, top_k)]

    def rerank_with_scores(
        self, query: str, chunks: list[IndexChunk], top_k: int = 8
    ) -> list[tuple[IndexChunk, float]]:
        """Like :meth:`rerank`, but keep each chunk's relevance score (a raw logit).

        For ``ms-marco-MiniLM-L-6-v2``, scores above 0 indicate a relevant passage and strongly
        negative scores an unrelated one, which lets callers reject weak matches outright.
        """
        if not chunks:
            return []
        max_chars = self._max_chars or _MAX_CHARS
        pairs = [[query, chunk_preview(c, max_chars)] for c in chunks]
        scores = [float(s) for s in self.model.predict(pairs)]
        ranked = sorted(zip(chunks, scores, strict=True), key=lambda p: p[1], reverse=True)
        return ranked[:top_k]
