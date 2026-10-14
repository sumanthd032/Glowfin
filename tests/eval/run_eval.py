"""Retrieval benchmark: index pinned repositories, ask the suite questions, score what is found.

Each suite in ``tests/eval/cases/*.json`` names a repository at a fixed commit and a list of
questions, each with the code locations that answer it. A question is scored on the same
retrieval path ``glowfin ask`` uses (:func:`glowfin.api.engine.retrieve_context`), without the
optional LLM query expansion, so a full run spends no LLM tokens:

* ``found@20``: an answer location is among the first-stage hybrid candidates.
* ``hit@1`` / ``hit@3`` / ``MRR``: rank of the first answer location after reranking.
* ``in context``: an answer location is in the excerpts the LLM would be shown.
* ``ctx tokens``: size of those excerpts (an estimate, 4 characters per token).

Usage::

    python -m tests.eval.run_eval                       # every suite
    python -m tests.eval.run_eval --suite glowfin --out before.json
    python -m tests.eval.run_eval --compare before.json after.json

Repositories are cloned (or, for Glowfin itself, exported from this checkout's history) into
``--work-dir`` (default ``~/.cache/glowfin-eval``) and indexed there; the embedding cache is
shared between runs, so only the first run of a given model embeds everything.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

CASES_DIR = Path(__file__).resolve().parent / "cases"
REPO_ROOT = Path(__file__).resolve().parents[2]
CHARS_PER_TOKEN = 4


@dataclass(frozen=True)
class Target:
    file: str
    start: int
    end: int
    label: str


@dataclass
class Case:
    query: str
    type: str
    targets: list[Target]


@dataclass
class CaseResult:
    query: str
    type: str
    found_rank: int | None  # 1-based rank among first-stage candidates
    rank: int | None  # 1-based rank after reranking
    in_context: bool
    context_tokens: int
    seconds: float
    top: list[str] = field(default_factory=list)


# --- corpus preparation -------------------------------------------------------------------


def _git(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def prepare_corpus(name: str, source: dict[str, Any], work_dir: Path) -> Path:
    """Materialise the suite's repository at its pinned commit and return its path."""
    target = work_dir / "corpora" / name
    if "self" in source:
        commit = source["self"]
        stamp = target.parent / f".{name}.commit"  # outside the corpus, so it isn't indexed
        if stamp.is_file() and stamp.read_text().strip() == commit:
            return target
        subprocess.run(["rm", "-rf", str(target)], check=True)
        target.mkdir(parents=True)
        archive = subprocess.run(
            ["git", "archive", commit], cwd=REPO_ROOT, check=True, capture_output=True
        ).stdout
        subprocess.run(["tar", "-x", "-C", str(target)], input=archive, check=True)
        for excluded in source.get("exclude", []):
            subprocess.run(["rm", "-rf", str(target / excluded)], check=True)
        _git("init", "-q", cwd=target)
        _git("add", "-A", cwd=target)
        _git(
            "-c",
            "user.name=eval",
            "-c",
            "user.email=eval@localhost",
            "commit",
            "-qm",
            commit,
            cwd=target,
        )
        stamp.write_text(commit)
        return target

    url, commit = source["git"], source["commit"]
    if not (target / ".git").exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        _git("clone", "-q", url, str(target))
    if _git("rev-parse", "HEAD", cwd=target) != commit:
        _git("fetch", "-q", "origin", commit, cwd=target)
        _git("checkout", "-q", "--detach", commit, cwd=target)
    return target


def _code_version() -> str:
    try:
        return _git("describe", "--always", "--dirty", cwd=REPO_ROOT)
    except (subprocess.CalledProcessError, OSError):
        return "unknown"


# --- target resolution ----------------------------------------------------------------------


def _resolve_symbol(root: Path, file: str, symbol: str) -> tuple[int, int]:
    from glowfin.ingestion.parser import TreeSitterParser
    from glowfin.ingestion.walker import CODE_LANGUAGES, detect_language

    language = detect_language(file)
    if language not in CODE_LANGUAGES:
        raise ValueError(f"{file}: not a parsed language, use a line range")
    content = (root / file).read_text(encoding="utf-8", errors="replace")
    definitions = list(TreeSitterParser().parse_file(file, content, language).walk())
    container, _, name = symbol.rpartition(".")
    named = [d for d in definitions if d.name == name]
    if container:

        def belongs(d: Any) -> bool:
            receiver = d.signature.split(")", 1)[0] if d.signature.startswith("func (") else ""
            return d.parent.rsplit(".", 1)[-1] == container or container in receiver

        named = [d for d in named if belongs(d)]
    if not named:
        raise ValueError(f"{file}: no definition of {symbol}")
    return named[0].start_line, named[0].end_line


def load_suite(path: Path, work_dir: Path) -> tuple[str, Path, list[Case]]:
    spec = json.loads(path.read_text(encoding="utf-8"))
    root = prepare_corpus(spec["name"], spec["source"], work_dir)
    cases: list[Case] = []
    for raw in spec["cases"]:
        targets: list[Target] = []
        for t in raw["targets"]:
            if "lines" in t:
                start, end = t["lines"]
                n_lines = len((root / t["file"]).read_text(errors="replace").splitlines())
                if end > n_lines:
                    raise ValueError(f"{t['file']} has {n_lines} lines, target ends at {end}")
                label = f"{t['file']}:{start}-{end}"
            else:
                start, end = _resolve_symbol(root, t["file"], t["symbol"])
                label = f"{t['file']}:{t['symbol']}"
            targets.append(Target(t["file"], start, end, label))
        cases.append(Case(raw["query"], raw.get("type", "how"), targets))
    return spec["name"], root, cases


def _hits(file: str, start: int, end: int, targets: list[Target]) -> bool:
    return any(t.file == file and start <= t.end and t.start <= end for t in targets)


# --- running ----------------------------------------------------------------------------------


def build_eval_state(work_dir: Path, args: argparse.Namespace) -> Any:
    from glowfin.api.engine import build_state
    from glowfin.config import Config
    from glowfin.generation.scorer import GroundingScorer

    class _NoNLI:  # the benchmark never scores answers
        def predict(self, *_a: Any, **_k: Any) -> Any:
            raise RuntimeError("not used")

    def _no_llm() -> Any:
        raise RuntimeError("the retrieval benchmark spends no LLM tokens")

    config = Config(data_dir=work_dir / "data")  # type: ignore[call-arg]
    if args.embedding_model:
        config.index.embedding_model = args.embedding_model
    if args.reranker:
        config.retrieval.reranker = args.reranker
    if args.precise_reranker is not None:
        config.retrieval.precise_reranker = args.precise_reranker
    if args.precise_top:
        config.retrieval.precise_rerank_top = args.precise_top
    if args.graph_hops is not None:
        config.retrieval.graph_expansion_hops = args.graph_hops
    if args.embed_tests:
        config.index.embed_tests = True
    if args.context_tokens:
        config.retrieval.max_context_tokens = args.context_tokens
    return build_state(config, scorer=GroundingScorer(model=_NoNLI()), llm_factory=_no_llm)


async def run_suite(state: Any, name: str, root: Path, cases: list[Case]) -> dict[str, Any]:
    from glowfin.api.engine import retrieve_context

    cache = state.pipeline.embedder.cache
    hits_before = cache.hits if cache else 0
    misses_before = cache.misses if cache else 0
    started = time.perf_counter()
    indexed = state.pipeline.index(root, name=name, full=True)
    index_seconds = time.perf_counter() - started
    embedded = (cache.misses - misses_before) if cache else indexed.num_chunks
    print(
        f"\n{name}: {indexed.num_files} files, {indexed.num_chunks} chunks indexed in "
        f"{index_seconds:.1f}s ({embedded} embedded, "
        f"{(cache.hits - hits_before) if cache else 0} from cache)"
    )

    # Load the models before timing the questions.
    await retrieve_context(state, indexed.repo_id, "warm up")
    results: list[CaseResult] = []
    for case in cases:
        t0 = time.perf_counter()
        context = await retrieve_context(state, indexed.repo_id, case.query)
        seconds = time.perf_counter() - t0
        found = next(
            (
                i
                for i, c in enumerate(context.candidates, 1)
                if _hits(c.file_path, c.start_line, c.end_line, case.targets)
            ),
            None,
        )
        reranked = context.chunks[: state.config.retrieval.top_k_rerank]
        rank = next(
            (
                i
                for i, c in enumerate(reranked, 1)
                if _hits(c.file_path, c.start_line, c.end_line, case.targets)
            ),
            None,
        )
        in_context = any(
            _hits(e.file_path, e.start_line, e.end_line, case.targets) for e in context.excerpts
        )
        tokens = sum(len(line) + 1 for e in context.excerpts for line in e.lines) // CHARS_PER_TOKEN
        top = [f"{c.file_path}:{c.start_line}-{c.end_line}" for c in reranked[:3]]
        results.append(
            CaseResult(case.query, case.type, found, rank, in_context, tokens, seconds, top)
        )
        mark = f"#{rank}" if rank else ("ctx" if in_context else "miss")
        print(f"  [{mark:>4}] {case.query[:70]}")
    return {
        "files": indexed.num_files,
        "chunks": indexed.num_chunks,
        "index_seconds": round(index_seconds, 2),
        "embedded": embedded,
        "summary": summarise(results),
        "by_type": {
            t: summarise([r for r in results if r.type == t])
            for t in sorted({r.type for r in results})
        },
        "cases": [asdict(r) for r in results],
    }


def summarise(results: list[CaseResult]) -> dict[str, float]:
    n = len(results)
    if n == 0:
        return {}
    return {
        "n": n,
        "found@20": round(sum(r.found_rank is not None for r in results) / n, 3),
        "hit@1": round(sum(r.rank == 1 for r in results) / n, 3),
        "hit@3": round(sum(r.rank is not None and r.rank <= 3 for r in results) / n, 3),
        "mrr": round(sum(1 / r.rank for r in results if r.rank) / n, 3),
        "in_context": round(sum(r.in_context for r in results) / n, 3),
        "ctx_tokens": round(statistics.mean(r.context_tokens for r in results)),
        "seconds": round(statistics.median(r.seconds for r in results), 3),
    }


_COLUMNS = ["n", "found@20", "hit@1", "hit@3", "mrr", "in_context", "ctx_tokens", "seconds"]


def print_table(rows: dict[str, dict[str, float]]) -> None:
    print(f"\n{'suite':<16}" + "".join(f"{c:>11}" for c in _COLUMNS))
    for name, summary in rows.items():
        print(f"{name:<16}" + "".join(f"{summary.get(c, ''):>11}" for c in _COLUMNS))


def compare(before_path: Path, after_path: Path) -> None:
    before = json.loads(before_path.read_text())
    after = json.loads(after_path.read_text())
    print(f"{before.get('label')} -> {after.get('label')}")
    print(f"\n{'suite':<16}" + "".join(f"{c:>17}" for c in _COLUMNS[1:]))
    names = [*after["suites"], "overall"]
    for name in names:
        b = (
            before["overall"]
            if name == "overall"
            else before["suites"].get(name, {}).get("summary")
        )
        a = after["overall"] if name == "overall" else after["suites"][name]["summary"]
        if not b:
            continue
        cells = "".join(f"{f'{b[c]} -> {a[c]}':>17}" for c in _COLUMNS[1:])
        print(f"{name:<16}{cells}")


def apply_patch(spec: str) -> None:
    import importlib

    target, _, raw = spec.partition("=")
    module_name, _, attr = target.partition(":")
    module = importlib.import_module(module_name)
    value = json.loads(raw)
    name, _, key = attr.partition(".")
    if key:
        getattr(module, name)[key] = value
    else:
        setattr(module, name, value)
    print(f"patched {module_name}:{attr} = {value!r}")


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--suite", action="append", help="suite name (default: all)")
    parser.add_argument("--work-dir", type=Path, default=Path("~/.cache/glowfin-eval"))
    parser.add_argument("--out", type=Path, help="write results as JSON")
    parser.add_argument("--label", default="", help="name for this run in the JSON")
    parser.add_argument("--embedding-model", help="override [index] embedding_model")
    parser.add_argument("--reranker", help="override [retrieval] reranker")
    parser.add_argument("--precise-reranker", help="override [retrieval] precise_reranker")
    parser.add_argument("--precise-top", type=int, help="override precise_rerank_top")
    parser.add_argument("--context-tokens", type=int, help="override max_context_tokens")
    parser.add_argument("--graph-hops", type=int, help="override graph_expansion_hops")
    parser.add_argument("--embed-tests", action="store_true", help="also embed test files")
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("BEFORE", "AFTER"))
    parser.add_argument(
        "--patch",
        action="append",
        default=[],
        metavar="MODULE:ATTR=JSON",
        help="override a module-level setting for an experiment, e.g. "
        "glowfin.retrieval.hybrid:SYMBOL_WEIGHT=1.5 (dict keys: ATTR.key=JSON)",
    )
    args = parser.parse_args(argv)
    for spec in args.patch:
        apply_patch(spec)

    if args.compare:
        compare(*args.compare)
        return 0

    work_dir = args.work_dir.expanduser()
    paths = sorted(CASES_DIR.glob("*.json"))
    if args.suite:
        paths = [p for p in paths if p.stem in args.suite]
    suites = [load_suite(p, work_dir) for p in paths]

    state = build_eval_state(work_dir, args)
    report: dict[str, Any] = {
        "label": args.label,
        "glowfin_commit": _code_version(),
        "embedding_model": state.config.index.embedding_model,
        "reranker": state.reranker.model_name,
        "precise_reranker": state.config.retrieval.precise_reranker,
        "precise_top": state.config.retrieval.precise_rerank_top,
        "patches": args.patch,
        "suites": {},
    }
    all_results: list[CaseResult] = []
    for name, root, cases in suites:
        suite = await run_suite(state, name, root, cases)
        report["suites"][name] = suite
        all_results += [CaseResult(**c) for c in suite["cases"]]
    report["overall"] = summarise(all_results)
    report["by_type"] = {
        t: summarise([r for r in all_results if r.type == t])
        for t in sorted({r.type for r in all_results})
    }

    print_table(
        {**{n: s["summary"] for n, s in report["suites"].items()}, "overall": report["overall"]}
    )
    print_table(report["by_type"])
    if args.out:
        args.out.write_text(json.dumps(report, indent=1))
        print(f"\nWrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
