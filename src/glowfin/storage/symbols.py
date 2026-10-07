"""Symbol table: where things are defined, who calls what, which files depend on which.

:class:`SymbolStore` persists, per file, the definitions, call sites and imports the parser found
(SQLite, one database per repository, updated file by file on re-index). :class:`SymbolTable` is
its in-memory form, used to:

* find definitions by name (the exact-symbol retrieval channel);
* resolve a call site to the definition it calls: in the same file first, then through the
  file's imports (Python modules, relative JS/TS paths, Go packages, Java classes), then a name
  defined exactly once in the repository. Ambiguous names (``get``, ``run``, ``parse``) are left
  unresolved rather than linked to every function that happens to share the name;
* list a chunk's callees and callers (graph expansion at query time);
* build the file dependency graph that ranks files for the repo map.
"""

from __future__ import annotations

import posixpath
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from glowfin.storage.paths import symbols_db_path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS defs (
    file TEXT NOT NULL, name TEXT NOT NULL, parent TEXT NOT NULL, kind TEXT NOT NULL,
    start INTEGER NOT NULL, end_line INTEGER NOT NULL, chunk_id TEXT, signature TEXT
);
CREATE INDEX IF NOT EXISTS idx_defs_file ON defs(file);
CREATE TABLE IF NOT EXISTS refs (
    file TEXT NOT NULL, chunk_id TEXT, name TEXT NOT NULL, qualifier TEXT NOT NULL,
    line INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_refs_file ON refs(file);
CREATE TABLE IF NOT EXISTS imports (
    file TEXT NOT NULL, name TEXT NOT NULL, module TEXT NOT NULL, original TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_imports_file ON imports(file);
"""

_SELF_NAMES = frozenset({"self", "this", "cls", "super", "static", "Self"})
_JS_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".mts", ".cjs", ".cts")
# Callers scanned per name; a name referenced more often than this is too generic to follow.
_MAX_CALLER_REFS = 300


@dataclass(frozen=True)
class DefRow:
    file: str
    name: str
    parent: str
    kind: str
    start: int
    end: int
    chunk_id: str | None
    signature: str = ""

    @property
    def qualified_name(self) -> str:
        return f"{self.parent}.{self.name}" if self.parent else self.name


@dataclass(frozen=True)
class RefRow:
    file: str
    chunk_id: str | None
    name: str
    qualifier: str
    line: int


@dataclass
class FileSymbols:
    """One file's facts, ready to store."""

    path: str
    language: str
    defs: list[DefRow] = field(default_factory=list)
    refs: list[RefRow] = field(default_factory=list)
    imports: list[tuple[str, str, str]] = field(default_factory=list)  # (name, module, original)


def normalise(name: str) -> str:
    """Case- and underscore-insensitive form: ``select_context`` == ``selectContext``."""
    return name.replace("_", "").replace("-", "").lower()


class SymbolStore:
    """SQLite persistence of one repository's symbol facts."""

    def __init__(self, repo_id: str, data_dir: str | Path) -> None:
        self.db_path = symbols_db_path(data_dir, repo_id)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def reset(self) -> None:
        with self._connect() as conn:
            conn.executescript("DELETE FROM defs; DELETE FROM refs; DELETE FROM imports;")

    def delete_files(self, paths: Iterable[str]) -> None:
        rows = [(p,) for p in paths]
        with self._connect() as conn:
            for table in ("defs", "refs", "imports"):
                conn.executemany(f"DELETE FROM {table} WHERE file = ?", rows)  # noqa: S608

    def replace_files(self, files: list[FileSymbols]) -> None:
        """Store ``files``' facts, replacing whatever was stored for them before."""
        self.delete_files(f.path for f in files)
        with self._connect() as conn:
            conn.executemany(
                "INSERT INTO defs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (d.file, d.name, d.parent, d.kind, d.start, d.end, d.chunk_id, d.signature)
                    for f in files
                    for d in f.defs
                ],
            )
            conn.executemany(
                "INSERT INTO refs VALUES (?, ?, ?, ?, ?)",
                [(r.file, r.chunk_id, r.name, r.qualifier, r.line) for f in files for r in f.refs],
            )
            conn.executemany(
                "INSERT INTO imports VALUES (?, ?, ?, ?)",
                [(f.path, *imp) for f in files for imp in f.imports],
            )

    def load(self) -> SymbolTable:
        with self._connect() as conn:
            defs = [DefRow(*row) for row in conn.execute("SELECT * FROM defs")]
            refs = [RefRow(*row) for row in conn.execute("SELECT * FROM refs")]
            imports = list(conn.execute("SELECT file, name, module, original FROM imports"))
        return SymbolTable(defs, refs, imports)


class SymbolTable:
    """In-memory symbol facts with call resolution."""

    def __init__(
        self,
        defs: list[DefRow],
        refs: list[RefRow],
        imports: Iterable[tuple[str, str, str, str]],
    ) -> None:
        self.defs = defs
        self.refs = refs
        self.by_name: dict[str, list[DefRow]] = defaultdict(list)
        self.by_norm: dict[str, list[DefRow]] = defaultdict(list)
        self.by_chunk: dict[str, list[DefRow]] = defaultdict(list)
        self.by_file: dict[str, list[DefRow]] = defaultdict(list)
        for d in defs:
            self.by_file[d.file].append(d)
            self.by_name[d.name].append(d)
            self.by_norm[normalise(d.name)].append(d)
            if d.chunk_id:
                self.by_chunk[d.chunk_id].append(d)
        self.refs_by_chunk: dict[str, list[RefRow]] = defaultdict(list)
        self.refs_by_name: dict[str, list[RefRow]] = defaultdict(list)
        for r in refs:
            if r.chunk_id:
                self.refs_by_chunk[r.chunk_id].append(r)
            self.refs_by_name[r.name].append(r)
        self.imports: dict[str, dict[str, tuple[str, str]]] = defaultdict(dict)
        for file, name, module, original in imports:
            self.imports[file][name] = (module, original)
        self.files = {d.file for d in defs} | {r.file for r in refs} | set(self.imports)
        self._dirs: dict[str, list[str]] = defaultdict(list)
        for f in self.files:
            self._dirs[posixpath.dirname(f)].append(f)
        self._module_cache: dict[tuple[str, str], list[str]] = {}
        self._file_edges: Counter[tuple[str, str]] | None = None

    # --- lookups --------------------------------------------------------------------------------

    def lookup(self, identifier: str) -> list[DefRow]:
        """Definitions named ``identifier`` (or ``Container.name``), case/underscore-insensitive."""
        container, _, name = identifier.rpartition(".")
        found = self.by_norm.get(normalise(name), [])
        if container:
            wanted = normalise(container.rsplit(".", 1)[-1])
            scoped = [d for d in found if normalise(d.parent.rsplit(".", 1)[-1]) == wanted]
            return scoped or found
        return found

    def defs_in(self, file: str) -> list[DefRow]:
        """Every definition in ``file``, in source order."""
        return self.by_file.get(file, [])

    def callees(self, chunk_id: str, limit: int = 6) -> list[str]:
        """Chunks defining what ``chunk_id`` calls, most-called first."""
        own = set(self._chunk_defs(chunk_id))
        counts: Counter[str] = Counter()
        for ref in self.refs_by_chunk.get(chunk_id, ()):
            target = self.resolve(ref)
            if target is not None and target.chunk_id and target.chunk_id != chunk_id:
                if (target.file, target.start) not in own:
                    counts[target.chunk_id] += 1
        return [cid for cid, _ in counts.most_common(limit)]

    def callers(self, chunk_id: str, limit: int = 6) -> list[str]:
        """Chunks that call something defined in ``chunk_id``."""
        own = self.by_chunk.get(chunk_id, [])
        own_keys = {(d.file, d.start) for d in own}
        counts: Counter[str] = Counter()
        for name in {d.name for d in own}:
            refs = self.refs_by_name.get(name, [])
            if len(refs) > _MAX_CALLER_REFS:
                continue
            for ref in refs:
                if not ref.chunk_id or ref.chunk_id == chunk_id:
                    continue
                target = self.resolve(ref)
                if target is not None and (target.file, target.start) in own_keys:
                    counts[ref.chunk_id] += 1
        return [cid for cid, _ in counts.most_common(limit)]

    def _chunk_defs(self, chunk_id: str) -> list[tuple[str, int]]:
        return [(d.file, d.start) for d in self.by_chunk.get(chunk_id, ())]

    # --- resolution -----------------------------------------------------------------------------

    def resolve(self, ref: RefRow) -> DefRow | None:
        """The definition a call site refers to, or ``None`` when it can't be told apart."""
        candidates = _same_language(self.by_name.get(ref.name, []), ref.file)
        if not candidates:
            return None
        root = ref.qualifier.split(".", 1)[0].split("(", 1)[0] if ref.qualifier else ""
        if root in _SELF_NAMES:
            same = [d for d in candidates if d.file == ref.file]
            return same[0] if len(same) == 1 else None
        imported = self.imports.get(ref.file, {})
        if ref.qualifier:
            if root in imported:
                module, _ = imported[root]
                files = set(self.module_files(module, ref.file))
                found = [d for d in candidates if d.file in files]
                if len(found) == 1:
                    return found[0]
            # A method called on some object: only follow a name defined exactly once.
            return candidates[0] if len(candidates) == 1 and len(ref.name) >= 4 else None
        same_file = [d for d in candidates if d.file == ref.file]
        if len(same_file) == 1:
            return same_file[0]
        if len(same_file) > 1:
            top = [d for d in same_file if not d.parent]
            return top[0] if len(top) == 1 else None
        if ref.name in imported:
            module, original = imported[ref.name]
            files = set(self.module_files(module, ref.file))
            wanted = original if original and original != "default" else ref.name
            found = [
                d
                for d in _same_language(self.by_name.get(wanted, candidates), ref.file)
                if d.file in files
            ]
            if found:
                return found[0]
        same_dir = [
            d for d in candidates if posixpath.dirname(d.file) == posixpath.dirname(ref.file)
        ]
        if len(same_dir) == 1:
            return same_dir[0]  # Go and C: same package / same directory
        return candidates[0] if len(candidates) == 1 else None

    def module_files(self, module: str, from_file: str) -> list[str]:
        """Files in this repository that an import of ``module`` from ``from_file`` refers to."""
        key = (module, from_file if module.startswith(".") else "")
        if key in self._module_cache:
            return self._module_cache[key]
        files = self._module_files(module, from_file)
        self._module_cache[key] = files
        return files

    def _module_files(self, module: str, from_file: str) -> list[str]:
        if not module:
            return []
        base_dir = posixpath.dirname(from_file)
        if module.startswith(("./", "../")):  # JS/TS relative import
            target = posixpath.normpath(posixpath.join(base_dir, module))
            stem = target
            for ext in (".js", ".jsx", ".mjs", ".cjs"):
                if stem.endswith(ext):
                    stem = stem[: -len(ext)]  # TS imports name the compiled .js file
            candidates = [target] + [stem + e for e in _JS_EXTENSIONS]
            candidates += [f"{stem}/index{e}" for e in _JS_EXTENSIONS]
            return [c for c in candidates if c in self.files][:1]
        if module.startswith("."):  # Python relative import
            level = len(module) - len(module.lstrip("."))
            parts = module.lstrip(".").split(".") if module.lstrip(".") else []
            anchor = base_dir
            for _ in range(level - 1):
                anchor = posixpath.dirname(anchor)
            path = posixpath.join(anchor, *parts) if parts else anchor
            return [c for c in (f"{path}.py", f"{path}/__init__.py") if c in self.files]
        if "/" in module:  # Go package path: files in the directory with the longest suffix match
            segments = module.split("/")
            for size in range(len(segments), 0, -1):
                suffix = "/".join(segments[-size:])
                dirs = [d for d in self._dirs if d == suffix or d.endswith("/" + suffix)]
                if len(dirs) == 1:
                    return list(self._dirs[dirs[0]])
            return []
        dotted = module.replace(".", "/")
        endings = (f"{dotted}.py", f"{dotted}/__init__.py", f"{dotted}.java", f"{dotted}.kt")
        return [f for f in self.files if f.endswith(endings) and _segment_match(f, dotted)]

    # --- file graph -----------------------------------------------------------------------------

    def file_edges(self) -> Counter[tuple[str, str]]:
        """How often each file uses another: resolved calls plus resolved imports."""
        if self._file_edges is None:
            self._file_edges = self._count_file_edges()
        return Counter(self._file_edges)

    def _count_file_edges(self) -> Counter[tuple[str, str]]:
        edges: Counter[tuple[str, str]] = Counter()
        for ref in self.refs:
            target = self.resolve(ref)
            if target is not None and target.file != ref.file:
                edges[(ref.file, target.file)] += 1
        for file, bound in self.imports.items():
            for module, _ in bound.values():
                for target_file in self.module_files(module, file):
                    if target_file != file:
                        edges[(file, target_file)] += 1
        return edges

    def incoming(self) -> Counter[tuple[str, int]]:
        """How many resolved call sites in other files point at each definition."""
        counts: Counter[tuple[str, int]] = Counter()
        for ref in self.refs:
            target = self.resolve(ref)
            if target is not None and target.file != ref.file:
                counts[(target.file, target.start)] += 1
        return counts


def _segment_match(path: str, dotted: str) -> bool:
    """``dotted`` must match whole path segments (``a/b`` matches ``src/a/b.py``, not ``xa/b.py``)."""
    index = path.rfind(dotted)
    return index == 0 or path[index - 1] == "/"


# Source files whose code can call each other's definitions, by extension. A call in one family
# never resolves to a definition in another (`text.replace(...)` in TypeScript is not a Python
# function that happens to be called `replace`).
_LANGUAGE_FAMILIES = {
    **dict.fromkeys((".py", ".pyi", ".pyx", ".ipynb"), "python"),
    **dict.fromkeys((".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"), "js"),
    **dict.fromkeys((".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".hxx", ".m"), "c"),
    **dict.fromkeys((".java", ".kt", ".kts", ".scala"), "jvm"),
    **dict.fromkeys((".sh", ".bash", ".zsh"), "shell"),
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".swift": "swift",
    ".sql": "sql",
}


def _language_family(path: str) -> str | None:
    return _LANGUAGE_FAMILIES.get(posixpath.splitext(path)[1].lower())


def _same_language(candidates: list[DefRow], from_file: str) -> list[DefRow]:
    """The candidates a call in ``from_file`` can reach: same language family (or not code)."""
    family = _language_family(from_file)
    if family is None:
        return candidates
    return [d for d in candidates if _language_family(d.file) in (family, None)]
