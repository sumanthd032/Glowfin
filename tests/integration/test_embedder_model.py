"""Integration tests for the real local models (embedder, reranker, NLI checker).

Skipped unless ``GLOWFIN_RUN_MODEL_TESTS=1``: the models are a one-time download of about
1 GB. They check that each ONNX model loads from the cache and behaves sensibly.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest

from glowfin.generation.scorer import GroundingScorer
from glowfin.ingestion.chunker import IndexChunk, count_tokens
from glowfin.ingestion.embedder import DEFAULT_DIMENSION, CodeEmbedder
from glowfin.retrieval.reranker import CrossEncoderReranker
from glowfin.utils.cache import DiskCache

pytestmark = pytest.mark.skipif(
    os.environ.get("GLOWFIN_RUN_MODEL_TESTS") != "1",
    reason="set GLOWFIN_RUN_MODEL_TESTS=1 to run the real-model tests",
)


def _chunk(name: str = "add", body: str = "def add(a, b):\n    return a + b") -> IndexChunk:
    return IndexChunk(
        file_path="m.py",
        symbol_name=name,
        symbol_type="function",
        signature=body.splitlines()[0],
        docstring="",
        body=body,
        start_line=1,
        end_line=len(body.splitlines()),
        language="python",
        token_count=count_tokens(body),
    )


def test_real_embedder_shape_cache_and_normalisation(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path, namespace="embeddings")
    embedder = CodeEmbedder(cache=cache)

    first = embedder.embed([_chunk()])
    assert first.shape == (1, DEFAULT_DIMENSION)
    assert first.dtype == np.float32
    assert np.linalg.norm(first[0]) == pytest.approx(1.0, abs=1e-4)
    assert cache.misses == 1

    second = embedder.embed([_chunk()])
    assert cache.hits == 1
    assert np.allclose(first, second)


def test_real_reranker_prefers_the_relevant_chunk() -> None:
    relevant = _chunk("parse_config", "def parse_config(path):\n    return toml.load(path)")
    unrelated = _chunk("draw_circle", "def draw_circle(r):\n    return math.pi * r * r")
    ranked = CrossEncoderReranker().rerank_with_scores(
        "how is the config file parsed", [unrelated, relevant], top_k=2
    )
    assert ranked[0][0].symbol_name == "parse_config"


def test_real_precise_reranker_prefers_the_relevant_chunk() -> None:
    from glowfin.models import PRECISE_RERANKER

    relevant = _chunk("parse_config", "def parse_config(path):\n    return toml.load(path)")
    unrelated = _chunk("draw_circle", "def draw_circle(r):\n    return math.pi * r * r")
    ranked = CrossEncoderReranker(PRECISE_RERANKER.name).rerank_with_scores(
        "how is the config file parsed", [unrelated, relevant], top_k=2
    )
    assert ranked[0][0].symbol_name == "parse_config"


def test_real_nli_detects_entailment_and_contradiction() -> None:
    scorer = GroundingScorer()
    premise = "def timeout():\n    return 30  # seconds"
    supported = scorer.classify(premise, "The timeout is 30 seconds.")
    contradicted = scorer.classify(premise, "The timeout is 5 minutes.")
    assert supported["entailment"] > contradicted["entailment"]
