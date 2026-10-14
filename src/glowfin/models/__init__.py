"""Local models: pinned specs, cache-first file lookup, and ONNX Runtime inference.

``load_embedder`` and ``load_cross_encoder`` are what the rest of Glowfin calls. Each loaded
model is kept for the life of the process, so a server or a long CLI command pays the load cost
once. :func:`preload` starts those loads on a background thread (ONNX Runtime releases the GIL
while loading), so they overlap with the rest of startup instead of adding to it.
"""

from __future__ import annotations

import threading
from collections.abc import Iterable
from functools import lru_cache
from typing import TYPE_CHECKING

from glowfin.models.onnx import OnnxCrossEncoder, OnnxEmbedder, create_session, load_tokenizer
from glowfin.models.registry import (
    DEFAULT_MODELS,
    EMBEDDER,
    NLI,
    PRECISE_RERANKER,
    RERANKER,
    ModelSpec,
    fingerprint,
    resolve,
)
from glowfin.models.store import ModelNotAvailableError, download, is_cached, locate
from glowfin.utils.logger import get_logger

if TYPE_CHECKING:
    from glowfin.config import Config

logger = get_logger("models")

__all__ = [
    "DEFAULT_MODELS",
    "EMBEDDER",
    "NLI",
    "PRECISE_RERANKER",
    "RERANKER",
    "ModelNotAvailableError",
    "ModelSpec",
    "OnnxCrossEncoder",
    "OnnxEmbedder",
    "configured_models",
    "download",
    "embedder_fingerprint",
    "fingerprint",
    "is_cached",
    "load_cross_encoder",
    "load_embedder",
    "preload",
    "resolve",
]


def configured_models(config: Config) -> list[ModelSpec]:
    """The models ``config`` uses: embedder, rerankers and the NLI checker."""
    rerankers = [config.retrieval.reranker, config.retrieval.precise_reranker]
    return [
        resolve(config.index.embedding_model, "embedder"),
        *(resolve(name, "cross-encoder") for name in rerankers if name),
        NLI,
    ]


# One lock per model, so a background preload and a foreground request never load it twice.
_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock_for(key: str) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.Lock())


def embedder_fingerprint(name: str) -> str:
    """Fingerprint of the embedding model ``name`` resolves to (see :func:`fingerprint`)."""
    return fingerprint(resolve(name, "embedder"))


def load_embedder(name: str, dimension: int = 512) -> OnnxEmbedder:
    """Load (downloading once if needed) the embedding model called ``name``."""
    with _lock_for(f"embedder:{name}"):
        return _load_embedder(name, dimension)


def load_cross_encoder(name: str) -> OnnxCrossEncoder:
    """Load (downloading once if needed) the cross-encoder called ``name``."""
    with _lock_for(f"cross-encoder:{name}"):
        return _load_cross_encoder(name)


def preload(embedder: str | None = None, cross_encoders: Iterable[str] = ()) -> threading.Thread:
    """Start loading already-downloaded models on a background thread and return it.

    Models that are not cached are skipped (downloading is the foreground's job, with progress
    and a clear message). Failures are left for the foreground load to report. The thread is
    deliberately not a daemon: if the command finishes first, the interpreter waits for the load
    to complete rather than tearing ONNX Runtime down mid-load, which aborts the process.
    """
    jobs: list[tuple[str, str]] = []
    if embedder and is_cached(resolve(embedder, "embedder")):
        jobs.append(("embedder", embedder))
    jobs += [("cross-encoder", n) for n in cross_encoders if is_cached(resolve(n, "cross-encoder"))]

    def work() -> None:
        try:
            for kind, name in jobs:
                if kind == "embedder":
                    load_embedder(name)
                else:
                    load_cross_encoder(name)
        except Exception:  # noqa: BLE001 - reported again, properly, by the real load
            logger.debug("Background model preload failed", exc_info=True)

    thread = threading.Thread(target=work, name="glowfin-preload")
    thread.start()
    return thread


@lru_cache(maxsize=4)
def _load_embedder(name: str, dimension: int) -> OnnxEmbedder:
    spec = resolve(name, "embedder")
    files = locate(spec)
    logger.info("Loading embedding model %s", spec.name)
    tokenizer = load_tokenizer(files, spec.max_length)
    return OnnxEmbedder(
        create_session(files[spec.onnx_file]),
        tokenizer,
        dimension,
        pooling=spec.pooling,
        query_prefix=spec.query_prefix,
    )


@lru_cache(maxsize=4)
def _load_cross_encoder(name: str) -> OnnxCrossEncoder:
    spec = resolve(name, "cross-encoder")
    files = locate(spec)
    logger.info("Loading cross-encoder %s", spec.name)
    tokenizer = load_tokenizer(files, spec.max_length)
    return OnnxCrossEncoder(create_session(files[spec.onnx_file]), tokenizer)
