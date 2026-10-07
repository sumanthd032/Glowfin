"""Reading a repository's code for the app: excerpts, file and definition search, suggested
questions and fact-checks.

``/file`` serves the lines around a citation for the side panel, with an "open in editor" link
and a permalink. Paths are confined to the repository's checkout. ``/suggestions`` turns the
repo map (the most central files and their most-used definitions) into starter questions
without any LLM call.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from glowfin.api.deps import get_repo, get_state
from glowfin.api.engine import AppState, LLMUnavailableError, check_statement
from glowfin.ingestion.walker import detect_language
from glowfin.retrieval.repomap import RepoMap
from glowfin.retrieval.router import is_test_path
from glowfin.storage.paths import repomap_path
from glowfin.utils.links import editor_url, forge_for, permalink

if TYPE_CHECKING:
    from glowfin.storage.metadata import RepoRecord

router = APIRouter(prefix="/api/repos", tags=["code"])

MAX_FILE_BYTES = 2_000_000
MAX_EXCERPT_LINES = 400


def resolve_in_repo(repo: RepoRecord, rel_path: str) -> Path:
    """The file ``rel_path`` inside the repository's checkout (404 for anything outside it)."""
    root = Path(repo.source).resolve()
    candidate = (root / rel_path).resolve()
    try:
        inside = candidate.relative_to(root)
    except ValueError:
        inside = None
    if inside is None or ".git" in inside.parts or not candidate.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No file {rel_path!r} in this repository")
    return candidate


def code_links(
    state: AppState, repo: RepoRecord, rel_path: str, start: int, end: int
) -> dict[str, str | None]:
    """``editor`` and ``permalink`` URLs for a span of a file (either may be ``None``)."""
    file = Path(repo.source) / rel_path
    forge = forge_for(str(Path(repo.source).resolve()))
    return {
        "editor": editor_url(state.config.ui.editor, file, start),
        "permalink": permalink(forge, repo.head_sha, rel_path, start, end)
        if forge and repo.head_sha
        else None,
    }


@router.get("/{repo_id}/file")
async def file_excerpt(
    path: str = Query(..., min_length=1, max_length=1000),
    start: int = Query(1, ge=1),
    end: int | None = Query(None, ge=1),
    context: int = Query(8, ge=0, le=200),
    repo: RepoRecord = Depends(get_repo),
    state: AppState = Depends(get_state),
) -> dict[str, Any]:
    """Lines ``start``-``end`` of a file with ``context`` lines around them."""
    file = resolve_in_repo(repo, path)
    if file.stat().st_size > MAX_FILE_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "The file is too large.")
    raw = await asyncio.to_thread(file.read_bytes)
    if b"\0" in raw[:8192]:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Binary file.")
    lines = raw.decode("utf-8", errors="replace").splitlines()
    total = len(lines)
    end = max(end or start, start)
    if start > max(total, 1):
        raise HTTPException(
            status.HTTP_416_RANGE_NOT_SATISFIABLE,
            f"Line {start} is past the end of {path} ({total} lines).",
        )
    end = min(end, total)
    first = max(1, start - context)
    last = min(total, end + context, first + MAX_EXCERPT_LINES - 1)
    return {
        "path": path,
        "language": detect_language(path) or "text",
        "start": start,
        "end": end,
        "first": first,
        "total_lines": total,
        "lines": lines[first - 1 : last],
        "links": code_links(state, repo, path, start, end),
    }


@router.get("/{repo_id}/files")
async def find_files(
    q: str = Query("", max_length=200),
    limit: int = Query(20, ge=1, le=100),
    repo: RepoRecord = Depends(get_repo),
    state: AppState = Depends(get_state),
) -> list[dict[str, Any]]:
    """Indexed files whose path contains every word of ``q`` (file names first)."""
    words = [w.lower() for w in q.split()]
    hits = []
    for record in state.metadata.list_files(repo.id):
        path = record.path.lower()
        if all(w in path for w in words):
            name_hit = bool(words) and all(w in path.rsplit("/", 1)[-1] for w in words)
            hits.append((not name_hit, len(record.path), record))
    hits.sort(key=lambda h: (h[0], h[1], h[2].path))
    return [{"path": r.path, "language": r.language} for *_, r in hits[:limit]]


@router.get("/{repo_id}/symbols")
async def find_symbols(
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(20, ge=1, le=100),
    repo: RepoRecord = Depends(get_repo),
    state: AppState = Depends(get_state),
) -> list[dict[str, Any]]:
    """Definitions whose name contains ``q`` (exact names first, then prefixes), to focus a
    question on one of them."""
    symbols = await asyncio.to_thread(state.symbol_table, repo.id)
    if symbols is None:
        return []
    wanted = q.strip().lower()
    hits = []
    for defs in symbols.by_file.values():
        for d in defs:
            name = d.name.lower()
            if wanted not in name and wanted not in d.qualified_name.lower():
                continue
            rank = 0 if name == wanted else 1 if name.startswith(wanted) else 2
            hits.append((rank, is_test_path(d.file), len(d.name), d.file, d.start, d))
    hits.sort(key=lambda h: h[:5])
    return [
        {
            "name": d.qualified_name,
            "kind": d.kind,
            "file": d.file,
            "start": d.start,
            "end": d.end,
            "signature": d.signature,
        }
        for *_, d in hits[:limit]
    ]


_SUGGEST_KINDS = {"class", "struct", "interface", "trait", "function", "method", "type"}


def suggestions_from_map(repo_map: RepoMap, limit: int = 3) -> list[dict[str, str]]:
    """Starter questions about the repo's most central definitions (no LLM)."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for entry in repo_map.files:
        if is_test_path(entry.path) or detect_language(entry.path, include_docs=False) is None:
            continue
        symbols = sorted(entry.symbols, key=lambda s: -s.references)
        for symbol in symbols:
            name = symbol.name.rsplit(".", 1)[-1]
            if (
                symbol.kind not in _SUGGEST_KINDS
                # Private, or inside something private (a helper nested in `_linked`).
                or any(part.startswith("_") for part in symbol.name.split("."))
                # A function nested in a function (methods are "method"): a local helper.
                or (symbol.kind == "function" and "." in symbol.name)
                or len(name) < 4
                or name.lower() in seen
                or symbol.references < 2
            ):
                continue
            seen.add(name.lower())
            question = (
                f"How does the `{symbol.name}` {symbol.kind} work?"
                if symbol.kind in {"class", "struct", "interface", "trait"}
                else f"What does `{symbol.name}` do, and where is it used?"
            )
            out.append(
                {
                    "title": question,
                    "detail": f"Used in {symbol.references} places · {entry.path}",
                    "prompt": question,
                }
            )
            break  # one per file, so the suggestions cover different parts of the code
        if len(out) >= limit:
            break
    return out


@router.get("/{repo_id}/suggestions")
async def suggestions(
    repo: RepoRecord = Depends(get_repo), state: AppState = Depends(get_state)
) -> list[dict[str, str]]:
    repo_map = await asyncio.to_thread(RepoMap.load, repomap_path(state.data_dir, repo.id))
    return suggestions_from_map(repo_map) if repo_map is not None else []


class CheckRequest(BaseModel):
    text: str = Field(min_length=3, max_length=2000)


@router.post("/{repo_id}/check")
async def check(
    req: CheckRequest,
    repo: RepoRecord = Depends(get_repo),
    state: AppState = Depends(get_state),
) -> dict[str, Any]:
    """Fact-check one statement against the code (the same checks as drift detection)."""
    if repo.status != "ready":
        raise HTTPException(status.HTTP_409_CONFLICT, "The repository is still being indexed.")
    try:
        finding = await check_statement(state, repo, req.text)
    except LLMUnavailableError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    data = finding.to_dict()
    if finding.code_file and finding.code_start:
        data["links"] = code_links(
            state, repo, finding.code_file, finding.code_start, finding.code_end or 0
        )
    return data
