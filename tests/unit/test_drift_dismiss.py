"""Tests for dismissing drift findings from the repository and the command line."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from glowfin.cli import app


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(root), *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "old.md").write_text("# Guide\n")
    (root / "README.md").write_text("# Tool\n\nRead [the guide](docs/old.md).\n")
    _git(root, "init", "-q", ".")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "one")
    _git(root, "mv", "docs/old.md", "docs/new.md")
    _git(root, "commit", "-qm", "Move the guide")
    return root


def _report(root: Path, *extra: str) -> dict[str, object]:
    result = CliRunner().invoke(
        app, ["drift", str(root), "--no-llm", "--format", "json", *extra], catch_exceptions=False
    )
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)


def _link(report: dict[str, object]) -> dict[str, object]:
    findings = report["findings"]
    assert isinstance(findings, list)
    return next(f for f in findings if f["subject"] == "docs/old.md")


def test_a_finding_dismissed_in_the_repository_or_on_the_command_line(repo: Path) -> None:
    found = _link(_report(repo))
    assert not found["suppressed"]
    fid = str(found["fingerprint"])
    assert _link(_report(repo, "--dismiss", fid))["suppressed"]
    (repo / ".glowfin.toml").write_text(f'[drift.dismissed]\n"{fid}" = "Kept on purpose."\n')
    report = _report(repo)
    assert _link(report)["suppressed"]
    assert _link(report)["repo_dismissal"] == "Kept on purpose."
    counts = report["counts"]
    assert isinstance(counts, dict) and counts["suppressed"] == 1
    # --dismiss adds to what the repository dismissed; it doesn't replace it.
    assert _link(_report(repo, "--dismiss", "0123456789abcdef"))["suppressed"]
