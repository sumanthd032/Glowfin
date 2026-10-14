"""The chunk store's exact-text search (real LanceDB, no models)."""

from __future__ import annotations

from pathlib import Path

from glowfin.ingestion.chunker import IndexChunk
from glowfin.storage.chunks import ChunkStore


def _chunk(path: str, body: str = "def f():\n    return 1\n") -> IndexChunk:
    return IndexChunk(
        file_path=path,
        symbol_name="f",
        symbol_type="function",
        signature="def f()",
        docstring="",
        body=body,
        start_line=1,
        end_line=2,
        language="python",
        token_count=8,
    )


def test_search_literals_finds_exact_text_only(tmp_path: Path) -> None:
    store = ChunkStore("repo", tmp_path)
    routes = _chunk("web.go", 'router.Get("/federate", h.federation)\nrouter.Get("/query", h.q)')
    longer = _chunk("api.go", 'router.Get("/federateX", nil)')
    message = _chunk("msg.py", 'raise TimeoutError("context deadline exceeded: it\'s late")\n# n%')
    store.add([routes, longer, message, _chunk("other.py")])

    def found(*literals: str) -> set[str]:
        return {c.file_path for c in store.search_literals(list(literals))}

    assert found("/federate") == {"web.go", "api.go"}
    assert found('"/federate"') == {"web.go"}
    assert found("deadline exceeded: it's") == {"msg.py"}  # a quote inside the text
    assert found("# n%") == {"msg.py"}  # LIKE's wildcards in the text are matched as text
    assert found("_n%") == set()
    assert found() == set() and ChunkStore("empty", tmp_path).search_literals(["/x"]) == []
