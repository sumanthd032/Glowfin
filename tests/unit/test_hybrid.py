"""Unit tests for rank fusion and the HybridRetriever orchestration (no models loaded)."""

from __future__ import annotations

from typing import Any

import numpy as np

from glowfin.ingestion.chunker import IndexChunk
from glowfin.retrieval.hybrid import (
    HybridRetriever,
    described_names,
    reciprocal_rank_fusion,
)
from glowfin.storage.symbols import DefRow, SymbolTable


def make_chunk(chunk_id: str, language: str = "python") -> IndexChunk:
    return IndexChunk(
        file_path=f"{chunk_id}.py",
        symbol_name=chunk_id,
        symbol_type="function",
        signature=f"def {chunk_id}()",
        docstring="",
        body=f"def {chunk_id}(): pass",
        start_line=1,
        end_line=1,
        language=language,
        token_count=5,
        chunk_id=chunk_id,
    )


# --- reciprocal_rank_fusion ---------------------------------------------------


def test_rrf_rewards_agreement_across_lists() -> None:
    fused = dict(reciprocal_rank_fusion([["a", "b", "c"], ["b", "d", "a"]], k=60))
    assert fused["a"] > fused["c"]
    assert fused["b"] > fused["d"]
    assert set(fused) == {"a", "b", "c", "d"}


def test_rrf_orders_by_score_descending() -> None:
    fused = reciprocal_rank_fusion([["x", "y", "z"]], k=60)
    assert [cid for cid, _ in fused] == ["x", "y", "z"]


def test_rrf_weights_scale_a_lists_say() -> None:
    fused = reciprocal_rank_fusion([["a"], ["b"]], k=60, weights=[1.0, 2.0])
    assert [cid for cid, _ in fused] == ["b", "a"]


def test_rrf_empty_input_is_empty() -> None:
    assert reciprocal_rank_fusion([]) == []


# --- HybridRetriever ----------------------------------------------------------


class FakeStore:
    def __init__(
        self,
        dense: list[IndexChunk],
        keyword: list[IndexChunk] | None = None,
        others: list[IndexChunk] | None = None,
    ) -> None:
        self.dense = dense
        self.keyword = keyword or []
        self.by_id = {c.chunk_id: c for c in [*self.dense, *self.keyword, *(others or [])]}
        self.where: list[str | None] = []

    def search(
        self, vector: np.ndarray, top_k: int, *, where: str | None = None
    ) -> list[IndexChunk]:
        self.where.append(where)
        return [c for c in self.dense if where is None or c.category == "code"][:top_k]

    def search_keywords(
        self, tokens: list[str], top_k: int, *, where: str | None = None
    ) -> list[IndexChunk]:
        return [c for c in self.keyword if where is None or c.category == "code"][:top_k]

    def search_literals(
        self, literals: list[str], limit: int = 200, *, where: str | None = None
    ) -> list[IndexChunk]:
        return [c for c in self.by_id.values() if any(t in c.body for t in literals)][:limit]

    def get_by_ids(self, ids: list[str]) -> list[IndexChunk]:
        return [self.by_id[i] for i in ids if i in self.by_id]

    def has_vectors(self) -> bool:
        return bool(self.dense)


class FakeEmbedder:
    def __init__(self) -> None:
        self.seen: list[str] = []

    def embed_query(self, text: str) -> np.ndarray:
        self.seen.append(text)
        return np.zeros(4, dtype=np.float32)


class FakeLLM:
    def __init__(self, snippet: str) -> None:
        self._snippet = snippet

    async def stream(self, messages: list[dict[str, str]], system: str | None = None) -> Any:
        for token in self._snippet.split():
            yield token + " "


def _retriever(store: FakeStore, **kwargs: Any) -> tuple[HybridRetriever, FakeEmbedder]:
    embedder = kwargs.pop("embedder", FakeEmbedder())
    return HybridRetriever(store, embedder, **kwargs), embedder  # type: ignore[arg-type]


async def test_retrieve_fuses_dense_and_keyword_results() -> None:
    a, b, d = make_chunk("a"), make_chunk("b"), make_chunk("d")
    retriever, _ = _retriever(FakeStore([a, b], keyword=[d, a]))
    ids = [c.chunk_id for c in await retriever.retrieve("query", top_k=4)]
    assert ids[0] == "a"  # found by both channels
    assert set(ids) == {"a", "b", "d"}


async def test_exact_symbol_names_join_from_the_symbol_table() -> None:
    target = make_chunk("validator")
    store = FakeStore([make_chunk("a"), make_chunk("b")])
    store.by_id[target.chunk_id] = target
    table = SymbolTable(
        [DefRow("v.py", "CitationValidator", "", "class", 1, 9, "validator")], [], []
    )
    retriever, _ = _retriever(store, symbols=table)
    ids = [c.chunk_id for c in await retriever.retrieve("how does the citation validator work")]
    assert ids[0] == "validator"


async def test_code_described_by_what_it_does_joins_from_the_symbol_table() -> None:
    rows = [
        DefRow("u.py", "_format_option_value", "", "function", 1, 9, "fmt"),
        DefRow("p.py", "render_node", "", "method", 1, 9, "render"),
        DefRow("c.py", "OptionValue", "", "class", 1, 9, "value"),
        DefRow("t.py", "getitem", "Pytester", "method", 1, 9, "getitem"),
        DefRow("m.py", "getitem", "Mapping", "method", 1, 9, "other"),
        DefRow("n.py", "getitem", "Node", "method", 1, 9, "other"),
        DefRow("s.py", "getitem", "Sequence", "method", 1, 9, "other"),
    ]
    store = FakeStore([make_chunk("a"), make_chunk("b")])
    for row in rows:
        store.by_id[row.chunk_id or ""] = make_chunk(row.chunk_id or "")
    retriever, _ = _retriever(store, symbols=SymbolTable(rows, [], []))
    for question, wanted in [
        ("How would you refactor the configuration option value formatter?", "fmt"),
        ("What does node rendering do with return annotations?", "render"),
        ("Where are option values parsed?", "value"),
        ("How does the pytester fixture's getitem method build an item?", "getitem"),
    ]:
        ids = [c.chunk_id for c in await retriever.retrieve(question)]
        assert wanted in ids, question
        assert "other" not in ids, question


def test_described_names_keep_unrelated_words_apart() -> None:
    names = described_names(["string", "formatting", "checker"])
    assert "checkstringformatting" in names and "formatstring" in names
    assert "stringformattingchecker" not in names  # as written: matched before these
    assert described_names(["thing"]) == []


async def test_code_holding_the_quoted_text_joins_and_ranks_above_tests_and_docs() -> None:
    def holding(chunk_id: str, path: str, body: str, language: str = "go") -> IndexChunk:
        chunk = make_chunk(chunk_id, language=language)
        chunk.file_path, chunk.body = path, body
        return chunk

    routes = holding("routes", "web/web.go", 'router.Get("/federate", h.federation)')
    test = holding("test", "web/web_test.go", 'get("/federate"); get("/federate?match[]=up")')
    docs = holding("docs", "docs/federation.md", "Scrape /federate", language="markdown")
    elsewhere = holding("other", "web/api.go", 'router.Get("/query", h.query)')
    store = FakeStore([make_chunk("a"), make_chunk("b")], others=[test, docs, elsewhere, routes])
    retriever, _ = _retriever(store)
    found = [c.chunk_id for c in await retriever.retrieve("where is /federate handled?")]
    assert "other" not in found
    assert found.index("routes") < found.index("test") < found.index("docs")
    assert found[0] == "routes"


async def test_docs_rank_below_code_for_code_questions_and_drift_skips_them() -> None:
    readme = make_chunk("readme", language="markdown")
    code = make_chunk("code")
    store = FakeStore([readme, code])
    retriever, _ = _retriever(store)
    ranked = [c.chunk_id for c in await retriever.retrieve("how are retries scheduled")]
    assert ranked == ["code", "readme"]
    only_code = await retriever.retrieve("how are retries scheduled", code_only=True)
    assert [c.chunk_id for c in only_code] == ["code"]
    assert store.where[-1] == "category = 'code'"


async def test_retrieve_without_llm_embeds_raw_query() -> None:
    retriever, embedder = _retriever(FakeStore([make_chunk("a")]))
    await retriever.retrieve("how does auth work")
    assert embedder.seen == ["how does auth work"]


async def test_before_any_vector_the_question_is_not_embedded() -> None:
    store = FakeStore([], keyword=[make_chunk("a")])
    retriever, embedder = _retriever(store)
    found = await retriever.retrieve("how does auth work")
    assert [c.chunk_id for c in found] == ["a"]
    assert embedder.seen == [] and store.where == []


async def test_retrieve_with_llm_expands_query_via_hyde() -> None:
    retriever, embedder = _retriever(
        FakeStore([make_chunk("a")]), llm_client=FakeLLM("def authenticate(user): ...")
    )
    await retriever.retrieve("how does auth work")
    assert embedder.seen[0].startswith("how does auth work")
    assert "authenticate" in embedder.seen[0]


async def test_hyde_failure_falls_back_to_raw_query() -> None:
    class BrokenLLM:
        async def stream(self, messages: list[dict[str, str]], system: str | None = None) -> Any:
            raise RuntimeError("backend down")
            yield  # pragma: no cover - makes this an async generator

    retriever, embedder = _retriever(FakeStore([make_chunk("a")]), llm_client=BrokenLLM())
    results = await retriever.retrieve("how does auth work")
    assert embedder.seen == ["how does auth work"]
    assert [c.chunk_id for c in results] == ["a"]
