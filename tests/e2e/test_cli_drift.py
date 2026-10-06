"""End-to-end tests for ``glowfin drift`` and ``glowfin check`` (fake models and LLM)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from glowfin import cli
from glowfin.cli import _common
from tests.e2e.conftest import make_state
from tests.e2e.test_drift_endpoint import _VERDICTS, CODE, README, index_drift_demo


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(root), *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A committed project whose docs misname a function and misstate a default."""
    root = tmp_path / "project"
    root.mkdir()
    (root / "README.md").write_text(README, encoding="utf-8")
    (root / "router.py").write_text(CODE, encoding="utf-8")
    _git(root, "init", "-q", ".")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "init")
    return root


def _drift(*args: str) -> Any:
    return CliRunner().invoke(cli.app, ["drift", *args])


def test_offline_json_is_clean_on_stdout(project: Path) -> None:
    result = _drift(str(project), "--no-llm", "--format", "json")
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    statuses = sorted((f["kind"], f["status"]) for f in report["findings"])
    assert statuses == [("reference", "stale"), ("value", "contradicted")]


def test_ci_fails_on_problems_and_baseline_accepts_them(project: Path, tmp_path: Path) -> None:
    failing = _drift(str(project), "--no-llm", "--ci", "--format", "github")
    assert failing.exit_code == 1
    assert failing.stdout.count("::warning file=README.md,line=") == 2
    assert "Documentation drift found." in failing.stderr

    baseline = tmp_path / "baseline.json"
    _drift(str(project), "--no-llm", "--format", "json", "--out", str(baseline))
    passing = _drift(str(project), "--no-llm", "--ci", "--baseline", str(baseline))
    assert passing.exit_code == 0, passing.output
    assert "No stale or contradicted documentation found." in passing.stdout


def test_sarif_file(project: Path, tmp_path: Path) -> None:
    out = tmp_path / "drift.sarif"
    result = _drift(str(project), "--no-llm", "--format", "sarif", "--out", str(out))
    assert result.exit_code == 0 and result.stdout == ""
    sarif = json.loads(out.read_text())
    assert len(sarif["runs"][0]["results"]) == 2


def test_several_outputs_from_one_run(project: Path, tmp_path: Path) -> None:
    sarif, summary, data = tmp_path / "d.sarif", tmp_path / "d.md", tmp_path / "d.json"
    result = _drift(
        str(project),
        "--no-llm",
        "--format",
        "github",
        "--out",
        str(sarif),
        "--out",
        str(summary),
        "--out",
        str(data),
    )
    assert result.exit_code == 0, result.output
    assert result.stdout.count("::warning ") == 2  # annotations still reach the runner
    assert json.loads(sarif.read_text())["version"] == "2.1.0"
    assert summary.read_text().startswith("# Documentation drift")
    assert len(json.loads(data.read_text())["findings"]) == 2


def test_changed_since_reports_only_what_the_change_caused(project: Path) -> None:
    unchanged = _drift(str(project), "--no-llm", "--ci", "--changed-since", "HEAD")
    assert unchanged.exit_code == 0, unchanged.output

    (project / "router.py").write_text(CODE.replace("timeout = 10", "timeout = 15"))
    changed = _drift(str(project), "--no-llm", "--format", "json", "--changed-since", "HEAD")
    report = json.loads(changed.stdout)
    assert [(f["kind"], f["status"]) for f in report["findings"]] == [("value", "contradicted")]

    bad_ref = _drift(str(project), "--no-llm", "--changed-since", "no-such-ref")
    assert bad_ref.exit_code == 1


def test_bad_format_is_rejected(project: Path) -> None:
    assert _drift(str(project), "--no-llm", "--format", "xml").exit_code == 2


@pytest.fixture
def indexed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, str]:
    state = make_state(tmp_path, _VERDICTS)
    repo_id = index_drift_demo(state, tmp_path)
    monkeypatch.setattr("glowfin.api.engine.build_state", lambda: state)
    monkeypatch.setattr(_common, "ensure_models", lambda: None)
    monkeypatch.setattr(_common, "preload_models", lambda: None)
    return state, repo_id


def test_drift_on_an_indexed_repo_uses_the_llm(indexed: tuple[Any, str]) -> None:
    _, repo_id = indexed
    result = _drift("--repo", repo_id, "--format", "json")
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    kinds = sorted(f["kind"] for f in report["findings"])
    assert kinds == ["claim", "reference", "value"]


def test_check_reports_a_stale_name(indexed: tuple[Any, str]) -> None:
    _, repo_id = indexed
    result = CliRunner().invoke(cli.app, ["check", "Call `handle_routes` first.", "-r", repo_id])
    assert result.exit_code == 1
    printed = " ".join(result.stdout.split())  # rich wraps long lines
    assert "Names something that doesn't exist in the code" in printed
    assert "Did you mean `handle_route`?" in printed


def test_check_a_supported_statement(indexed: tuple[Any, str]) -> None:
    _, repo_id = indexed
    result = CliRunner().invoke(
        cli.app, ["check", "handle_route strips slashes from the path.", "-r", repo_id]
    )
    assert result.exit_code == 0, result.output
    assert "Supported by the code" in result.stdout
