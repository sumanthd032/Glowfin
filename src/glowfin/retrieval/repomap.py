"""Repo map: the repository's most important files and definitions in about a thousand tokens.

Broad questions ("how is this project structured?", "where do I start?") have no single chunk that
answers them. The repo map gives them a starting point without any LLM call: files are ranked with
PageRank over the dependency graph from the symbol table (a file many others call into ranks
high), and each file lists its most-referenced definitions with their signatures and lines.

The map is built after every (re-)index and stored next to the index. Retrieval uses it to pull
the opening chunks of the most central files into the candidates for overview questions.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from glowfin.retrieval.router import is_test_path

if TYPE_CHECKING:
    from pathlib import Path

    from glowfin.storage.symbols import SymbolTable

DEFAULT_MAP_TOKENS = 1000
_SYMBOLS_PER_FILE = 8
_TEST_WEIGHT = 0.3  # tests and examples call everything; they shouldn't top the map


@dataclass
class MapSymbol:
    name: str
    kind: str
    line: int
    signature: str
    references: int
    lines: int = 0  # 0 in maps built before it was recorded


@dataclass
class MapFile:
    path: str
    score: float
    symbols: list[MapSymbol] = field(default_factory=list)


@dataclass
class RepoMap:
    files: list[MapFile]

    def top_files(self, n: int, *, include_tests: bool = False) -> list[str]:
        files = [f.path for f in self.files if include_tests or not is_test_path(f.path)]
        return files[:n]

    def render(self, max_tokens: int = DEFAULT_MAP_TOKENS) -> str:
        """The map as indented text, most important files first, within ``max_tokens``."""
        budget = max_tokens * 4  # characters
        out: list[str] = []
        used = 0
        for entry in self.files:
            block = [entry.path]
            block += [f"  {_describe(s)}  [L{s.line}]" for s in entry.symbols]
            text = "\n".join(block)
            if used + len(text) > budget:
                if used + len(entry.path) <= budget:
                    out.append(entry.path)
                    used += len(entry.path) + 1
                continue
            out.append(text)
            used += len(text) + 1
        return "\n".join(out)

    def save(self, path: Path) -> None:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps([asdict(f) for f in self.files]), encoding="utf-8")
        tmp.replace(path)

    @classmethod
    def load(cls, path: Path) -> RepoMap | None:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        files = [
            MapFile(f["path"], f["score"], [MapSymbol(**s) for s in f["symbols"]]) for f in raw
        ]
        return cls(files)


def _describe(symbol: MapSymbol) -> str:
    signature = symbol.signature or f"{symbol.kind} {symbol.name}"
    return signature if len(signature) <= 110 else signature[:107] + "..."


def build_repo_map(table: SymbolTable, files: list[str]) -> RepoMap:
    """Rank ``files`` (every indexed file) and pick each one's most-used definitions."""
    edges = table.file_edges()
    scores = pagerank(files, edges)
    for i, path in enumerate(files):
        if is_test_path(path):
            scores[i] *= _TEST_WEIGHT
    incoming = table.incoming()
    # A Rust type's methods are in `impl` blocks of its own: they count toward its size.
    impl_lines: Counter[tuple[str, str]] = Counter()
    for d in table.defs:
        if d.kind == "impl":
            impl_lines[(d.file, d.name)] += d.end - d.start + 1
    defs_by_file: dict[str, list[MapSymbol]] = {}
    for d in table.defs:
        if d.kind in {"section", "config", "target", "stage", "cell", "markdown cell"}:
            continue
        defs_by_file.setdefault(d.file, []).append(
            MapSymbol(
                d.qualified_name,
                d.kind,
                d.start,
                d.signature,
                incoming[(d.file, d.start)],
                d.end - d.start + 1 + (impl_lines[(d.file, d.name)] if d.kind != "impl" else 0),
            )
        )
    entries = []
    for i in np.argsort(-scores, kind="stable"):
        path = files[i]
        symbols = sorted(
            defs_by_file.get(path, []), key=lambda s: (-s.references, "." in s.name, s.line)
        )[:_SYMBOLS_PER_FILE]
        symbols.sort(key=lambda s: s.line)
        entries.append(MapFile(path, round(float(scores[i]), 6), symbols))
    return RepoMap(entries)


def pagerank(
    nodes: list[str],
    edges: Counter[tuple[str, str]],
    damping: float = 0.85,
    iterations: int = 60,
) -> np.ndarray:
    """Weighted PageRank by power iteration (no SciPy needed)."""
    n = len(nodes)
    if n == 0:
        return np.zeros(0)
    index = {node: i for i, node in enumerate(nodes)}
    pairs = [(index[a], index[b], w) for (a, b), w in edges.items() if a in index and b in index]
    rank = np.full(n, 1.0 / n)
    if not pairs:
        return rank
    src = np.array([p[0] for p in pairs])
    dst = np.array([p[1] for p in pairs])
    weight = np.array([p[2] for p in pairs], dtype=np.float64)
    out_weight = np.zeros(n)
    np.add.at(out_weight, src, weight)
    dangling = out_weight == 0
    share = weight / out_weight[src]
    for _ in range(iterations):
        flow = np.zeros(n)
        np.add.at(flow, dst, rank[src] * share)
        new = (1 - damping) / n + damping * (flow + rank[dangling].sum() / n)
        converged = float(np.abs(new - rank).sum()) < 1e-10
        rank = new
        if converged:
            break
    return np.asarray(rank, dtype=np.float64)
