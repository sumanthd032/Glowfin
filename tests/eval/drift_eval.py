"""Drift benchmark: plant drift in a frozen repository and check that it is found.

``tests/eval/drift_mutations.json`` lists edits to the code of the frozen Glowfin snapshot (a
changed default, a renamed environment variable, a deleted script, a renamed function or
command) that leave known lines of its docs stale. The benchmark runs drift detection on an
untouched copy and on each mutated copy and reports:

* **caught**: mutations with a finding (contradicted or stale) within a line of a doc line they
  made stale;
* **known errors found**: lines of the snapshot's docs that were already wrong (``known_stale``,
  checked by hand) and were flagged; finding them is correct;
* **false alarms to review**: other findings on the untouched copy, and findings on mutated
  copies that match no mutation and weren't on the untouched copy. A human decides which are
  real, and adds the real ones to ``known_stale``;
* tokens and time per run, and the tokens of a second run on unchanged code (cache reuse).

It spends LLM tokens: pass an OpenAI-compatible endpoint (as for ``answer_eval``).
``--rescore`` scores a saved report again (after ``known_stale`` changes) without any LLM.

Usage::

    python -m tests.eval.drift_eval --base-url URL --model M --key-env GEMINI_API_KEY \\
        --out drift.json
    python -m tests.eval.drift_eval --rescore drift.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from tests.eval.answer_eval import _llm_factory, _UsageTap
from tests.eval.run_eval import CASES_DIR, load_suite

MUTATIONS = Path(__file__).resolve().parent / "drift_mutations.json"
FLAGGED = {"contradicted", "stale"}


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=eval", "-c", "user.email=eval@localhost", *args],
        check=True,
        capture_output=True,
    )


def make_copy(source: Path, target: Path, mutations: list[dict[str, Any]]) -> None:
    """Copy ``source`` to ``target`` and apply ``mutations`` (committed, like a real change)."""
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target, symlinks=True)
    for mutation in mutations:
        for edit in mutation["edits"]:
            paths = sorted(target.glob(edit["glob"])) if "glob" in edit else [target / edit["path"]]
            if edit.get("delete"):
                for path in paths:
                    path.unlink()
                continue
            hits = 0
            for path in paths:
                text = path.read_text(encoding="utf-8")
                if edit["find"] in text:
                    count = text.count(edit["find"]) if edit.get("all") else 1
                    path.write_text(text.replace(edit["find"], edit["replace"], count))
                    hits += count
            if not hits:
                raise SystemExit(f"{mutation['name']}: {edit['find']!r} not found")
    if mutations:
        _git(target, "add", "-A")
        _git(target, "commit", "-qm", "planted drift")


_MARKUP_RE = re.compile(r"^\s*(?:[-+*]|\d+[.)])\s+|[`*_>#|]")


def _plain(text: str) -> str:
    return " ".join(_MARKUP_RE.sub(" ", text).lower().split())


def _covers(finding: dict[str, Any], expected: dict[str, Any], docs: Path | None) -> bool:
    """Whether ``finding`` is about the expected doc line: on it, or a statement starting on
    the line before that runs onto it (checked in the docs under ``docs``). A neighbouring
    list item or sentence doesn't count."""
    line = int(finding["doc_line"])
    if finding["doc_file"] != expected["file"]:
        return False
    if line == expected["line"]:
        return True
    if line != expected["line"] - 1 or docs is None:
        return False
    try:
        lines = (docs / expected["file"]).read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    start = _plain(lines[expected["line"] - 1])[:30] if expected["line"] <= len(lines) else ""
    return bool(start) and start in _plain(str(finding.get("claim") or ""))


def caught(
    mutation: dict[str, Any], findings: list[dict[str, Any]], docs: Path | None = None
) -> bool:
    return any(
        f["status"] in FLAGGED and _covers(f, e, docs) for e in mutation["expect"] for f in findings
    )


def score(report: dict[str, Any], spec: dict[str, Any], docs: Path | None = None) -> None:
    """Fill in ``mutations``, ``summary`` and each run's ``unexplained`` from its findings
    (``docs``: a copy of the snapshot, whose documentation every run shares)."""
    known = spec.get("known_stale", [])
    runs = report["runs"]

    def is_known(finding: dict[str, Any]) -> bool:
        return caught({"expect": known}, [finding], docs)

    clean_keys = {
        (f["doc_file"], f["doc_line"])
        for f in runs["clean"]["findings"]
        if f["status"] in FLAGGED and not is_known(f)
    }
    results = []
    for mutation_set in spec["sets"]:
        run = runs.get(mutation_set["name"])
        if run is None:
            continue
        for mutation in mutation_set["mutations"]:
            hit = caught(mutation, run["findings"], docs)
            results.append(
                {"set": mutation_set["name"], "mutation": mutation["name"], "caught": hit}
            )
        run["unexplained"] = [
            f
            for f in run["findings"]
            if f["status"] in FLAGGED
            and not is_known(f)
            and not any(caught(m, [f], docs) for m in mutation_set["mutations"])
            and (f["doc_file"], f["doc_line"]) not in clean_keys
        ]
    all_findings = [f for run in runs.values() for f in run["findings"]]
    report["mutations"] = results
    report["summary"] = {
        "caught": sum(r["caught"] for r in results),
        "mutations": len(results),
        "known_found": sum(caught({"expect": [k]}, all_findings, docs) for k in known),
        "known": len(known),
        "clean_flagged": len(clean_keys),
        "unexplained_flagged": sum(len(r.get("unexplained", [])) for r in runs.values()),
        "tokens": {name: run["tokens"] for name, run in runs.items()},
        "rerun_tokens": report.get("rerun_tokens"),
    }


async def run_drift_on(state: Any, root: Path, name: str, tap: _UsageTap) -> dict[str, Any]:
    from glowfin.api.engine import run_drift

    repo_id = state.pipeline.index(root, name=name).repo_id
    record = state.metadata.get_repo(repo_id)
    tap.calls.clear()
    started = time.perf_counter()
    reporter = await run_drift(state, record)
    seconds = time.perf_counter() - started
    findings = [f.to_dict() for f in reporter.findings]
    return {
        "findings": findings,
        "counts": reporter.counts(),
        "calls": len(tap.calls),
        "tokens": sum(c["prompt"] + c["completion"] for c in tap.calls),
        "seconds": round(seconds, 1),
    }


async def main_async(args: argparse.Namespace) -> dict[str, Any]:
    from glowfin.api.engine import build_state
    from glowfin.config import Config

    tap = _UsageTap()
    tap.install()
    work = args.work_dir.expanduser()
    spec = json.loads(MUTATIONS.read_text())
    _, corpus, _ = load_suite(CASES_DIR / f"{spec['corpus']}.json", work)
    data_dir = work / "drift-data"
    if args.fresh:
        shutil.rmtree(data_dir, ignore_errors=True)
    config = Config(data_dir=data_dir)  # type: ignore[call-arg]
    state = build_state(config, llm_factory=_llm_factory(args))

    report: dict[str, Any] = {"label": args.label, "model": args.model, "runs": {}}
    clean = work / "drift" / "clean"
    make_copy(corpus, clean, [])
    report["runs"]["clean"] = await run_drift_on(state, clean, "drift-clean", tap)
    print(f"clean: {report['runs']['clean']['counts']}  tokens {report['runs']['clean']['tokens']}")
    if args.rerun:
        again = await run_drift_on(state, clean, "drift-clean", tap)
        report["rerun_tokens"] = again["tokens"]
        print(f"clean again: tokens {again['tokens']}")

    for mutation_set in spec["sets"]:
        root = work / "drift" / mutation_set["name"]
        make_copy(corpus, root, mutation_set["mutations"])
        run = await run_drift_on(state, root, f"drift-{mutation_set['name']}", tap)
        report["runs"][mutation_set["name"]] = run
        for mutation in mutation_set["mutations"]:
            hit = caught(mutation, run["findings"], clean)
            print(f"  [{'x' if hit else ' '}] {mutation['name']}")
    score(report, spec, clean)
    return report


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--work-dir", type=Path, default=Path("~/.cache/glowfin-eval"))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--label", default="")
    parser.add_argument("--base-url")
    parser.add_argument("--model")
    parser.add_argument("--key-env", default="GLOWFIN_LLM_API_KEY")
    parser.add_argument("--env-file", default=".env")
    parser.add_argument("--effort", help="reasoning effort (low, medium, high)")
    parser.add_argument("--rerun", action="store_true", help="also time a second, unchanged run")
    parser.add_argument("--fresh", action="store_true", help="start from an empty data directory")
    parser.add_argument("--rescore", type=Path, help="score a saved report again (no LLM)")
    args = parser.parse_args(argv)
    if args.rescore:
        report = json.loads(args.rescore.read_text())
        clean = args.work_dir.expanduser() / "drift" / "clean"
        score(report, json.loads(MUTATIONS.read_text()), clean if clean.is_dir() else None)
    elif not (args.base_url and args.model):
        parser.error("--base-url and --model are required (or --rescore REPORT)")
    else:
        report = asyncio.run(main_async(args))
    print(json.dumps(report["summary"], indent=1))
    if args.out:
        args.out.write_text(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
