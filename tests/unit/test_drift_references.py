"""Tests for the zero-token reference check (names, flags, env vars, paths that are gone)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from glowfin.drift.facts import ProjectFacts
from glowfin.drift.references import check_references
from glowfin.drift.statements import read_statements

PYPROJECT = '[project]\nname = "tool"\n\n[project.scripts]\ntool = "pkg.cli:main"\n'

OLD_CLI = """\
import os


def serve(argv):
    if "--verbose" in argv:
        return os.environ.get("TOOL_CACHE")
    return os.environ.get("TOOL_HOME")


def old_helper():
    return 1
"""

NEW_CLI = """\
import os


def serve(argv):
    if "--verbose" in argv:
        return None
    return os.environ.get("TOOL_HOME")


def parse(argv):
    if argv[:1] == ["status"]:
        return []
    return argv
"""


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(root), *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture(scope="module")
def facts(tmp_path_factory: pytest.TempPathFactory) -> ProjectFacts:
    """A repository whose history renamed a script and removed a function and a variable."""
    root = tmp_path_factory.mktemp("project")
    (root / "pkg").mkdir()
    (root / "scripts").mkdir()
    (root / "pyproject.toml").write_text(PYPROJECT)
    (root / "pkg" / "cli.py").write_text(OLD_CLI)
    (root / "scripts" / "run.sh").write_text("echo one\necho two\necho three\n")
    _git(root, "init", "-q", ".")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "one")
    (root / "pkg" / "cli.py").write_text(NEW_CLI)
    _git(root, "mv", "scripts/run.sh", "scripts/start.sh")
    _git(root, "commit", "-qam", "two")
    return ProjectFacts.build(root)


def _stale(
    facts: ProjectFacts, line: str, block: bool = False
) -> list[tuple[str, str, str | None]]:
    text = f"```bash\n{line}\n```\n" if block else line + "\n"
    found = check_references(read_statements("README.md", text), facts, {"serve", "parse"})
    return [(r.kind, r.name, r.suggestion) for r in found]


def test_facts_from_the_working_tree(facts: ProjectFacts) -> None:
    assert facts.scripts == {"tool"}
    assert "--verbose" in facts.flags
    assert "TOOL_HOME" in facts.env_vars and "TOOL_CACHE" not in facts.env_vars
    assert facts.path_exists("scripts/start.sh") and facts.path_exists("scripts")
    assert facts.identifier_exists("parse") and not facts.identifier_exists("old_helper")


def test_existing_names_are_fine(facts: ProjectFacts) -> None:
    assert _stale(facts, "Run `tool serve --verbose` with `TOOL_HOME` set.") == []
    assert _stale(facts, "tool serve --verbose", block=True) == []
    assert _stale(facts, "See `scripts/start.sh` and `parse()`.") == []


def test_misspelt_subcommand_and_flag_get_suggestions(facts: ProjectFacts) -> None:
    assert _stale(facts, "Run `tool serv`.") == [("subcommand", "serv", "serve")]
    assert _stale(facts, "Pass `--verbos`.") == [("flag", "--verbos", "--verbose")]
    # A command a dispatcher matches as a string, not a function of its own.
    assert _stale(facts, "Run `tool status` or `tool staus`.") == [
        ("subcommand", "staus", "status")
    ]


def test_removed_names_from_history_are_stale(facts: ProjectFacts) -> None:
    assert _stale(facts, "Call `old_helper()`.") == [("identifier", "old_helper", None)]
    (env,) = _stale(facts, "Set `TOOL_CACHE`.")
    assert env[:2] == ("env", "TOOL_CACHE")


def test_renamed_file_suggests_the_new_path(facts: ProjectFacts) -> None:
    assert facts.renamed_to("scripts/run.sh") == "scripts/start.sh"
    assert _stale(facts, "Run `scripts/run.sh`.") == [
        ("path", "scripts/run.sh", "scripts/start.sh")
    ]


def test_placeholders_and_other_projects_names_are_left_alone(facts: ProjectFacts) -> None:
    assert _stale(facts, "Edit `src/example.py`.") == []
    assert _stale(facts, "Call `made_up_thing()`.") == []
    assert _stale(facts, "Pass `--quiet`.") == []
    assert _stale(facts, "Set `OTHER_VAR`.") == []
    assert _stale(facts, "Open `https://example.com/a_b.py`.") == []


def test_reason_reads_well(facts: ProjectFacts) -> None:
    statements = read_statements("README.md", "Run `tool serv`.\n")
    (ref,) = check_references(statements, facts, {"serve"})
    assert ref.reason == "The command `serv` doesn't exist in the code. Did you mean `serve`?"
