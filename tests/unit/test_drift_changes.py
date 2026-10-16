"""Tests for PR-scoped drift (``--changed-since``) and the LLM candidate filter."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from glowfin.drift.changes import PREVIOUS_RELEASE, ChangeError, changes_since
from glowfin.drift.findings import DriftFinding
from glowfin.drift.runner import needs_llm
from glowfin.drift.statements import Statement


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(root), *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "src" / "x.py").write_text("def old_name():\n    return 1\n")
    (tmp_path / "src" / "y.py").write_text("Y = 1\n")
    (tmp_path / "docs" / "a.md").write_text("Call `old_name()`.\n")
    _git(tmp_path, "init", "-q", ".")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    _git(tmp_path, "tag", "base")
    (tmp_path / "src" / "x.py").write_text("def new_name():\n    return 1\n")
    (tmp_path / "docs" / "b.md").write_text("New page.\n")  # untracked
    return tmp_path


def _finding(**kwargs: object) -> DriftFinding:
    values: dict[str, object] = {
        "claim": "c",
        "doc_file": "docs/a.md",
        "doc_line": 1,
        "status": "stale",
        "score": 1.0,
    }
    values.update(kwargs)
    return DriftFinding(**values)  # type: ignore[arg-type]


def test_changes_include_edits_new_files_and_removed_lines(repo: Path) -> None:
    change = changes_since(repo, "base")
    assert change.files == {"src/x.py", "docs/b.md"}
    assert "def old_name():" in change.removed
    assert "new_name" not in change.removed


def test_which_findings_the_change_caused(repo: Path) -> None:
    change = changes_since(repo, "base")
    assert change.caused(_finding(doc_file="docs/b.md"))
    assert change.caused(_finding(code_file="src/x.py", status="contradicted"))
    assert change.caused(_finding(kind="reference", subject="old_name"))
    assert not change.caused(_finding(kind="reference", subject="something_else"))
    assert not change.caused(_finding(code_file="src/y.py", status="contradicted"))


def test_unknown_ref_is_a_clear_error(repo: Path) -> None:
    with pytest.raises(ChangeError):
        changes_since(repo, "no-such-ref")


def test_previous_release_is_the_tag_before_head(repo: Path) -> None:
    with pytest.raises(ChangeError, match="No earlier release tag"):
        changes_since(repo, PREVIOUS_RELEASE)  # only HEAD's own commit has a tag
    _git(repo, "commit", "-qam", "rename")
    _git(repo, "tag", "v1.0.0")
    # Released at HEAD: compared with the release before it (base), not with itself.
    change = changes_since(repo, PREVIOUS_RELEASE)
    assert "src/x.py" in change.files and "def old_name():" in change.removed
    (repo / "src" / "y.py").write_text("Y = 2\n")
    _git(repo, "commit", "-qam", "after the release")
    # Not tagged yet: compared with the last release.
    assert changes_since(repo, PREVIOUS_RELEASE).files == {"src/y.py", "docs/b.md"}


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (Statement("README.md", 1, "Requests time out after 30 seconds."), True),
        (
            Statement("README.md", 1, "The `run()` function retries failed calls.", "", ("run()",)),
            True,
        ),
        (Statement("README.md", 1, 'The prefix is "app" in every case.'), True),
        (Statement("README.md", 1, "It is a friendly tool for everyone."), False),
        (Statement("README.md", 1, "Version 2."), False),
        (Statement("CONTRIBUTING.md", 1, "Reviews take 3 days on average."), False),
        (Statement("docs/coding_guidelines.md", 1, "The timeout is 30 seconds."), False),
        (
            Statement("site/community/contribution_guidelines/api.md", 1, "Timeouts are 30 s."),
            False,
        ),
        (Statement("docs/communityguide.md", 1, "The timeout is 30 seconds."), True),
        (Statement("README.md", 1, "tool serve --port 8000", block="bash"), False),
        (Statement("README.md", 1, "tool serve  # listens on port 8000", block="bash"), True),
        (Statement("README.md", 1, "[Docs](docs/index.md) · [API v2](docs/api.md)"), False),
        (Statement("README.md", 1, "See [the docs](docs/a.md): the timeout is 30 s."), True),
        (Statement("docs/a.md", 1, "## Contradicted claims (3)", block="markdown"), False),
    ],
)
def test_which_statements_go_to_the_llm(statement: Statement, expected: bool) -> None:
    assert needs_llm(statement) is expected
