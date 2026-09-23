"""Repository file walker.

:class:`GitWalker` traverses a checked-out repository and yields the source files that are
eligible for indexing, applying the :class:`~repolens.utils.ignore.IgnoreFilter` *before*
any file is read and detecting language by file extension. Files in
unsupported languages are skipped silently (their extension maps to ``None``).

In a git checkout, candidate files come from ``git ls-files`` (tracked plus untracked files that
aren't ignored), so ``.gitignore`` rules, nested ignore files and ``.git/info/exclude`` are all
honoured: build output and local scratch files never reach the index. Outside git, the walker
falls back to a filesystem walk. Minified or generated files (very long lines) are skipped.

``get_changed_files`` supports incremental re-indexing by diffing the working tree against a
previously indexed commit.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from git import InvalidGitRepositoryError, Repo

from repolens.utils.ignore import IgnoreFilter
from repolens.utils.logger import get_logger

logger = get_logger("ingestion.walker")

# File extension → tree-sitter language name. Extensions not listed are skipped.
EXTENSION_LANGUAGES: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".go": "go",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".rs": "rust",
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".hh": "cpp",
    ".hxx": "cpp",
    ".java": "java",
}

# Files larger than this are assumed to be generated/data blobs and skipped.
MAX_FILE_BYTES = 1_000_000
# A line this long only appears in minified bundles or generated data, never in source.
MAX_LINE_CHARS = 2_000


@dataclass(frozen=True)
class WalkedFile:
    """A single eligible file produced by the walker."""

    path: str  # repo-relative, POSIX
    language: str
    content: str


def detect_language(path: str | Path) -> str | None:
    """Return the tree-sitter language for ``path`` by extension, or ``None`` if unsupported."""
    return EXTENSION_LANGUAGES.get(Path(path).suffix.lower())


class GitWalker:
    """Yields eligible source files from a repository.

    Args:
        repo_path: Path to the repository root.
        ignore_filter: Filter applied to repo-relative paths before reading. If ``None``,
            the repo's ``.repolensignore`` (plus built-in defaults) is loaded.
        languages: Optional whitelist of language names to include. ``None`` means all
            supported languages.
    """

    def __init__(
        self,
        repo_path: str | Path,
        ignore_filter: IgnoreFilter | None = None,
        languages: set[str] | None = None,
    ) -> None:
        self.repo_path = Path(repo_path).expanduser().resolve()
        if not self.repo_path.is_dir():
            raise NotADirectoryError(f"Not a directory: {self.repo_path}")
        self.ignore = ignore_filter or IgnoreFilter.for_repo(self.repo_path)
        self.languages = languages

    def walk(self) -> Iterator[WalkedFile]:
        """Yield every eligible :class:`WalkedFile` under the repository root."""
        for abs_path in self._iter_candidate_paths():
            rel = abs_path.relative_to(self.repo_path).as_posix()
            if self.ignore.is_ignored(rel):
                continue
            language = detect_language(abs_path)
            if language is None or (self.languages and language not in self.languages):
                continue
            content = self._read(abs_path)
            if content is None:
                continue
            yield WalkedFile(path=rel, language=language, content=content)

    def _iter_candidate_paths(self) -> Iterator[Path]:
        """Yield candidate files: from git when possible, else by walking the filesystem."""
        yield from iter_repo_files(self.repo_path, self.ignore)

    def _read(self, abs_path: Path) -> str | None:
        """Read a UTF-8 text file, skipping oversized or binary files."""
        try:
            if abs_path.stat().st_size > MAX_FILE_BYTES:
                logger.debug("Skipping oversized file: %s", abs_path)
                return None
            data = abs_path.read_bytes()
        except OSError as exc:  # pragma: no cover - race/permission edge case
            logger.warning("Cannot read %s: %s", abs_path, exc)
            return None
        if b"\x00" in data:
            logger.debug("Skipping binary file: %s", abs_path)
            return None
        text = data.decode("utf-8", errors="replace")
        if any(len(line) > MAX_LINE_CHARS for line in text.splitlines()):
            logger.debug("Skipping minified/generated file: %s", abs_path)
            return None
        return text


def _git_files(root: Path) -> list[str] | None:
    """Tracked + untracked-but-not-ignored files under ``root``, or ``None`` outside git."""
    if not (root / ".git").exists():
        return None
    try:
        out = Repo(root).git.ls_files("--cached", "--others", "--exclude-standard", "-z")
    except Exception as exc:  # not a repo, git missing, corrupt index...
        logger.debug("git ls-files failed in %s (%s); walking the filesystem", root, exc)
        return None
    return sorted({p for p in out.split("\0") if p})


def iter_repo_files(root: Path, ignore: IgnoreFilter) -> Iterator[Path]:
    """Yield the repository's candidate files, skipping ignored paths and symlinks.

    Uses ``git ls-files`` in a git checkout (so ``.gitignore`` applies), otherwise walks the
    filesystem and prunes ignored directories early.
    """
    root = root.expanduser().resolve()
    listed = _git_files(root)
    if listed is not None:
        for rel in listed:
            path = root / rel
            if path.is_symlink() or not path.is_file():
                continue
            if any(ignore.is_ignored(parent + "/") for parent in _parents(rel)):
                continue
            yield path
        return

    stack: list[Path] = [root]
    while stack:
        current = stack.pop()
        try:
            entries = sorted(current.iterdir())
        except OSError as exc:  # pragma: no cover - permission/race edge case
            logger.warning("Cannot list %s: %s", current, exc)
            continue
        for entry in entries:
            rel = entry.relative_to(root).as_posix()
            if entry.is_symlink():
                continue
            if entry.is_dir():
                # Match directories with a trailing slash so dir-only rules apply.
                if not ignore.is_ignored(rel + "/"):
                    stack.append(entry)
            elif entry.is_file():
                yield entry


def _parents(rel: str) -> list[str]:
    """``"a/b/c.py"`` -> ``["a", "a/b"]``."""
    parts = rel.split("/")[:-1]
    return ["/".join(parts[: i + 1]) for i in range(len(parts))]


def get_changed_files(repo_path: str | Path, since_sha: str) -> list[str]:
    """Return repo-relative paths changed since ``since_sha`` (for incremental indexing).

    Includes both committed changes (``since_sha..HEAD``) and uncommitted working-tree
    changes. Deleted files are excluded since they no longer need parsing.
    """
    root = Path(repo_path).expanduser().resolve()
    try:
        repo = Repo(root)
    except InvalidGitRepositoryError as exc:
        raise InvalidGitRepositoryError(f"Not a git repository: {root}") from exc

    changed: set[str] = set()
    # Committed changes between the given commit and the current HEAD.
    for diff in repo.commit(since_sha).diff(repo.head.commit):
        if diff.change_type != "D" and diff.b_path:
            changed.add(diff.b_path)
    # Uncommitted (staged + unstaged) changes in the working tree.
    for diff in repo.index.diff(None) + repo.index.diff(repo.head.commit):
        if diff.change_type != "D" and diff.b_path:
            changed.add(diff.b_path)
    # Untracked files.
    changed.update(repo.untracked_files)

    return sorted(p for p in changed if detect_language(p) is not None)
