"""Code embedder.

:class:`CodeEmbedder` turns index chunks into dense vectors using the local
``jinaai/jina-embeddings-v2-small-en`` model by default, run with ONNX Runtime (see :mod:`glowfin.models`;
no network call beyond the one-time model download). Embeddings are content-addressed in a
:class:`~glowfin.utils.cache.DiskCache`: a chunk is only run through the model when the hash
of its embed-text is not already cached, so re-indexing an unchanged repo is nearly free.

The model is loaded lazily on first use and can be injected for testing, keeping unit tests
free of the heavyweight download.
"""

from __future__ import annotations

from functools import cached_property
from typing import TYPE_CHECKING, Protocol

import numpy as np

from glowfin.ingestion.chunker import search_text
from glowfin.utils.logger import get_logger

if TYPE_CHECKING:
    from collections.abc import Callable

    from glowfin.ingestion.chunker import IndexChunk
    from glowfin.utils.cache import DiskCache

logger = get_logger("ingestion.embedder")

DEFAULT_MODEL = "jinaai/jina-embeddings-v2-small-en"
DEFAULT_DIMENSION = 512  # a fallback only: the width is read from the model itself
# One text per forward pass: faster on a CPU for every model tried (no padding, and ALiBi's
# batch x heads x seq x seq attention tensor stays small; ~1.4x for the code model), and the
# same path queries take. For 8-bit models it also keeps vectors reproducible: they quantize
# activations with a range taken over the whole batch, so in a batch a text's vector depends on
# its neighbours. Measured on 120 Prometheus chunks with the 8-bit code model against full
# precision: batch 1 scored cosine 0.990 (worst 0.979), batch 8 0.984 (worst 0.952).
_BATCH_SIZE = 1
# Texts encoded between progress reports (sorted by length, so each slice pads little). Small
# enough that a run asked to stop ends within seconds.
_PROGRESS_SLICE = 32


class _EncoderModel(Protocol):
    """Minimal interface the embedder needs from an embedding model."""

    def encode(
        self, sentences: list[str], *, batch_size: int = 8, normalize_embeddings: bool = True
    ) -> np.ndarray: ...


class CodeEmbedder:
    """Embeds index chunks into a ``(N, dimension)`` float32 matrix, with disk caching.

    Args:
        model_name: Model id (see :mod:`glowfin.models.registry`).
        cache: Optional :class:`DiskCache` for per-chunk embedding reuse.
        dimension: Embedding dimension (used to assemble empty results / validate).
        model: Pre-built encoder (injected in tests to avoid loading the real model).
    """

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        cache: DiskCache | None = None,
        dimension: int = DEFAULT_DIMENSION,
        model: _EncoderModel | None = None,
    ) -> None:
        self.model_name = model_name
        self.cache = cache
        self.dimension = dimension
        self._model = model

    @property
    def model(self) -> _EncoderModel:
        """Load the embedding model on first use (downloading it once if needed)."""
        if self._model is None:
            from glowfin.models import load_embedder

            self._model = load_embedder(self.model_name, self.dimension)
        return self._model

    @staticmethod
    def embed_text_for(chunk: IndexChunk) -> str:
        """The text embedded for a chunk: a header placing it (path, enclosing definition,
        kind), then its code. See :func:`glowfin.ingestion.chunker.search_text`."""
        return search_text(chunk)

    @cached_property
    def fingerprint(self) -> str:
        """The exact weights (name, revision, ONNX file) behind this embedder's vectors."""
        from glowfin.models import embedder_fingerprint

        return embedder_fingerprint(self.model_name)

    def _cache_key(self, text: str) -> str:
        # Keyed by the exact weights, so vectors from different models, or from the 8-bit and
        # full-precision exports of one model, never mix.
        from glowfin.utils.cache import DiskCache

        return DiskCache.make_key(f"{self.fingerprint}\n{text}")

    def embed(
        self,
        chunks: list[IndexChunk],
        on_progress: Callable[[int, int], None] | None = None,
    ) -> np.ndarray:
        """Embed ``chunks`` and return a ``(len(chunks), dimension)`` float32 array.

        Cached chunks are served from disk; only cache misses are run through the model.
        ``on_progress(done, total)`` is called as the misses are encoded. Row order matches the
        input order.
        """
        if not chunks:
            return np.empty((0, self.dimension), dtype=np.float32)

        texts = [self.embed_text_for(c) for c in chunks]
        keys = [self._cache_key(t) for t in texts]
        vectors: list[np.ndarray | None] = [None] * len(chunks)

        miss_indices: list[int] = []
        for i, key in enumerate(keys):
            cached = self.cache.get(key) if self.cache is not None else None
            if cached is not None:
                vectors[i] = np.asarray(cached, dtype=np.float32)
            else:
                miss_indices.append(i)

        if miss_indices:
            # Longest first: similar lengths batch together, and the slow part comes early, so
            # the progress estimate errs on the pessimistic side.
            miss_indices.sort(key=lambda i: len(texts[i]), reverse=True)
            total = len(miss_indices)
            for start in range(0, total, _PROGRESS_SLICE):
                batch = miss_indices[start : start + _PROGRESS_SLICE]
                encoded = self._encode([texts[i] for i in batch])
                for pos, i in enumerate(batch):
                    vector = np.asarray(encoded[pos], dtype=np.float32)
                    vectors[i] = vector
                    if self.cache is not None:
                        self.cache.set(keys[i], vector)
                if on_progress is not None:
                    on_progress(min(start + len(batch), total), total)

        return np.vstack([v for v in vectors if v is not None]).astype(np.float32)

    def embed_query(self, query: str) -> np.ndarray:
        """Embed a single query string into a ``(dimension,)`` float32 vector (with the
        prefix the model wants before queries, if any)."""
        prefix = str(getattr(self.model, "query_prefix", "") or "")
        row: np.ndarray = self._encode([prefix + query])[0]
        return np.asarray(row, dtype=np.float32)

    def _encode(self, texts: list[str]) -> np.ndarray:
        result = self.model.encode(texts, batch_size=_BATCH_SIZE, normalize_embeddings=True)
        return np.asarray(result, dtype=np.float32)
