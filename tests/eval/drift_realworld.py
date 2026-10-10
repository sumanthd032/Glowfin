"""Drift on real repositories: how many findings, how fast, and what they are.

Runs the zero-token drift checks (``glowfin drift --no-llm``, no index or models) on a corpus of
real open-source checkouts and writes every finding to ``<out>/<repo>.jsonl`` for review, with a
summary table on stdout. Findings are audited by hand against ``drift_audit.json`` (fingerprint
-> "real" | "false" + note), which gives the precision per repository.

    uv run python -m tests.eval.drift_realworld --corpus ~/.cache/glowfin-eval/realworld
    uv run python -m tests.eval.drift_realworld --only kueue,cobra --show 20
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

from glowfin.config import get_config
from glowfin.drift.findings import PROBLEMS, at_least
from glowfin.drift.runner import OfflineState, detect_drift
from glowfin.storage.metadata import RepoRecord

AUDIT = Path(__file__).with_name("drift_audit.json")
TIERS = ("high", "medium", "low")


def _audit() -> dict[str, dict[str, str]]:
    if AUDIT.is_file():
        return json.loads(AUDIT.read_text(encoding="utf-8"))
    return {}


async def _run(root: Path) -> tuple[list, int, int, float]:
    record = RepoRecord(id="offline", name=root.name, source=str(root))
    started = time.perf_counter()
    run = await detect_drift(OfflineState(get_config(), root), record, llm=None)
    return run.findings, run.statements, len(run.doc_files), time.perf_counter() - started


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", default="~/.cache/glowfin-eval/realworld")
    parser.add_argument("--only", default="", help="comma-separated repository folder names")
    parser.add_argument("--out", default="~/.cache/glowfin-eval/results/drift-realworld")
    parser.add_argument("--show", type=int, default=0, help="print up to N problems per repo")
    parser.add_argument(
        "--min-confidence", default="medium", choices=["low", "medium", "high"],
        help="the lowest confidence to print and score (reports hide low by default)",
    )  # fmt: skip
    args = parser.parse_args(argv)

    corpus = Path(args.corpus).expanduser()
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    wanted = {n for n in args.only.split(",") if n}
    repos = sorted(
        p for p in corpus.iterdir() if (p / ".git").exists() and (not wanted or p.name in wanted)
    )
    audit = _audit()
    totals = {level: [0, 0, 0] for level in TIERS}  # problems, audited, real
    for root in repos:
        findings, statements, docs, seconds = asyncio.run(_run(root))
        with (out / f"{root.name}.jsonl").open("w", encoding="utf-8") as fh:
            for f in findings:
                fh.write(json.dumps(f.to_dict()) + "\n")
        problems = [f for f in findings if f.status in PROBLEMS]
        cells = []
        for level in TIERS:
            tier = [f for f in problems if f.confidence == level]
            judged = [audit[f.fingerprint] for f in tier if f.fingerprint in audit]
            real = sum(1 for j in judged if j.get("verdict") == "real")
            for i, n in enumerate((len(tier), len(judged), real)):
                totals[level][i] += n
            cells.append(f"{level}={len(tier):3} ({real}/{len(judged)} real)")
        print(
            f"{root.name:14} docs={docs:5} statements={statements:6} {'  '.join(cells)} "
            f"{seconds:6.1f}s",
            flush=True,
        )
        shown = [f for f in problems if at_least(f, args.min_confidence)]
        for f in shown[: args.show]:
            mark = audit.get(f.fingerprint, {}).get("verdict", "?")
            print(
                f"   [{mark}] {f.confidence[:4]} {f.doc_file}:{f.doc_line} {f.kind} "
                f"{f.fingerprint} {f.reason}"
            )
    print()
    for level in TIERS:
        problems_n, judged_n, real_n = totals[level]
        precision = real_n / judged_n if judged_n else float("nan")
        print(
            f"TOTAL {level:6} problems={problems_n:4} audited={judged_n:4} real={real_n:4} "
            f"precision={precision:.2f}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
