"""Snapshots of a repository at a git ref, for asking about another version.

``glowfin index <path> --ref v0.1.2`` indexes the code as it was at that tag (or branch, or
commit) rather than the working tree. The ref is checked out into a *shared clone* under the
data directory: it borrows the original repository's objects instead of copying them, so it
costs only the checked-out files, and it leaves the user's repository untouched. The snapshot is
then indexed like any other repository, so answers cite its files and the citation validator
checks them against exactly that version.

The snapshot's location is derived from the repository and the resolved commit, so indexing the
same version again reuses it (and its index).
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from git import GitCommandError, InvalidGitRepositoryError, NoSuchPathError, Repo

from glowfin.storage.paths import data_root
from glowfin.utils.files import remove_tree

_SLUG_RE = re.compile(r"[^A-Za-z0-9._-]+")


class SnapshotError(ValueError):
    """The ref can't be resolved or checked out (message is user-facing)."""


def snapshots_dir(data_dir: str | Path) -> Path:
    return data_root(data_dir) / "snapshots"


def checkout_ref(repo_path: str | Path, ref: str, data_dir: str | Path) -> tuple[Path, str]:
    """Check ``ref`` of the repository at ``repo_path`` out under the data directory.

    Returns the snapshot's path and the full commit sha it is at.
    """
    root = Path(repo_path).expanduser().resolve()
    try:
        repo = Repo(root)
    except (InvalidGitRepositoryError, NoSuchPathError) as exc:
        raise SnapshotError(f"{root} is not a git repository, so it has no versions") from exc
    with repo:  # closed at once, so Windows can delete the folders later
        try:
            sha = repo.commit(ref).hexsha
        except Exception as exc:  # BadName, BadObject, ValueError: an unknown or ambiguous ref
            raise SnapshotError(f"{ref!r} is not a commit, tag or branch of {root}") from exc

    key = hashlib.sha256(f"{root}\n{sha}".encode()).hexdigest()[:12]
    target = (
        snapshots_dir(data_dir) / f"{_SLUG_RE.sub('-', root.name)}-{_SLUG_RE.sub('-', ref)}-{key}"
    )
    if (target / ".git").exists():
        return target, sha
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with Repo.clone_from(
            str(root), str(target), shared=True, no_checkout=True, quiet=True
        ) as snapshot:
            snapshot.git.checkout(sha, detach=True, quiet=True)
    except GitCommandError as exc:
        remove_tree(target)
        raise SnapshotError(f"Could not check out {ref!r}: {exc.stderr.strip() or exc}") from exc
    return target, sha


def is_snapshot(path: str | Path, data_dir: str | Path) -> bool:
    """Whether ``path`` is a snapshot Glowfin created (and may delete with its repo)."""
    try:
        return Path(path).resolve().is_relative_to(snapshots_dir(data_dir).resolve())
    except OSError:
        return False
