"""Which documentation drift detection reads.

:func:`iter_doc_files` collects the documentation to check, with the same file discovery and
ignore rules as indexing. Documents that don't describe the code as it is today (changelogs,
codes of conduct, licences, GitHub issue and pull request templates) are skipped.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from glowfin.ingestion.walker import iter_repo_files
from glowfin.utils.ignore import IgnoreFilter
from glowfin.utils.logger import get_logger

logger = get_logger("drift.extractor")

DOC_EXTENSIONS = {".md", ".markdown", ".rst", ".txt"}
# Documents about history, process or legal terms rather than what the code does today.
_SKIP_DOC_PREFIXES = (
    "changelog",
    "changes",
    "history",
    "news",
    "release-notes",
    "code_of_conduct",
    "code-of-conduct",
    "license",
    "licence",
    "notice",
    "authors",
    "contributors",
)


def iter_doc_files(
    repo_path: str | Path, ignore_filter: IgnoreFilter | None = None
) -> Iterator[tuple[str, str]]:
    """Yield ``(relative_path, text)`` for each documentation file under ``repo_path``."""
    root = Path(repo_path).expanduser().resolve()
    ignore = ignore_filter or IgnoreFilter.for_repo(root)
    for path in iter_repo_files(root, ignore):
        rel = path.relative_to(root).as_posix()
        if path.suffix.lower() not in DOC_EXTENSIONS or ignore.is_ignored(rel):
            continue
        if not is_behaviour_doc(rel):
            continue
        yield rel, path.read_text(encoding="utf-8", errors="replace")


def is_behaviour_doc(rel_path: str) -> bool:
    """Whether a doc file can describe the code's behaviour (vs history, process, legal)."""
    if rel_path.startswith(".github/"):
        return False
    name = Path(rel_path).name.lower()
    return not name.startswith(_SKIP_DOC_PREFIXES)
