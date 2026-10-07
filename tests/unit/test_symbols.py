"""Unit tests for the symbol table: call resolution, neighbours, file graph and repo map."""

from __future__ import annotations

from pathlib import Path

from glowfin.ingestion.chunker import SemanticChunker
from glowfin.ingestion.parser import TreeSitterParser
from glowfin.retrieval.repomap import build_repo_map, pagerank
from glowfin.storage.pipeline import file_symbols
from glowfin.storage.symbols import SymbolStore, SymbolTable

FILES = {
    "pkg/store.py": (
        "class Store:\n"
        "    def get(self, key):\n"
        "        return self._read(key)\n"
        "\n"
        "    def _read(self, key):\n"
        "        return key\n"
    ),
    "pkg/service.py": (
        "from pkg.store import Store\n"
        "from .util import helper\n"
        "\n"
        "def serve(key):\n"
        "    store = Store()\n"
        "    helper(key)\n"
        "    return store.get(key)\n"
    ),
    "pkg/util.py": "def helper(x):\n    return x\n\ndef get(x):\n    return x\n",
    "web/api.ts": (
        "import { fetchJson } from './http.js';\nexport const load = () => fetchJson('/a');\n"
    ),
    "web/http.ts": "export function fetchJson(url: string) {\n  return fetch(url);\n}\n",
    # `serve` here is a method of some object, not the Python function of that name.
    "web/view.ts": "export const show = (app: any) => app.serve('/');\n",
}


def _table(tmp_path: Path) -> SymbolTable:
    parser, chunker = TreeSitterParser(), SemanticChunker(merge_tokens=0, min_tokens=1)
    store = SymbolStore("repo", tmp_path)
    facts = []
    for path, source in FILES.items():
        language = "typescript" if path.endswith(".ts") else "python"
        parsed = parser.parse_file(path, source, language)
        facts.append(file_symbols(parsed, chunker.chunk_file(parsed)))
    store.replace_files(facts)
    return store.load()


def _ref(table: SymbolTable, file: str, name: str) -> object:
    return next(r for r in table.refs if r.file == file and r.name == name)


def test_calls_resolve_through_imports_and_the_same_file(tmp_path: Path) -> None:
    table = _table(tmp_path)
    assert table.resolve(_ref(table, "pkg/service.py", "Store")).file == "pkg/store.py"  # type: ignore[arg-type,union-attr]
    assert table.resolve(_ref(table, "pkg/service.py", "helper")).file == "pkg/util.py"  # type: ignore[arg-type,union-attr]
    read = table.resolve(_ref(table, "pkg/store.py", "_read"))  # type: ignore[arg-type]
    assert read is not None and read.parent == "Store"
    # A relative TS import naming the compiled .js file resolves to the .ts source.
    assert table.resolve(_ref(table, "web/api.ts", "fetchJson")).file == "web/http.ts"  # type: ignore[arg-type,union-attr]


def test_ambiguous_method_names_stay_unresolved(tmp_path: Path) -> None:
    table = _table(tmp_path)
    # `get` is defined twice (Store.get and util.get); `store.get` can't be told apart by name.
    assert table.resolve(_ref(table, "pkg/service.py", "get")) is None  # type: ignore[arg-type]


def test_calls_never_resolve_into_another_language(tmp_path: Path) -> None:
    table = _table(tmp_path)
    assert table.resolve(_ref(table, "web/view.ts", "serve")) is None  # type: ignore[arg-type]
    assert ("web/view.ts", "pkg/service.py") not in table.file_edges()


def test_callers_and_callees(tmp_path: Path) -> None:
    table = _table(tmp_path)
    serve = next(d for d in table.defs if d.name == "serve")
    helper = next(d for d in table.defs if d.name == "helper")
    assert helper.chunk_id in table.callees(serve.chunk_id)  # type: ignore[arg-type]
    assert serve.chunk_id in table.callers(helper.chunk_id)  # type: ignore[arg-type]


def test_lookup_ignores_case_and_underscores(tmp_path: Path) -> None:
    table = _table(tmp_path)
    assert [d.file for d in table.lookup("fetch_json")] == ["web/http.ts"]
    assert [d.qualified_name for d in table.lookup("Store.get")] == ["Store.get"]


def test_store_replaces_and_deletes_per_file(tmp_path: Path) -> None:
    _table(tmp_path)
    store = SymbolStore("repo", tmp_path)
    store.delete_files(["pkg/util.py"])
    table = store.load()
    assert not table.lookup("helper")
    assert table.lookup("serve")


def test_repo_map_ranks_files_others_depend_on(tmp_path: Path) -> None:
    table = _table(tmp_path)
    repo_map = build_repo_map(table, sorted(FILES))
    ranked = [f.path for f in repo_map.files]
    assert ranked.index("pkg/store.py") < ranked.index("pkg/service.py")
    text = repo_map.render(max_tokens=200)
    assert "pkg/store.py" in text and "class Store" in text


def test_pagerank_sums_to_one_and_favours_the_target() -> None:
    from collections import Counter

    scores = pagerank(["a", "b", "c"], Counter({("a", "c"): 1, ("b", "c"): 1}))
    assert abs(scores.sum() - 1.0) < 1e-6
    assert scores[2] > scores[0]
