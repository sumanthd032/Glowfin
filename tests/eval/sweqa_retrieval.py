"""SWE-QA retrieval: does the code a reference answer relies on reach the excerpts the model sees?

No LLM tokens. SWE-QA's reference answers (see :mod:`tests.eval.sweqa_eval`) name the files and
the functions, classes and methods they were written from. For every question this takes those
that exist at the pinned commit as the gold evidence, runs Glowfin's search exactly as ``ask``
does (:func:`glowfin.api.engine.retrieve_context`) and reports, over the questions with gold:

* ``file``: a gold file is among the excerpts shown to the model;
* ``main``: the file the reference leans on most is among them;
* ``defs``: the share of the gold definitions whose lines the excerpts show (mean);
* ``ranked``/``found``: the main file is among the reranked chunks / among the search
  candidates at all, which tells a budget cut from a search miss.

Gold names are code-shaped (backticked, or with an underscore or an inner capital). Their
definitions count when they are functions, classes or methods (a config section or a docs
heading of the same name doesn't) and the name is defined in at most three places, or when they
are in a file the answer names, so that common names don't count. The project's own name is
never gold. Search results are saved, so a change to the gold rules is re-scored without
searching again (``--rescore``)::

    python -m tests.eval.sweqa_retrieval --datasets DIR --repos DIR --out sweqa-retrieval.json
    python -m tests.eval.sweqa_retrieval --datasets DIR --repos DIR --rescore sweqa-retrieval.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import time
from collections import Counter
from pathlib import Path
from typing import Any

from tests.eval.sweqa_eval import PINS, snapshot

_PATH_RE = re.compile(
    r"(?<![\w/.-])\.?/?((?:[\w.-]+/)*[\w.-]+\.(?:py|pyi|pyx|rst|md|txt|cfg|toml|ini))\b"
)
_TICKED_RE = re.compile(r"`([^`\n]{2,80})`")
_NAME_RE = re.compile(r"[A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*)*")
_CODE_SHAPED = re.compile(r"_|[a-z0-9][A-Z]")
_PLAIN_NAME_RE = re.compile(
    r"(?<![\w.`/])([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+|[A-Za-z]*_\w+|[a-z]+[A-Z]\w*|"
    r"[A-Z][a-z0-9]+[A-Z]\w*)(?![\w`/])"
)
_CODE_KINDS = frozenset({"class", "function", "method"})
_MAX_PLACES = 3


def gold_files(answer: str, root: Path) -> Counter[str]:
    """Files the answer names that exist in the checkout, with how often it names them."""
    found: Counter[str] = Counter()
    for match in _PATH_RE.finditer(answer):
        path = match.group(1).removeprefix("./")
        if (root / path).is_file():
            found[path] += 1
    return found


def gold_names(answer: str, project: str) -> list[str]:
    """Code-shaped names the answer mentions: backticked ones and identifier-shaped words."""
    names: list[str] = []
    for ticked in _TICKED_RE.findall(answer):
        for name in _NAME_RE.findall(ticked.replace("()", "")):
            if not name[0].isdigit():
                names.append(name)
    names += [
        m.group(1) for m in _PLAIN_NAME_RE.finditer(answer) if _CODE_SHAPED.search(m.group(1))
    ]
    seen: dict[str, None] = {}
    for name in names:
        if "/" in name or name.endswith((".py", ".rst", ".md")) or name.lower() == project:
            continue
        seen.setdefault(name, None)
    return list(seen)


def gold_defs(names: list[str], files: Counter[str], symbols: Any) -> list[Any]:
    """Definitions of ``names``: code definitions in at most three places, or any in a named
    file."""
    chosen: dict[tuple[str, int], Any] = {}
    for name in names:
        defs = symbols.lookup(name) if symbols is not None else []
        named = [d for d in defs if d.file in files]
        code = [d for d in defs if d.kind in _CODE_KINDS]
        for d in named or (code if len(code) <= _MAX_PLACES else []):
            chosen[(d.file, d.start)] = d
    return list(chosen.values())


async def search(state: Any, repo_id: str, question: str) -> dict[str, Any]:
    """What Glowfin's search does for ``question``: the excerpts shown, then the files ranked
    and found."""
    from glowfin.api.engine import retrieve_context

    started = time.perf_counter()
    context = await retrieve_context(state, repo_id, question)
    return {
        "question": question,
        "excerpts": [[e.file_path, e.start_line, e.end_line, e.symbol] for e in context.excerpts],
        "ranked": list(dict.fromkeys(c.file_path for c in context.chunks)),
        "found": list(dict.fromkeys(c.file_path for c in context.candidates)),
        "seconds": round(time.perf_counter() - started, 2),
    }


def score(row: dict[str, Any], answer: str, project: str, root: Path, symbols: Any) -> None:
    """Add the gold evidence for ``answer`` and how much of it ``row``'s search reached."""
    files = gold_files(answer, root)
    defs = gold_defs(gold_names(answer, project), files, symbols)
    weight = Counter(files)
    for d in defs:  # a gold definition makes its file gold too
        weight[d.file] += 1
    main = weight.most_common(1)[0][0] if weight else None
    excerpts = row["excerpts"]
    shown = {e[0] for e in excerpts}

    def shows(d: Any) -> bool:
        return any(e[0] == d.file and e[1] <= d.end and d.start <= e[2] for e in excerpts)

    row.update(
        gold_files=sorted(weight),
        gold_defs=[f"{d.file}:{d.start}-{d.end} {d.qualified_name}" for d in defs],
        main=main,
        file=bool(shown & set(weight)),
        main_shown=main in shown if main else None,
        main_ranked=main in row["ranked"] if main else None,
        main_found=main in row["found"] if main else None,
        defs=sum(map(shows, defs)) / len(defs) if defs else None,
    )


def summary(rows: list[dict[str, Any]]) -> str:
    scored = [r for r in rows if r["gold_files"]]
    if not scored:
        return "no questions with gold evidence"

    def rate(key: str) -> float:
        return sum(bool(r[key]) for r in scored) / len(scored)

    with_defs = [r["defs"] for r in scored if r["defs"] is not None]
    return (
        f"N={len(scored):3} of {len(rows):3}  file {rate('file'):.2f}"
        f"  main {rate('main_shown'):.2f}"
        f"  ranked {rate('main_ranked'):.2f}  found {rate('main_found'):.2f}"
        f"  defs {statistics.mean(with_defs) if with_defs else 0:.2f}"
        f"  {statistics.median(r['seconds'] for r in rows):.1f}s"
    )


async def run(args: argparse.Namespace) -> dict[str, list[dict[str, Any]]]:
    from glowfin.api.engine import build_state
    from glowfin.config import Config

    work = Path(args.work_dir).expanduser()
    config = Config(data_dir=work / args.index_dir)  # type: ignore[call-arg]
    if args.embed_tests:
        config = config.model_copy(
            update={"index": config.index.model_copy(update={"embed_tests": True})}
        )
    if args.graph_hops is not None:
        retrieval = config.retrieval.model_copy(update={"graph_expansion_hops": args.graph_hops})
        config = config.model_copy(update={"retrieval": retrieval})
    state = build_state(config)
    datasets, repos = Path(args.datasets).expanduser(), Path(args.repos).expanduser()
    previous = json.loads(Path(args.rescore).expanduser().read_text()) if args.rescore else {}
    wanted = [n for n in args.only.split(",") if n] or sorted(previous or PINS)
    results: dict[str, list[dict[str, Any]]] = {}
    for project in wanted:
        questions_file = datasets / f"sweqa-{project}.jsonl"
        if not questions_file.is_file() or not (repos / project / ".git").exists():
            continue
        root = snapshot(repos / project, PINS[project], work / "sweqa-repos" / project)
        record = state.metadata.find_repo_by_source(str(root.resolve()))
        if record is None or (record.status != "ready" and not previous):
            started = time.perf_counter()
            record = state.metadata.get_repo(state.pipeline.index(root, name=project).repo_id)
            print(f"{project:9} indexed in {time.perf_counter() - started:.0f}s", flush=True)
        items = [json.loads(line) for line in questions_file.read_text().splitlines() if line]
        if previous:
            rows = previous.get(project, [])
        else:
            rows = [await search(state, record.id, item["question"]) for item in items]
        symbols = state.symbol_table(record.id)
        for row, item in zip(rows, items, strict=True):
            score(row, item["answer"], project, root, symbols)
        results[project] = rows
        print(f"{project:9} {summary(rows)}", flush=True)
    every = [r for rows in results.values() for r in rows]
    print(f"{'all':9} {summary(every)}", flush=True)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--datasets", required=True, help="folder with sweqa-<project>.jsonl")
    parser.add_argument("--repos", required=True, help="folder of full-history clones")
    parser.add_argument("--work-dir", default="~/.cache/glowfin-eval/swebench")
    parser.add_argument("--only", default="", help="comma-separated project names")
    parser.add_argument("--index-dir", default="sweqa-index", help="data folder under --work-dir")
    parser.add_argument("--embed-tests", action="store_true", help="index with embed_tests on")
    parser.add_argument("--graph-hops", type=int, default=None, help="graph_expansion_hops")
    parser.add_argument("--rescore", default="", help="score a saved run again, without search")
    parser.add_argument("--out", default="")
    args = parser.parse_args(argv)
    results = asyncio.run(run(args))
    out = args.out or args.rescore
    if out:
        Path(out).expanduser().write_text(json.dumps(results, indent=1), encoding="utf-8")
    return 0 if results else 1


if __name__ == "__main__":
    raise SystemExit(main())
