"""Integration tests for query-time retrieval over a real (tiny) index, with fake models."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pytest

from glowfin.config import Config
from glowfin.ingestion.embedder import CodeEmbedder
from glowfin.retrieval.expander import GraphExpander
from glowfin.retrieval.hybrid import HybridRetriever
from glowfin.retrieval.reranker import CrossEncoderReranker
from glowfin.storage.chunks import ChunkStore
from glowfin.storage.pipeline import IndexingPipeline
from glowfin.storage.symbols import SymbolStore

_DIM = 16


class FakeEncoder:
    """Deterministic encoder mapping text to a fixed-size vector via its hash."""

    def encode(self, sentences: list[str], **kwargs: object) -> np.ndarray:
        rows = []
        for text in sentences:
            digest = hashlib.sha256(text.encode()).digest()
            rows.append(np.frombuffer(digest[:_DIM], dtype=np.uint8).astype(np.float32) / 255.0)
        return np.vstack(rows)


class FakeCrossEncoder:
    """Scores a (query, text) pair by counting query-token occurrences in the text."""

    def predict(self, sentences: list[list[str]], **kwargs: object) -> list[float]:
        return [
            float(sum(text.lower().count(term) for term in query.lower().split()))
            for query, text in sentences
        ]


FILES = {
    "auth.py": "import os\n\n\ndef hash_password(pw):\n    salted = os.urandom(8) + pw\n"
    "    return _digest(salted)\n\n\ndef _digest(value):\n    return value[::-1]\n",
    "router.py": 'def handle_route(path):\n    """Dispatch an incoming route."""\n'
    "    return resolve(path)\n\n\ndef resolve(path):\n    return path.strip('/')\n",
    "models.py": "from auth import hash_password\n\n\nclass User:\n"
    "    def __init__(self, name):\n        self.name = name\n\n"
    "    def greet(self):\n        return hash_password(self.name)\n",
}


@pytest.fixture
def indexed(tmp_path: Path) -> tuple[str, Path, CodeEmbedder]:
    repo = tmp_path / "demo"
    repo.mkdir()
    for rel, content in FILES.items():
        (repo / rel).write_text(content, encoding="utf-8")
    embedder = CodeEmbedder(dimension=_DIM, model=FakeEncoder())
    data_dir = tmp_path / "data"
    config = Config(data_dir=data_dir)  # type: ignore[call-arg]
    pipeline = IndexingPipeline(data_dir=data_dir, config=config, embedder=embedder)
    pipeline.chunker.merge_tokens = 0  # one chunk per function, to see each one move
    pipeline.chunker.min_tokens = 1
    result = pipeline.index(repo, name="demo")
    return result.repo_id, data_dir, embedder


def _retriever(repo_id: str, data_dir: Path, embedder: CodeEmbedder) -> HybridRetriever:
    return HybridRetriever(
        ChunkStore(repo_id, data_dir),
        embedder,
        symbols=SymbolStore(repo_id, data_dir).load(),
        config=Config(data_dir=data_dir),  # type: ignore[call-arg]
    )


async def test_hybrid_retrieve_finds_the_named_function(
    indexed: tuple[str, Path, CodeEmbedder],
) -> None:
    retriever = _retriever(*indexed)
    # The fake embedder ranks at random, so the words and the symbol name must carry this.
    chunks = await retriever.retrieve("how does hash password work", top_k=5)
    assert chunks[0].symbol_name == "hash_password"


async def test_lookup_by_identifier(indexed: tuple[str, Path, CodeEmbedder]) -> None:
    retriever = _retriever(*indexed)
    chunks = await retriever.retrieve("what does handle_route return", top_k=5)
    assert chunks[0].symbol_name == "handle_route"


async def test_reranker_orders_by_relevance(indexed: tuple[str, Path, CodeEmbedder]) -> None:
    candidates = await _retriever(*indexed).retrieve("route path", top_k=10)
    reranker = CrossEncoderReranker(model=FakeCrossEncoder())
    ranked = reranker.rerank("route path", candidates, top_k=2)
    assert ranked[0].file_path == "router.py"


def test_graph_neighbours_follow_resolved_calls(
    indexed: tuple[str, Path, CodeEmbedder],
) -> None:
    repo_id, data_dir, _ = indexed
    store = ChunkStore(repo_id, data_dir)
    table = SymbolStore(repo_id, data_dir).load()
    greet = store.get_by_ids([next(d.chunk_id for d in table.defs if d.name == "greet")])  # type: ignore[list-item]
    neighbours = GraphExpander(table, store).neighbours(greet)
    assert "hash_password" in {c.symbol_name for c in neighbours}


def test_graph_neighbours_respect_the_limit(indexed: tuple[str, Path, CodeEmbedder]) -> None:
    repo_id, data_dir, _ = indexed
    store = ChunkStore(repo_id, data_dir)
    table = SymbolStore(repo_id, data_dir).load()
    seeds = store.get_by_ids([d.chunk_id for d in table.defs if d.chunk_id])  # type: ignore[misc]
    assert len(GraphExpander(table, store).neighbours(seeds, limit=1)) <= 1
