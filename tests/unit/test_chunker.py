"""Unit tests for the syntax-tree chunker (split along definitions, merge small siblings)."""

from __future__ import annotations

from glowfin.ingestion.chunker import SemanticChunker, chunk_header, count_tokens, search_text
from glowfin.ingestion.documents import parse_document
from glowfin.ingestion.parser import TreeSitterParser


def _chunks(source: str, **kwargs: int) -> list:
    parsed = TreeSitterParser().parse_file("pkg/mod.py", source, "python")
    return SemanticChunker(**kwargs).chunk_file(parsed)


def _function(name: str, statements: int) -> str:
    body = "".join(
        f"    value_{i} = compute(arg_{i}, other_{i}) + offset_{i}\n" for i in range(statements)
    )
    return f"def {name}(x):\n{body}    return x\n"


def _assert_disjoint_and_covering(chunks: list, source: str) -> None:
    covered: set[int] = set()
    for chunk in chunks:
        lines = set(range(chunk.start_line, chunk.end_line + 1))
        assert not covered & lines, "chunks must not overlap"
        covered |= lines
    code_lines = {i for i, line in enumerate(source.splitlines(), start=1) if line.strip()}
    assert code_lines <= covered, "every non-blank line belongs to a chunk"


def test_small_definition_is_one_chunk_with_its_name() -> None:
    (chunk,) = _chunks("def add(a, b):\n    '''Add.'''\n    return a + b\n", merge_tokens=0)
    assert (chunk.symbol_name, chunk.symbol_type) == ("add", "function")
    assert chunk.body.startswith("def add")
    assert chunk.token_count == count_tokens(chunk.body)


def test_class_over_budget_splits_into_header_and_methods() -> None:
    source = "class Big:\n    '''Doc.'''\n    LIMIT = 3\n\n" + "".join(
        "    " + line + "\n" for name in ("one", "two") for line in _function(name, 12).splitlines()
    )
    chunks = _chunks(source, max_tokens=200, merge_tokens=0)
    names = [(c.qualified_name, c.symbol_type) for c in chunks]
    assert names == [("Big", "class"), ("Big.one", "method"), ("Big.two", "method")]
    assert "LIMIT = 3" in chunks[0].body
    _assert_disjoint_and_covering(chunks, source)


def test_small_siblings_merge_within_budget() -> None:
    source = "".join(f"def f{i}():\n    return {i}\n\n" for i in range(4))
    merged = _chunks(source, merge_tokens=64)
    assert len(merged) == 1
    assert merged[0].symbol_name == "f0, f1, f2, f3"
    # Unmerged, each one-liner is below the noise floor and would be lost.
    assert _chunks(source, merge_tokens=0) == []
    assert len(_chunks(source, merge_tokens=0, min_tokens=1)) == 4


def test_long_function_becomes_consecutive_windows_without_overlap() -> None:
    source = _function("long", 60)
    assert count_tokens(source) > 200
    chunks = _chunks(source, max_tokens=200)
    assert len(chunks) > 1
    assert [c.part for c in chunks] == list(range(len(chunks)))
    assert all(c.part_total == len(chunks) and c.symbol_name == "long" for c in chunks)
    assert all(c.token_count <= 200 for c in chunks)
    _assert_disjoint_and_covering(chunks, source)


def test_overlap_repeats_lines_when_asked() -> None:
    chunks = _chunks(_function("long", 60), max_tokens=200, overlap_tokens=30)
    assert any(b.start_line <= a.end_line for a, b in zip(chunks, chunks[1:], strict=False))


def test_single_line_longer_than_the_budget_terminates() -> None:
    giant = "ITEMS = [" + ", ".join(f"item_{i}" for i in range(400)) + "]\n"
    chunks = _chunks(giant + "\ndef f():\n    return ITEMS\n", max_tokens=128)
    assert any("item_399" in c.body for c in chunks)


def test_module_code_between_definitions_is_kept() -> None:
    source = '"""Module doc."""\nimport os\n\nTIMEOUT = 30\n\n\n' + _function("f", 30)
    chunks = _chunks(source, max_tokens=200, merge_tokens=0)
    module = chunks[0]
    assert module.symbol_type == "module"
    assert "TIMEOUT = 30" in module.body
    assert module.start_line == 1


def test_notebook_outputs_between_cells_are_not_indexed() -> None:
    content = (
        '{\n "cells": [\n  {\n   "cell_type": "code",\n   "outputs": ["BIG OUTPUT"],\n'
        '   "source": [\n    "x = load()\\n",\n    "print(x)"\n   ]\n  }\n ]\n}\n'
    )
    chunks = SemanticChunker(min_tokens=1).chunk_file(
        parse_document("nb.ipynb", content, "notebook")
    )
    assert len(chunks) == 1
    assert "BIG OUTPUT" not in chunks[0].body
    assert "load()" in chunks[0].body


def test_chunk_ids_are_stable_and_unique() -> None:
    source = "".join(_function(f"f{i}", 3) + "\n\n" for i in range(5))
    first = [c.chunk_id for c in _chunks(source, merge_tokens=0)]
    again = [c.chunk_id for c in _chunks(source, merge_tokens=0)]
    assert first == again
    assert len(set(first)) == len(first)


def test_header_places_the_chunk() -> None:
    source = "class Store:\n" + "".join(
        "    " + line + "\n" for line in _function("save", 40).splitlines()
    )
    chunks = _chunks(source, max_tokens=150, merge_tokens=0)
    later = next(c for c in chunks if c.part > 0)
    header = chunk_header(later)
    assert header.startswith("pkg/mod.py: Store.save (method, part ")
    assert "def save(x)" in header  # a later window repeats the signature it lacks
    assert search_text(later).endswith(later.body)


def test_overlap_must_be_smaller_than_max() -> None:
    import pytest

    with pytest.raises(ValueError):
        SemanticChunker(max_tokens=10, overlap_tokens=10)
