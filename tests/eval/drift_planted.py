"""Drift recall on real repositories: plant drift the way real changes do, check it is found.

For each repository of the corpus, in a throwaway worktree at ``HEAD``:

* **renames**: names that the docs mention and the project's code defines (a function, a type, a
  flag, an environment variable) are renamed everywhere in the code, one commit each, the way a
  refactor does. Every doc line that mentions one should then be flagged as stale, at high or
  medium confidence, ideally suggesting the new name;
* **values**: documented defaults that the code agrees with today get another literal in the
  code, one commit each. Each such doc line should then be flagged as contradicted.
* **definitions**: a command of the project's program, or one of its own prefixed environment
  variables, is renamed the way a developer renames it in the program: the registration (or the
  function, or the read) and every string of the name in the program's source. Every other
  mention of the word stays (comments, help texts, tests, scripts, a Dockerfile that sets it).
  Each doc line that mentions it should then be flagged, at medium confidence.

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
from glowfin.drift.references import (
    _CODE_FILE_RE,
    _definition_patterns,
    _in_source,
    _is_test_path,
    _reads_env,
    _registers_command,
)
from glowfin.drift.runner import OfflineState, Workspace, check_statements, documentation
from glowfin.drift.statements import Statement, read_statements
from glowfin.drift.values import agree
from glowfin.storage.metadata import RepoRecord

_SKIP = re.compile(r"(^|/)(vendor|third_party|node_modules)/")
_COMMON_WORDS = frozenset(
    "config default options settings client server handler error errors value values name "
    "string number object result results context request response data model models main "
    "index item items list type types test tests build run start stop status version".split()
)


@dataclass
class Planted:
    kind: str  # "rename" | "value" | "definition"
    name: str
    new: str
    lines: set[tuple[str, int]] = field(default_factory=set)  # doc lines that should be flagged
    caught: set[tuple[str, int]] = field(default_factory=set)
    suggested: bool = False
    sites: list[tuple[str, int]] = field(default_factory=list)  # definition lines to rename
    documented: str = ""  # for "value": the default the docs state (and the code agrees with)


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


def _definition_targets(
    root: Path, statements: list[Statement], workspace: Workspace, limit: int, seed: str
) -> list[Planted]:
    """Commands and the project's own variables whose definition lines can be renamed while
    the word stays somewhere else in the code."""
    project = workspace.project
    current = [s for s in statements if workspace.roles.get(s.doc_file) == DocRole.CURRENT]
    by_name: dict[str, tuple[Mention, set[tuple[str, int]]]] = {}
    for statement in current:
        for m in mentions(statement, project):
            own_command = (
                m.kind == "subcommand" and m.program and project.owns(m.program.split()[0])
            )
            own_env = m.kind == "env" and m.lookup.split("_", 1)[0] in project.prefixes
            if (own_command or own_env) and len(m.lookup) >= 3:
                entry = by_name.setdefault(m.lookup, (m, set()))
                entry[1].add((statement.doc_file, statement.line))
    ranked = sorted(by_name, key=lambda n: hashlib.sha256(f"{seed}{n}".encode()).hexdigest())
    out: list[Planted] = []
    for name in ranked:
        if len(out) >= limit:
            break
        mention, lines = by_name[name]
        listed = _git(root, "grep", "-l", "-I", "-w", "-F", "-e", name, check=False).splitlines()
        sites = _definition_sites(root, mention, [f for f in listed if f])
        if not sites:
            continue
        defining = {rel for rel, _ in sites}
        elsewhere = [
            f
            for f in listed
            if f and not is_doc_path(f) and not _SKIP.search(f) and f not in defining
        ]
        if not elsewhere:
            continue  # gone everywhere: the rename benchmark covers that
        planted = Planted("definition", name, _new_name(name.replace("-", "_")), lines)
        planted.sites = sites
        out.append(planted)
    return out


def _definition_sites(root: Path, m: Mention, files: list[str]) -> list[tuple[str, int]]:
    """The lines of the project's source that register the command or read the variable."""
    sites: list[tuple[str, int]] = []
    for rel in files:
        if is_doc_path(rel) or _SKIP.search(rel) or _is_test_path(rel):
            continue
        if not _CODE_FILE_RE.search(rel):
            continue
        lines = (root / rel).read_text(encoding="utf-8", errors="replace").splitlines()
        for i, line in enumerate(lines):
            if m.lookup not in line:
                continue
            window = lines[max(0, i - 6) : i + 1]
            if m.kind == "env" and _reads_env(m.lookup, rel, lines[max(0, i - 2) : i + 1]):
                sites.append((rel, i + 1))
            elif m.kind == "subcommand" and (
                _registers_command(m.lookup, rel, [line])
                or (
                    re.match(
                        rf"^\s*(?:async\s+)?def\s+{re.escape(m.lookup.replace('-', '_'))}\s*\(",
                        line,
                    )
                    and _registers_command(m.lookup, rel, window)
                )
            ):
                sites.append((rel, i + 1))
    return sites


def _apply_definition(root: Path, planted: Planted) -> bool:
    by_file: dict[str, list[int]] = {}
    for rel, number in planted.sites:
        by_file.setdefault(rel, []).append(number)
    old = planted.name.replace("-", "_") if planted.name.islower() else planted.name
    # The name as a string ("serve", 'APP_PORT'): what the program matches on or reads.
    quoted = re.compile(rf"([\"'`]){re.escape(planted.name)}\1")
    new_literal = rf"\g<1>{planted.new}\g<1>"
    for rel, numbers in by_file.items():
        path = root / rel
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        for number in numbers:
            line = lines[number - 1]
            replaced = quoted.sub(new_literal, line)
            if replaced == line:  # a function that is the command: rename the function
                replaced = _word_re(planted.name).sub(planted.new, line)
            if replaced == line and old != planted.name:
                replaced = _word_re(old).sub(planted.new, line)
            lines[number - 1] = replaced
        path.write_text("".join(lines), encoding="utf-8")
    # The rest of the program's strings of the name (a dispatch on "serve", a second read):
    # left alone, the program would no longer work, which no real rename leaves behind.
    listed = _git(root, "grep", "-l", "-I", "-F", "-e", planted.name, check=False).splitlines()
    for rel in listed:
        if (
            not rel
            or not _CODE_FILE_RE.search(rel)
            or is_doc_path(rel)
            or _SKIP.search(rel)
            or _is_test_path(rel)
            or rel.endswith((".sh", ".bash", ".zsh"))  # scripts that run the program
        ):
            continue
        path = root / rel
        text = path.read_text(encoding="utf-8", errors="replace")
        renamed = quoted.sub(new_literal, text)
        if renamed != text:
            path.write_text(renamed, encoding="utf-8")
    if not _git(root, "status", "--porcelain", "--untracked-files=no"):
        return False
    _git(root, "commit", "-qam", f"Rename the definition of {planted.name} to {planted.new}")
    return True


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
        planted.documented = str((f.evidence or {}).get("documented") or "")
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


_LITERAL_RE = re.compile(
    r"(?<![\w.])(?P<num>-?\d+(?:\.\d+)?|True|False|true|false)(?![\w.])|"
    r"(?P<q>[\"'`])(?P<str>[^\"'`\s]{1,60})(?P=q)"
)


def _apply_value(root: Path, planted: Planted) -> bool:
    """Change the literal that is the documented default: on the binding's line or just below
    it (a kingpin ``.Default("10000")`` under the flag's name), never another literal there
    (the variable's name, a number in the help text)."""
    file, line_no = planted.new.rsplit(":", 1)
    path = root / file
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    first = int(line_no) - 1
    for index in range(first, min(first + 4, len(lines))):
        for match in _LITERAL_RE.finditer(lines[index]):
            literal = match.group("num") or match.group("str")
            if not planted.documented or not agree(planted.documented, literal):
                continue
            if match.group("num"):
                replacement = _mutated(literal)
                if replacement is None:
                    continue
                start, end = match.span("num")
            else:
                replacement = literal + "-next"
                start, end = match.span("str")
            line = lines[index]
            lines[index] = line[:start] + replacement + line[end:]
            path.write_text("".join(lines), encoding="utf-8")
            _git(root, "commit", "-qam", f"Change the default of {planted.name}")
            return True
    return False


def _bare(name: str) -> str:
    """``command.Run()`` -> ``Run``, ``--dry-run`` -> ``dry-run``, ``tool serve`` -> ``serve``."""
    return re.split(r"\.|::|#|\s+", name.strip().lstrip("-").removesuffix("()"))[-1]


def _problems(findings: list[DriftFinding], level: str) -> list[DriftFinding]:
    return [f for f in findings if f.status in PROBLEMS and at_least(f, level)]


def _key(f: DriftFinding) -> tuple[str, int, str]:
    return (f.doc_file, f.doc_line, f.subject or "")


async def run_repo(source: Path, per_repo: int, level: str) -> dict[str, object]:
    base_findings, statements, workspace = await _check(source)
    seed = source.name
    renames = _rename_targets(source, statements, workspace, per_repo, seed)
    values = _value_targets(base_findings, per_repo, seed)
    definitions = _definition_targets(source, statements, workspace, per_repo, seed)
    work = Path(tempfile.mkdtemp(prefix=f"planted-{source.name}-"))
    tree = work / "repo"
    _git(source, "worktree", "add", "-q", "--detach", str(tree), "HEAD")
    try:
        planted = [p for p in renames if _apply_rename(tree, p)]
        planted += [p for p in values if _apply_value(tree, p)]
        planted += [p for p in definitions if _apply_definition(tree, p)]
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
                if p.kind in {"rename", "definition"} and _bare(f.suggestion or "").lower().replace(
                    "-", "_"
                ) == p.new.lower().replace("-", "_"):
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
    totals = {
        k: [0, 0, 0, 0, 0] for k in ("rename", "value", "definition")
    }  # n, caught, lines, hit, sugg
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
                f"{kind:10} planted={n:3} recall={caught / n:.2f} line_recall={hits / max(lines, 1):.2f}"
                + (f" suggestion={suggested / n:.2f}" if kind != "value" else "")
            )
    print(f"new false alarms: {alarms}")
    Path(args.out).expanduser().write_text(json.dumps(results, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
