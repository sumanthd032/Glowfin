"""Issue navigator benchmark: does ``glowfin issue`` point at the files the fix changed?

Each case in ``issue_cases.json`` is a closed GitHub issue and the one merged pull request that
fixed it, in a repository indexed at a commit after that fix. The fix's non-test code files that
exist at that commit are the gold places, and its test files the gold tests. Only references
are stored; the issue's text is fetched once (``gh`` or ``GITHUB_TOKEN``) and cached under
``--cache``.

* ``any@k``: a gold file is among the places (k = ``--steps``, 6 by default).
* ``top1``: the place to start with is in a gold file.
* ``recall@k``: the share of gold files among the places.
* ``tests``: a gold test file is among the related tests (cases whose fix changed a test).

Every case is also scored on a baseline, the issue's title searched and turned into a reading
path the way ``glowfin tour`` does, so a change can be judged against plain search. Costs no LLM
tokens. The repositories must already be indexed under ``GLOWFIN_DATA_DIR`` with the names the
cases use (``glowfin index <clone> --name <repo>``).

    GLOWFIN_DATA_DIR=~/.cache/glowfin-eval/big/data uv run python -m tests.eval.issue_eval
    uv run python -m tests.eval.issue_eval --only flask,cobra --out issues.json

The cases' fixes are already in the indexed code, so a name the fix added can help; the score
is an upper bound on what the navigator does before a fix exists.

On the 88 cases (15 repositories): any@6 0.85 (search 0.76), top1 0.68 (search 0.53),
recall@6 0.74 (search 0.66), tests 38/70, median 4.5 s per issue.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path
from typing import Any

from glowfin.api.engine import build_state, retrieve_context
from glowfin.config import get_config
from glowfin.explore.issues import Issue, fetch_issue, locate
from glowfin.explore.tours import choose_stops

CASES = Path(__file__).with_name("issue_cases.json")


def issue_for(case: dict[str, Any], cache: Path) -> Issue:
    path = cache / f"{case['slug'].replace('/', '__')}-{case['issue']}.json"
    if path.is_file():
        return Issue(**json.loads(path.read_text(encoding="utf-8")))
    issue = fetch_issue(f"https://github.com/{case['slug']}/issues/{case['issue']}", comments=5)
    path.write_text(json.dumps(issue.__dict__), encoding="utf-8")
    return issue


async def score(case: dict[str, Any], state: Any, record: Any, issue: Issue, steps: int) -> dict:
    started = time.perf_counter()
    result = await locate(state, record, issue, steps=steps)
    seconds = time.perf_counter() - started
    files = [p.stop.file for p in result.places]
    gold = set(case["code"])
    context = await retrieve_context(state, record.id, issue.title, deep=True)
    table = state.symbol_table(record.id)
    base = [s.file for s in choose_stops(context.chunks, table, steps, issue.title)]
    tests = {t.file for t in result.tests} | set(result.test_files)
    return {
        "repo": case["repo"],
        "issue": case["issue"],
        "gold": sorted(gold),
        "files": files,
        "start": result.start.stop.file if result.start else None,
        "why": [p.reasons for p in result.places],
        "any": bool(gold & set(files)),
        "top1": bool(result.start and result.start.stop.file in gold),
        "recall": len(gold & set(files)) / len(gold),
        "base": base,
        "base_any": bool(gold & set(base)),
        "base_top1": bool(base and base[0] in gold),
        "base_recall": len(gold & set(base)) / len(gold),
        "test_hit": bool(set(case["tests"]) & tests) if case["tests"] else None,
        "seconds": round(seconds, 2),
    }


def summary(rows: list[dict]) -> str:
    def mean(key: str) -> float:
        return sum(float(r[key]) for r in rows) / len(rows)

    with_tests = [r for r in rows if r["test_hit"] is not None]
    hits = sum(bool(r["test_hit"]) for r in with_tests)
    return (
        f"N={len(rows)}  any {mean('any'):.2f} (search {mean('base_any'):.2f})  "
        f"top1 {mean('top1'):.2f} (search {mean('base_top1'):.2f})  "
        f"recall {mean('recall'):.2f} (search {mean('base_recall'):.2f})  "
        f"tests {hits}/{len(with_tests)}  "
        f"median {statistics.median(r['seconds'] for r in rows):.1f}s"
    )


async def run(args: argparse.Namespace) -> list[dict]:
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    wanted = {n for n in args.only.split(",") if n}
    cache = Path(args.cache).expanduser()
    cache.mkdir(parents=True, exist_ok=True)
    state = build_state(get_config())
    repos = {r.name: r for r in state.metadata.list_repos()}
    rows: list[dict] = []
    for case in cases:
        if wanted and case["repo"] not in wanted:
            continue
        record = repos.get(case["repo"])
        if record is None or record.status != "ready":
            print(f"{case['repo']}: not indexed, skipped")
            continue
        if record.head_sha and record.head_sha != case["commit"]:
            print(
                f"{case['repo']}: indexed at {record.head_sha[:10]}, cases at {case['commit'][:10]}"
            )
        row = await score(case, state, record, issue_for(case, cache), args.steps)
        rows.append(row)
        print(
            f"{row['repo']:12} #{row['issue']:<6} any={row['any']:d} top1={row['top1']:d} "
            f"rec={row['recall']:.2f} | search any={row['base_any']:d} "
            f"top1={row['base_top1']:d} rec={row['base_recall']:.2f} | "
            f"tests={row['test_hit']} {row['seconds']:.1f}s",
            flush=True,
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", default="", help="comma-separated repository names")
    parser.add_argument("--steps", type=int, default=6)
    parser.add_argument("--cache", default="~/.cache/glowfin-eval/issues")
    parser.add_argument("--out", default="", help="write every row as JSON")
    args = parser.parse_args(argv)
    rows = asyncio.run(run(args))
    if not rows:
        print("No cases ran.")
        return 1
    by_repo: dict[str, list[dict]] = {}
    for row in rows:
        by_repo.setdefault(row["repo"], []).append(row)
    print()
    for repo, repo_rows in sorted(by_repo.items()):
        print(f"{repo:12} {summary(repo_rows)}")
    print(f"\n{'all':12} {summary(rows)}")
    if args.out:
        Path(args.out).expanduser().write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
