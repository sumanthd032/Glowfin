"""SWE-bench Lite file localization: does Glowfin find the file a real fix changed, in the code
as it was before the fix?

`SWE-bench Lite <https://huggingface.co/datasets/princeton-nlp/SWE-bench_Lite>`_ (MIT) pairs
300 GitHub issues of 12 Python projects with the commit each issue was filed against and the
patch that fixed it. Unlike ``issue_eval`` (whose fixes are already in the indexed code), each
instance here is scored on the code before its fix: the project's clone is checked out at the
instance's base commit and indexed. Instances run in date order, so after the first one only
the files that changed since the previous instance are read again.

For each instance the problem statement (its first line is the issue's title; SWE-bench's
hints, the later comments, are not used) is given to:

* ``glowfin issue``, the navigator (:func:`glowfin.explore.issues.locate`);
* **title search**: the title searched and turned into a reading path, as in ``issue_eval``;
* **text search**: the whole problem statement as one search query, the usual retrieval
  baseline (SWE-bench's own baseline searches the statement with BM25).

Gold files are the non-test files the patch changes that exist at the base commit (one per
instance in Lite). Scores, over the distinct files each method lists, in its order:

* ``acc@1``, ``acc@3``, ``acc@5``: a gold file is among the first 1, 3 or 5 files;
* ``tests``: the navigator lists a test file the fix's test patch changed.

No LLM tokens. Needs the clones (full history) under ``--repos``, named after the projects
(``requests``, ``pytest``, ...); projects without a clone are skipped::

    python -m tests.eval.swebench_eval --data swe-bench-lite-test.parquet \\
        --repos ~/.cache/glowfin-eval/swebench/repos --out lite.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_DIFF_RE = re.compile(r"^diff --git a/(\S+) b/(\S+)$", re.M)


@dataclass
class Instance:
    instance_id: str
    project: str  # the clone's folder name: "pytest" for pytest-dev/pytest
    base_commit: str
    created_at: str
    problem_statement: str
    gold: list[str]  # non-test files the patch changes that exist before it
    gold_tests: list[str]


def changed_files(patch: str) -> list[tuple[str, bool]]:
    """(path, existed before) for every file a unified git diff touches."""
    files: list[tuple[str, bool]] = []
    for match in _DIFF_RE.finditer(patch):
        header = patch[match.end() : match.end() + 300].split("\ndiff --git", 1)[0]
        new = "new file mode" in header or "--- /dev/null" in header
        files.append((match.group(1), not new))
    return files


def load_instances(data: Path, projects: set[str]) -> list[Instance]:
    import pyarrow.parquet as pq

    from glowfin.retrieval.router import is_test_path

    instances = []
    for row in pq.read_table(data).to_pylist():  # type: ignore[no-untyped-call]
        project = row["repo"].split("/", 1)[1]
        if project not in projects:
            continue
        files = changed_files(row["patch"])
        instances.append(
            Instance(
                instance_id=row["instance_id"],
                project=project,
                base_commit=row["base_commit"],
                created_at=row["created_at"],
                problem_statement=row["problem_statement"],
                gold=[f for f, existed in files if existed and not is_test_path(f)],
                gold_tests=[f for f, _ in changed_files(row["test_patch"])],
            )
        )
    return sorted(instances, key=lambda i: (i.project, i.created_at))


def checkout(clone: Path, commit: str) -> None:
    subprocess.run(["git", "checkout", "-q", "-f", commit], cwd=clone, check=True)
    subprocess.run(["git", "clean", "-q", "-f", "-d"], cwd=clone, check=True)


def distinct(files: list[str]) -> list[str]:
    return list(dict.fromkeys(files))


def accuracy(files: list[str], gold: set[str]) -> dict[str, bool]:
    ranked = distinct(files)
    return {f"acc@{k}": bool(gold & set(ranked[:k])) for k in (1, 3, 5)}


def build_eval_state(data_dir: Path) -> Any:
    from glowfin.api.engine import build_state
    from glowfin.config import Config
    from glowfin.generation.scorer import GroundingScorer

    class _NoNLI:  # nothing is answered
        def predict(self, *_a: Any, **_k: Any) -> Any:
            raise RuntimeError("not used")

    def _no_llm() -> Any:
        raise RuntimeError("the SWE-bench benchmark spends no LLM tokens")

    config = Config(data_dir=data_dir)
    return build_state(config, scorer=GroundingScorer(model=_NoNLI()), llm_factory=_no_llm)


async def score(state: Any, instance: Instance, clone: Path, steps: int) -> dict[str, Any]:
    from glowfin.api.engine import retrieve_context
    from glowfin.explore.issues import Issue, locate
    from glowfin.explore.tours import choose_stops

    started = time.perf_counter()
    checkout(clone, instance.base_commit)
    indexed = await asyncio.to_thread(state.pipeline.index, clone, name=instance.project)
    index_seconds = time.perf_counter() - started
    record = state.metadata.get_repo(indexed.repo_id)
    title, _, body = instance.problem_statement.strip().partition("\n")
    issue = Issue(title.strip(), body.strip())
    gold = set(instance.gold)

    t0 = time.perf_counter()
    result = await locate(state, record, issue, steps=steps)
    seconds = time.perf_counter() - t0
    navigator = [p.stop.file for p in result.places]
    tests = {t.file for t in result.tests} | set(result.test_files)

    table = state.symbol_table(record.id)
    by_title = await retrieve_context(state, record.id, issue.title, deep=True)
    title_files = [s.file for s in choose_stops(by_title.chunks, table, steps, issue.title)]
    by_text = await retrieve_context(state, record.id, instance.problem_statement, deep=True)
    text_files = [c.file_path for c in by_text.chunks]

    return {
        "instance": instance.instance_id,
        "project": instance.project,
        "gold": sorted(gold),
        "navigator": distinct(navigator),
        "why": [p.reasons for p in result.places],
        "title_search": distinct(title_files),
        "text_search": distinct(text_files),
        **{f"navigator_{k}": v for k, v in accuracy(navigator, gold).items()},
        **{f"title_{k}": v for k, v in accuracy(title_files, gold).items()},
        **{f"text_{k}": v for k, v in accuracy(text_files, gold).items()},
        "test_hit": bool(set(instance.gold_tests) & tests) if instance.gold_tests else None,
        "chunks": indexed.num_chunks,
        "index_seconds": round(index_seconds, 1),
        "seconds": round(seconds, 2),
    }


def summary(rows: list[dict[str, Any]]) -> str:
    def rate(key: str) -> str:
        return f"{sum(bool(r[key]) for r in rows) / len(rows):.2f}"

    with_tests = [r for r in rows if r["test_hit"] is not None]
    parts = [f"N={len(rows)}"]
    for method in ("navigator", "title", "text"):
        parts.append(f"{method} " + "/".join(rate(f"{method}_acc@{k}") for k in (1, 3, 5)))
    parts.append(f"tests {sum(bool(r['test_hit']) for r in with_tests)}/{len(with_tests)}")
    parts.append(f"median {statistics.median(r['seconds'] for r in rows):.1f}s")
    return "  ".join(parts)


async def run(args: argparse.Namespace) -> list[dict[str, Any]]:
    repos = Path(args.repos).expanduser()
    projects = {p.name for p in repos.iterdir() if (p / ".git").exists()}
    wanted = {n for n in args.only.split(",") if n}
    if wanted:
        projects &= wanted
    instances = load_instances(Path(args.data).expanduser(), projects)
    if args.limit:
        seen: dict[str, int] = {}
        limited = []
        for instance in instances:
            seen[instance.project] = seen.get(instance.project, 0) + 1
            if seen[instance.project] <= args.limit:
                limited.append(instance)
        instances = limited
    state = build_eval_state(Path(args.work_dir).expanduser() / "index")
    rows: list[dict[str, Any]] = []
    for instance in instances:
        if not instance.gold:
            print(f"{instance.instance_id}: the fix only adds files, skipped")
            continue
        row = await score(state, instance, repos / instance.project, args.steps)
        rows.append(row)
        print(
            f"{row['instance']:28} nav={int(row['navigator_acc@1'])}"
            f"{int(row['navigator_acc@3'])}{int(row['navigator_acc@5'])} "
            f"title={int(row['title_acc@1'])}{int(row['title_acc@3'])}{int(row['title_acc@5'])} "
            f"text={int(row['text_acc@1'])}{int(row['text_acc@3'])}{int(row['text_acc@5'])} "
            f"tests={row['test_hit']} index {row['index_seconds']}s, {row['seconds']}s",
            flush=True,
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, help="SWE-bench Lite test parquet file")
    parser.add_argument("--repos", required=True, help="folder of full-history clones")
    parser.add_argument("--work-dir", default="~/.cache/glowfin-eval/swebench")
    parser.add_argument("--only", default="", help="comma-separated project names")
    parser.add_argument("--limit", type=int, default=0, help="instances per project (0: all)")
    parser.add_argument("--steps", type=int, default=6)
    parser.add_argument("--out", default="", help="write every row as JSON")
    args = parser.parse_args(argv)
    rows = asyncio.run(run(args))
    if not rows:
        print("No instances ran.")
        return 1
    by_project: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_project.setdefault(row["project"], []).append(row)
    print("\nacc@1/acc@3/acc@5 over distinct files")
    for project, project_rows in sorted(by_project.items()):
        print(f"{project:10} {summary(project_rows)}")
    print(f"\n{'all':10} {summary(rows)}")
    if args.out:
        Path(args.out).expanduser().write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
