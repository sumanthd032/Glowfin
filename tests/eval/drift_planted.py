"""Drift recall on real repositories: plant drift the way real changes do, check it is found.

For each repository of the corpus, in a throwaway worktree at ``HEAD``:

* **renames**: names that the docs mention and the project's code defines (a function, a type, a
  flag, an environment variable) are renamed everywhere in the code, one commit each, the way a
  refactor does. Every doc line that mentions one should then be flagged as stale, at high or
  medium confidence, ideally suggesting the new name;
* **values**: documented defaults that the code agrees with today get another literal in the
  code, one commit each. Each such doc line should then be flagged as contradicted.

It reports recall (planted changes with at least one of their doc lines flagged), line recall,
how often the suggestion is the new name, and **new false alarms**: problems on the mutated copy
that are neither planted nor on the untouched copy (should be zero). No LLM, no index.

    uv run python -m tests.eval.drift_planted --only kueue,flask --per-repo 6
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from glowfin.config import get_config
from glowfin.drift.docset import DocRole, is_doc_path
from glowfin.drift.findings import PROBLEMS, DriftFinding, at_least
from glowfin.drift.mentions import Mention, mentions
from glowfin.drift.references import _definition_patterns, _in_source
from glowfin.drift.runner import OfflineState, Workspace, check_statements, documentation
from glowfin.drift.statements import Statement, read_statements
from glowfin.storage.metadata import RepoRecord

_SKIP = re.compile(r"(^|/)(vendor|third_party|node_modules)/")
_COMMON_WORDS = frozenset(
    "config default options settings client server handler error errors value values name "
    "string number object result results context request response data model models main "
    "index item items list type types test tests build run start stop status version".split()
)


@dataclass
class Planted:
    kind: str  # "rename" | "value"
    name: str
    new: str
    lines: set[tuple[str, int]] = field(default_factory=set)  # doc lines that should be flagged
    caught: set[tuple[str, int]] = field(default_factory=set)
    suggested: bool = False


def _git(root: Path, *args: str, check: bool = True) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=eval", "-c", "user.email=eval@localhost", *args],
        capture_output=True,
        text=True,
        check=check,
    )
    return done.stdout


async def _check(root: Path) -> tuple[list[DriftFinding], list[Statement], Workspace]:
    workspace = Workspace.open(root)
    docs, _ = documentation(workspace)
    statements = [s for doc, text in docs for s in read_statements(doc.path, text)]
    record = RepoRecord(id="planted", name=root.name, source=str(root))
    run = await check_statements(
        OfflineState(get_config(), root), record, statements, llm=None, workspace=workspace
    )
    return run.findings, statements, workspace


def _new_name(name: str) -> str:
    if re.fullmatch(r"[A-Z][A-Z0-9_]+", name):
        return f"{name}_NEXT"
    if "-" in name:
        return f"{name}-next"
    if "_" in name or name.islower():
        return f"{name}_next"
    return f"{name}Next"


def _distinctive(name: str) -> bool:
    """A name a rename benchmark can plant safely: not a dunder or a common word."""
    if name.startswith("__") or name.lower() in _COMMON_WORDS or not re.fullmatch(r"[\w-]+", name):
        return False
    return len(name) >= 6 and (bool(re.search(r"[_-]|[a-z][A-Z]", name)) or len(name) >= 10)


def _case_variants(name: str, new: str) -> list[tuple[str, str]]:
    """A refactor renames every spelling: the JSON name ``batchPeriod`` and the Go field
    ``BatchPeriod``, the setting ``max_retries`` and the constant ``MAX_RETRIES``."""
    pairs = [(name, new), (name[0].upper() + name[1:], new[0].upper() + new[1:])]
    pairs.append((name[0].lower() + name[1:], new[0].lower() + new[1:]))
    if "_" in name and name.islower():
        pairs.append((name.upper(), new.upper()))
    if "-" in name:
        # A flag's variable and field: --no-sources is `no_sources` in clap, `noSources` in Go.
        def camel(word: str) -> str:
            head, *rest = word.split("-")
            return head + "".join(p.title() for p in rest)

        pairs.append((name.replace("-", "_"), new.replace("-", "_")))
        pairs.append((camel(name), camel(new)))
        pairs.append(
            (camel(name)[0].upper() + camel(name)[1:], camel(new)[0].upper() + camel(new)[1:])
        )
    return list(dict.fromkeys(pairs))


# A comment line (a doc comment naming a variable doesn't make the project read it).
_COMMENT_RE = re.compile(r"^\s*(?://|#(?!\[|!|include|define|if|endif)|/?\*|--|;|<!--)")


def _word_re(name: str) -> re.Pattern[str]:
    """``name`` as a whole word, ``--name`` included (a flag in a test), not inside a longer
    dashed word (``pre-name``, ``name-suffix``)."""
    return re.compile(rf"(?<!\w)(?<!\w-){re.escape(name)}(?!\w|-\w)")


def _rename_targets(
    root: Path, statements: list[Statement], workspace: Workspace, limit: int, seed: str
) -> list[Planted]:
    current = [s for s in statements if workspace.roles.get(s.doc_file) == DocRole.CURRENT]
    by_name: dict[str, tuple[Mention, set[tuple[str, int]]]] = {}
    for statement in current:
        for m in mentions(statement, workspace.project):
            if m.kind not in {"identifier", "env", "flag"} or not _distinctive(m.lookup):
                continue
            if m.kind == "flag" and not m.attributed:
                continue
            entry = by_name.setdefault(m.lookup, (m, set()))
            entry[1].add((statement.doc_file, statement.line))
    ranked = sorted(by_name, key=lambda n: hashlib.sha256(f"{seed}{n}".encode()).hexdigest())
    tree = workspace.tree
    basenames = {p.rsplit("/", 1)[-1] for p in tree.files | tree.dirs}
    out: list[Planted] = []
    for name in ranked:
        if len(out) >= limit:
            break
        mention, lines = by_name[name]
        listed = _git(root, "grep", "-l", "-i", "-w", "-F", "-e", name, check=False).splitlines()
        if any(_SKIP.search(f) for f in listed):
            continue  # a dependency has the name too: renaming the project's leaves it existing
        files = [f for f in listed if f and not is_doc_path(f)]
        if not files or len(files) > 25:
            continue
        if name in basenames:
            continue  # also a file's name (OWNERS_ALIASES): renaming the word leaves the file
        patterns = _definition_patterns(mention)
        defined = False
        for rel in files:
            if not _in_source(rel):
                continue  # defined by the project itself, not only by a test or an example
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
            code = [ln for ln in text.splitlines() if name in ln and not _COMMENT_RE.match(ln)]
            if any(p.search(line) for line in code for p in patterns):
                defined = True
                break
        if defined:
            out.append(Planted("rename", name, _new_name(name), lines))
    return out


def _apply_rename(root: Path, planted: Planted) -> bool:
    pairs = _case_variants(planted.name, planted.new)
    spellings = [a for old, _ in pairs for a in ("-e", old)]
    files = _git(root, "grep", "-l", "-w", "-F", *spellings, check=False).splitlines()
    changed = False
    for rel in files:
        if not rel or is_doc_path(rel) or _SKIP.search(rel):
            continue
        path = root / rel
        text = path.read_text(encoding="utf-8", errors="replace")
        new_text = text
        for old_name, new_name in pairs:
            new_text = _word_re(old_name).sub(new_name, new_text)
        if new_text != text:
            path.write_text(new_text, encoding="utf-8")
            changed = True
    if changed:
        _git(root, "commit", "-qam", f"Rename {planted.name} to {planted.new}")
    return changed


def _value_targets(findings: list[DriftFinding], limit: int, seed: str) -> list[Planted]:
    supported = [
        f
        for f in findings
        if f.kind == "value"
        and f.status == "supported"
        and f.code_file
        and (f.evidence or {}).get("sites", 1) == 1  # one binding: one edit changes the default
    ]
    supported.sort(key=lambda f: hashlib.sha256(f"{seed}{f.fingerprint}".encode()).hexdigest())
    out: list[Planted] = []
    seen: set[tuple[str, int]] = set()
    for f in supported:
        if len(out) >= limit:
            break
        where = (f.code_file or "", f.code_start or 0)
        if where in seen:
            continue
        seen.add(where)
        planted = Planted("value", f.subject or "", f"{where[0]}:{where[1]}")
        planted.lines.add((f.doc_file, f.doc_line))
        out.append(planted)
    return out


def _mutated(literal: str) -> str | None:
    if re.fullmatch(r"-?\d+", literal):
        return str(int(literal) + 7)
    if re.fullmatch(r"-?\d*\.\d+", literal):
        return repr(float(literal) * 2 + 1)
    if literal in {"True", "False"}:
        return "False" if literal == "True" else "True"
    if literal in {"true", "false"}:
        return "false" if literal == "true" else "true"
    return None


def _apply_value(root: Path, planted: Planted) -> bool:
    file, line_no = planted.new.rsplit(":", 1)
    path = root / file
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    index = int(line_no) - 1
    line = lines[index]
    # The literal after "=", ":", "default=" or the flag name: numbers, booleans, strings.
    match = re.search(r"(?<![\w.])(-?\d+(?:\.\d+)?|True|False|true|false)(?![\w.])", line)
    if match and _mutated(match.group(1)) is not None:
        replacement = _mutated(match.group(1)) or ""
    else:
        match = re.search(r"([\"'])([^\"'\s]{1,60})\1", line.split("=", 1)[-1])
        if not match:
            return False
        offset = len(line) - len(line.split("=", 1)[-1]) if "=" in line else 0
        start, end = match.start(2) + offset, match.end(2) + offset
        lines[index] = line[:start] + match.group(2) + "-next" + line[end:]
        path.write_text("".join(lines), encoding="utf-8")
        _git(root, "commit", "-qam", f"Change the default of {planted.name}")
        return True
    lines[index] = line[: match.start(1)] + replacement + line[match.end(1) :]
    path.write_text("".join(lines), encoding="utf-8")
    _git(root, "commit", "-qam", f"Change the default of {planted.name}")
    return True


def _bare(name: str) -> str:
    """``command.Run()`` -> ``Run``, ``--dry-run`` -> ``dry-run``."""
    return re.split(r"\.|::|#", name.strip().lstrip("-").removesuffix("()"))[-1]


def _problems(findings: list[DriftFinding], level: str) -> list[DriftFinding]:
    return [f for f in findings if f.status in PROBLEMS and at_least(f, level)]


def _key(f: DriftFinding) -> tuple[str, int, str]:
    return (f.doc_file, f.doc_line, f.subject or "")


async def run_repo(source: Path, per_repo: int, level: str) -> dict[str, object]:
    base_findings, statements, workspace = await _check(source)
    seed = source.name
    renames = _rename_targets(source, statements, workspace, per_repo, seed)
    values = _value_targets(base_findings, per_repo, seed)
    work = Path(tempfile.mkdtemp(prefix=f"planted-{source.name}-"))
    tree = work / "repo"
    _git(source, "worktree", "add", "-q", "--detach", str(tree), "HEAD")
    try:
        planted = [p for p in renames if _apply_rename(tree, p)]
        planted += [p for p in values if _apply_value(tree, p)]
        findings, _, _ = await _check(tree)
    finally:
        _git(source, "worktree", "remove", "--force", str(tree), check=False)
        shutil.rmtree(work, ignore_errors=True)
    baseline = {_key(f) for f in _problems(base_findings, "low")}
    explained: set[tuple[str, int, str]] = set()
    for f in _problems(findings, level):
        subject = _bare(f.subject or "")
        for p in planted:
            if subject.lower() != _bare(p.name).lower():
                continue
            explained.add(_key(f))  # flagged because of the planted change: never a false alarm
            if (f.doc_file, f.doc_line) in p.lines:
                p.caught.add((f.doc_file, f.doc_line))
                if p.kind == "rename" and _bare(f.suggestion or "").lower() == p.new.lower():
                    p.suggested = True
    false_alarms = [
        f
        for f in _problems(findings, level)
        if _key(f) not in baseline and _key(f) not in explained
    ]
    return {
        "repo": source.name,
        "planted": [
            {
                "kind": p.kind,
                "name": p.name,
                "new": p.new,
                "lines": sorted(p.lines),
                "caught": sorted(p.caught),
                "suggested": p.suggested,
            }
            for p in planted
        ],
        "false_alarms": [f"{f.doc_file}:{f.doc_line} {f.reason}" for f in false_alarms],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", default="~/.cache/glowfin-eval/realworld")
    parser.add_argument("--only", default="")
    parser.add_argument("--per-repo", type=int, default=6)
    parser.add_argument("--min-confidence", default="medium", choices=["low", "medium", "high"])
    parser.add_argument("--out", default="~/.cache/glowfin-eval/results/drift-planted.json")
    args = parser.parse_args(argv)
    corpus = Path(args.corpus).expanduser()
    wanted = {n for n in args.only.split(",") if n}
    repos = sorted(
        p for p in corpus.iterdir() if (p / ".git").exists() and (not wanted or p.name in wanted)
    )
    results = []
    totals = {"rename": [0, 0, 0, 0, 0], "value": [0, 0, 0, 0, 0]}  # n, caught, lines, hit, sugg
    alarms = 0
    for repo in repos:
        result = asyncio.run(run_repo(repo, args.per_repo, args.min_confidence))
        results.append(result)
        planted = result["planted"]
        assert isinstance(planted, list)
        for p in planted:
            t = totals[p["kind"]]
            t[0] += 1
            t[1] += bool(p["caught"])
            t[2] += len(p["lines"])
            t[3] += len(p["caught"])
            t[4] += p["suggested"]
        false_alarms = result["false_alarms"]
        assert isinstance(false_alarms, list)
        alarms += len(false_alarms)
        caught = sum(bool(p["caught"]) for p in planted)
        print(
            f"{repo.name:14} planted={len(planted):2} caught={caught:2} "
            f"new_false_alarms={len(false_alarms)}",
            flush=True,
        )
        for p in planted:
            if not p["caught"]:
                print(f"   missed {p['kind']} {p['name']} -> {p['new']} at {p['lines'][:3]}")
        for alarm in false_alarms[:10]:
            print(f"   false alarm: {alarm}")
    print()
    for kind, (n, caught, lines, hits, suggested) in totals.items():
        if n:
            print(
                f"{kind:6} planted={n:3} recall={caught / n:.2f} line_recall={hits / max(lines, 1):.2f}"
                + (f" suggestion={suggested / n:.2f}" if kind == "rename" else "")
            )
    print(f"new false alarms: {alarms}")
    Path(args.out).expanduser().write_text(json.dumps(results, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
