"""Unit tests for repository file discovery (git-aware) and the minified-file filter."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from repolens.drift.extractor import iter_doc_files
from repolens.ingestion.walker import GitWalker

_MINIFIED = "var a=1;" * 400  # one 3,200-character line, like a bundled JS asset


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    _write(tmp_path, ".gitignore", "build/\n*.secret.py\n")
    _write(tmp_path, "app/main.py", "def main():\n    return 1\n")
    _write(tmp_path, "app/new_module.py", "def fresh():\n    return 2\n")  # untracked
    _write(tmp_path, "build/out.py", "def generated():\n    return 3\n")  # gitignored
    _write(tmp_path, "app/keys.secret.py", "KEY = 'x'\n")  # gitignored by pattern
    _write(tmp_path, "static/assets/index-abc123.js", _MINIFIED)  # tracked but minified
    _write(tmp_path, "README.md", "# Demo\nThe main function returns 1.\n")
    _write(tmp_path, "CHANGELOG.md", "## 1.0\n- Added main.\n")
    _write(tmp_path, ".github/PULL_REQUEST_TEMPLATE.md", "## What changed?\n")
    git = ["git", "-C", str(tmp_path), "-c", "user.email=t@t", "-c", "user.name=t"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run(
        [
            *git,
            "add",
            ".gitignore",
            "app/main.py",
            "static",
            "README.md",
            "CHANGELOG.md",
            ".github",
        ],
        check=True,
    )
    subprocess.run([*git, "commit", "-q", "-m", "init"], check=True)
    return tmp_path


def test_walker_honours_gitignore_and_includes_untracked_files(git_repo: Path) -> None:
    paths = {f.path for f in GitWalker(git_repo).walk()}
    assert paths == {"app/main.py", "app/new_module.py"}


def test_walker_skips_minified_files_outside_git(tmp_path: Path) -> None:
    _write(tmp_path, "src/app.js", "function add(a, b) {\n  return a + b;\n}\n")
    _write(tmp_path, "src/vendor.bundle.js", _MINIFIED)
    paths = {f.path for f in GitWalker(tmp_path).walk()}
    assert paths == {"src/app.js"}


def test_doc_files_skip_changelog_and_github_templates(git_repo: Path) -> None:
    assert [rel for rel, _ in iter_doc_files(git_repo)] == ["README.md"]
