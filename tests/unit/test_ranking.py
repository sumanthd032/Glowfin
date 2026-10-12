"""Unit tests for the final ranking after the reranker: priors and the supporting-chunk cap."""

from __future__ import annotations

from glowfin.api.engine import _apply_prior
from glowfin.ingestion.chunker import IndexChunk
from glowfin.retrieval.router import plan_query


def _chunk(path: str, language: str = "python") -> IndexChunk:
    return IndexChunk(path, path, "function", "", "", "", 1, 2, language, 3, chunk_id=path)


def test_code_questions_keep_most_of_the_context_for_code() -> None:
    docs = [_chunk(f"docs/guide{i}.md", "markdown") for i in range(4)]
    tests = [_chunk(f"tests/test_{i}.py") for i in range(4)]
    code = [_chunk("src/retry.py")]
    # The reranker loves the docs and tests; code scores lowest.
    scored = [(c, 9.0) for c in docs] + [(c, 8.0) for c in tests] + [(c, 1.0) for c in code]
    chosen = _apply_prior(scored, plan_query("how are retries scheduled"), top_k=5)
    assert sum(c.category == "docs" for c in chosen) == 2
    assert sum(c.file_path.startswith("tests/") for c in chosen) == 2
    assert code[0] in chosen


def test_setup_questions_are_not_capped() -> None:
    docs = [_chunk(f"docs/install{i}.md", "markdown") for i in range(4)]
    scored = [(c, 5.0) for c in docs] + [(_chunk("src/cli.py"), 1.0)]
    chosen = _apply_prior(scored, plan_query("how do I install it"), top_k=4)
    assert all(c.category == "docs" for c in chosen)


def test_prior_reorders_close_scores() -> None:
    test_chunk, code_chunk = _chunk("tests/test_retry.py"), _chunk("src/retry.py")
    chosen = _apply_prior(
        [(test_chunk, 2.0), (code_chunk, 1.5)], plan_query("how are retries scheduled"), top_k=2
    )
    assert chosen == [code_chunk, test_chunk]


def test_starter_questions_skip_private_and_nested_helpers() -> None:
    from glowfin.api.code import suggestions_from_map
    from glowfin.retrieval.repomap import MapFile, MapSymbol, RepoMap

    repo_map = RepoMap(
        files=[
            MapFile(
                "src/app/tours.py",
                1.0,
                [
                    MapSymbol("_linked.replace", "function", 9, "def replace(m)", 51),
                    MapSymbol("useQuery.update", "function", 12, "const update", 20),
                    MapSymbol("Tour", "class", 20, "class Tour", 7),
                ],
            ),
            MapFile("src/app/cache.py", 0.5, [MapSymbol("_hidden", "function", 3, "", 9)]),
        ]
    )
    titles = [s["title"] for s in suggestions_from_map(repo_map)]
    assert titles == ["How does the `Tour` class work?"]


def test_starter_questions_prefer_the_projects_core_types_over_plumbing() -> None:
    from glowfin.api.code import suggestions_from_map
    from glowfin.retrieval.repomap import MapFile, MapSymbol, RepoMap

    repo_map = RepoMap(
        files=[
            # Everything logs and reads config: central, but not where to start.
            MapFile(
                "src/app/utils/logger.py", 3.0, [MapSymbol("get_logger", "function", 1, "", 90, 8)]
            ),
            MapFile(
                "src/app/internal/streams.py",
                2.0,
                [
                    MapSymbol("Streams.Writer.length", "method", 9, "", 78, 3),  # nested member
                    MapSymbol("Glob.as_ref", "method", 20, "", 60, 4),  # a standard trait
                ],
            ),
            MapFile("src/app/engine.py", 1.0, [MapSymbol("Engine", "class", 5, "", 40, 300)]),
            MapFile("src/app/routing.py", 0.9, [MapSymbol("Router", "class", 3, "", 25, 120)]),
            MapFile("src/app/alias.py", 0.8, [MapSymbol("SeriesRef", "type", 3, "", 200, 1)]),
            MapFile("examples/demo.py", 0.7, [MapSymbol("Demo", "class", 1, "", 50, 80)]),
        ]
    )
    titles = [s["title"] for s in suggestions_from_map(repo_map)]
    assert titles[:2] == ["How does the `Engine` class work?", "How does the `Router` class work?"]
    assert not any("length" in t or "as_ref" in t or "Demo" in t for t in titles)
