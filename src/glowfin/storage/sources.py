"""Where a repository's code lives, and removing everything Glowfin keeps for one.

A repository is indexed from a folder: the user's own checkout, a clone Glowfin made of a URL
(``<data_dir>/clones/<repo_id>``), or a snapshot of another version (see
:mod:`glowfin.storage.snapshots`). The web app and the CLI share these helpers so both add and
remove repositories the same way.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING

from glowfin.storage.paths import repo_dir
from glowfin.storage.snapshots import is_snapshot

if TYPE_CHECKING:
    from glowfin.storage.metadata import MetadataStore, RepoRecord


class CloneError(RuntimeError):
    """A repository URL could not be cloned (the message is user-facing)."""


def clone_dir(data_dir: str | Path, repo_id: str) -> Path:
    return Path(data_dir).expanduser() / "clones" / repo_id


def is_clone(source: str | Path, data_dir: str | Path) -> bool:
    """Whether ``source`` is a clone Glowfin made (and may delete), not the user's folder."""
    clones = (Path(data_dir).expanduser() / "clones").resolve()
    return Path(source).resolve().parent == clones


def repo_name_from_url(url: str) -> str:
    """``https://github.com/psf/requests.git`` -> ``requests``."""
    return url.rstrip("/").split("/")[-1].split(":")[-1].removesuffix(".git") or "repository"


def clone_repository(url: str, target: Path) -> None:
    """Clone ``url`` into ``target`` (the URL must already be checked as safe to clone)."""
    from git import GitError, Repo  # GitPython is only needed when cloning

    try:
        Repo.clone_from(url, target)
    except GitError as exc:
        shutil.rmtree(target, ignore_errors=True)
        raise CloneError(f"Clone failed: {exc}") from exc


def update_clone(source: Path) -> str | None:
    """Fast-forward a clone to its remote. Returns why it couldn't, or ``None`` on success."""
    from git import GitError, Repo

    try:
        Repo(source).remotes.origin.pull(ff_only=True)
    except (GitError, AttributeError, ValueError) as exc:
        return str(exc).strip().splitlines()[-1] if str(exc).strip() else type(exc).__name__
    return None


def git_root(path: Path) -> Path | None:
    """The top folder of the git checkout containing ``path``, if it is inside one."""
    for folder in (path, *path.parents):
        if (folder / ".git").exists():
            return folder
    return None


def remove_repo(metadata: MetadataStore, data_dir: str | Path, record: RepoRecord) -> None:
    """Forget a repository: its index, conversations and drift reports, plus any clone or
    snapshot Glowfin made. A folder of the user's own is never touched."""
    metadata.delete_repo(record.id)
    shutil.rmtree(repo_dir(data_dir, record.id), ignore_errors=True)
    shutil.rmtree(clone_dir(data_dir, record.id), ignore_errors=True)
    if is_snapshot(record.source, data_dir):
        shutil.rmtree(record.source, ignore_errors=True)
