"""Documentation claim extraction.

Drift detection compares what the docs *say* against what the code *does*. The first step is
turning prose into discrete, checkable assertions: :class:`ClaimExtractor` asks the LLM to pull
factual, verifiable claims about behaviour ("the default timeout is 30s", "returns nil on error")
out of each documentation file, each tagged with its source location. :func:`iter_doc_files`
collects the documentation to scan, applying the same file discovery and ignore rules as code
indexing. Documents that don't describe the code's current behaviour (changelogs, codes of
conduct, licences, GitHub issue/PR templates) are skipped.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from repolens.ingestion.walker import iter_repo_files
from repolens.utils.ignore import IgnoreFilter
from repolens.utils.logger import get_logger

if TYPE_CHECKING:
    from repolens.generation.llm.base import BaseLLMClient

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
    "contributing",
)
# Claims per document scale with its length, so long docs are covered end to end.
MIN_CLAIMS_PER_DOC = 8
MAX_CLAIMS_PER_DOC = 30
LINES_PER_EXTRA_CLAIM = 20


def claim_budget(text: str) -> int:
    """How many claims to extract from a document of this length."""
    lines = len(text.splitlines())
    return max(MIN_CLAIMS_PER_DOC, min(MAX_CLAIMS_PER_DOC, lines // LINES_PER_EXTRA_CLAIM))


_SYSTEM = """\
You extract checkable claims about a project's code from its documentation.

A claim is one self-contained statement about what the code does that someone could confirm or \
refute by reading the source: default values, configuration keys, CLI commands and flags, API \
endpoints and event names, return values, error handling, limits, supported languages or \
backends, and where data is stored.

Do NOT extract: installation or setup steps, contributor workflow (commits, pull requests, \
reviews, CI, pre-commit), statements about third-party tools or services, marketing language, \
plans, version history, or examples that only illustrate usage.

Write each claim as a standalone sentence that names the specific thing it is about (no "it" or \
"this"). Cover the whole document, not just its opening sections, and prefer the most specific \
claims.

Respond ONLY with a JSON array of objects {"claim": str, "line": int}, where line is the \
1-based line number in the document where the claim appears. Return [] if there are none."""
_USER = (
    "Document: {name}\n\n{numbered}\n\nExtract at most {limit} checkable claims as a JSON array:"
)


@dataclass(frozen=True)
class DocClaim:
    """A single factual claim extracted from documentation."""

    claim: str
    doc_file: str
    doc_line: int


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


def _number_lines(text: str) -> str:
    return "\n".join(f"{i}: {line}" for i, line in enumerate(text.splitlines(), start=1))


def _parse_claims(raw: str) -> list[dict[str, object]]:
    """Pull the first JSON array out of an LLM response, tolerating surrounding prose/fences."""
    match = re.search(r"\[.*\]", raw, re.DOTALL)
    if not match:
        return []
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        logger.warning("Could not parse claim JSON from LLM response")
        return []
    return [item for item in data if isinstance(item, dict) and "claim" in item]


class ClaimExtractor:
    """Extracts :class:`DocClaim` objects from documentation using an LLM."""

    def __init__(self, llm_client: BaseLLMClient) -> None:
        self.llm = llm_client

    async def extract(self, doc_file: str, text: str) -> list[DocClaim]:
        """Extract claims from one document's ``text``."""
        if not text.strip():
            return []
        limit = claim_budget(text)
        user = _USER.format(name=doc_file, numbered=_number_lines(text), limit=limit)
        raw = await self.llm.complete([{"role": "user", "content": user}], _SYSTEM)
        claims: list[DocClaim] = []
        line_count = len(text.splitlines())
        for item in _parse_claims(raw)[:limit]:
            claim_text = str(item["claim"]).strip()
            if not claim_text:
                continue
            line = item.get("line", 1)
            doc_line = int(line) if isinstance(line, int) else 1
            doc_line = max(1, min(doc_line, line_count or 1))
            claims.append(DocClaim(claim=claim_text, doc_file=doc_file, doc_line=doc_line))
        return claims

    async def extract_repo(
        self, repo_path: str | Path, ignore_filter: IgnoreFilter | None = None
    ) -> list[DocClaim]:
        """Extract claims from every documentation file in the repository."""
        claims: list[DocClaim] = []
        for rel_path, text in iter_doc_files(repo_path, ignore_filter):
            claims.extend(await self.extract(rel_path, text))
        logger.info("Extracted %d claims from documentation", len(claims))
        return claims
