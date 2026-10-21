"""Diagrams and code tours for the app.

``/diagram/calls`` and ``/diagram/modules`` draw from the symbol table (no LLM tokens) and
return nodes and edges for the app to lay out, plus the same diagram as Mermaid text.
``/tour`` streams a code tour over SSE: progress, then the tour with its CodeTour and Markdown
exports. ``/issue`` maps an issue (a GitHub link or its text) to the places to read and the
tests around them, with no LLM.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sse_starlette.sse import EventSourceResponse

from glowfin.api.deps import get_repo, get_state
from glowfin.api.engine import AppState
from glowfin.explore.diagrams import (
    AmbiguousTargetError,
    DiagramError,
    Node,
    call_flow,
    find_definition,
    module_map,
)
from glowfin.explore.tours import DEFAULT_STEPS, MAX_STEPS, tour_events
from glowfin.retrieval.repomap import RepoMap
from glowfin.storage.paths import repomap_path
from glowfin.utils.links import forge_for, permalink

if TYPE_CHECKING:
    from collections.abc import Callable

    from glowfin.storage.metadata import RepoRecord
    from glowfin.storage.symbols import SymbolTable

router = APIRouter(prefix="/api/repos", tags=["explore"])


async def _symbols(state: AppState, repo: RepoRecord) -> SymbolTable:
    table = await asyncio.to_thread(state.symbol_table, repo.id)
    if table is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "The repository has no index yet. Index it first."
        )
    return table


def node_links(repo: RepoRecord) -> Callable[[Node], str | None] | None:
    """Permalinks for diagram nodes, when the checkout has a known host and commit."""
    forge = forge_for(str(Path(repo.source).resolve()))
    if forge is None or not repo.head_sha:
        return None
    sha = repo.head_sha
    return lambda node: permalink(forge, sha, node.file, node.start, node.end)


@router.get("/{repo_id}/diagram/calls")
async def call_diagram(
    symbol: str | None = Query(None, max_length=300),
    file: str | None = Query(None, max_length=1000),
    line: int | None = Query(None, ge=1),
    depth: int = Query(2, ge=1, le=4),
    repo: RepoRecord = Depends(get_repo),
    state: AppState = Depends(get_state),
) -> dict[str, Any]:
    """What calls a definition and what it calls: name it by ``symbol`` or ``file`` + ``line``."""
    target = f"{file}:{line}" if file and line else symbol
    if not target or not target.strip():
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Give a symbol, or a file and a line."
        )
    table = await _symbols(state, repo)
    try:
        focus = find_definition(table, target)
    except AmbiguousTargetError as exc:
        places = ", ".join(f"{d.qualified_name} ({d.file}:{d.start})" for d in exc.candidates[:6])
        raise HTTPException(status.HTTP_409_CONFLICT, f"{exc} Candidates: {places}.") from exc
    except DiagramError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    diagram = await asyncio.to_thread(call_flow, table, focus, depth=depth)
    return diagram.to_dict(node_links(repo))


@router.get("/{repo_id}/diagram/modules")
async def module_diagram(
    path: str = Query("", max_length=1000),
    limit: int = Query(18, ge=2, le=60),
    repo: RepoRecord = Depends(get_repo),
    state: AppState = Depends(get_state),
) -> dict[str, Any]:
    """The most central files (under ``path``) and how they depend on each other."""
    table = await _symbols(state, repo)
    repo_map = await asyncio.to_thread(RepoMap.load, repomap_path(state.data_dir, repo.id))
    ranked = [f.path for f in repo_map.files] if repo_map else []
    try:
        diagram = await asyncio.to_thread(module_map, table, ranked, prefix=path, limit=limit)
    except DiagramError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return diagram.to_dict(node_links(repo))


class TourRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=500)
    steps: int = Field(DEFAULT_STEPS, ge=2, le=MAX_STEPS)
    # Ask the LLM again even when the same tour was written before.
    fresh: bool = False

    @field_validator("topic")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("topic must not be empty")
        return value.strip()


@router.post("/{repo_id}/tour")
async def tour(
    req: TourRequest,
    repo: RepoRecord = Depends(get_repo),
    state: AppState = Depends(get_state),
) -> EventSourceResponse:
    """A code tour of ``topic``: ``status`` events, then ``tour`` (or ``error``)."""
    if repo.status != "ready":
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Repo {repo.id!r} is not ready (status: {repo.status})"
        )
    return EventSourceResponse(
        tour_events(state, repo, req.topic, steps=req.steps, fresh=req.fresh)
    )


class IssueRequest(BaseModel):
    # A GitHub issue or pull request link, or the issue's text (title on the first line).
    issue: str = Field(min_length=1, max_length=60_000)
    steps: int = Field(6, ge=1, le=12)

    @field_validator("issue")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("issue must not be empty")
        return value.strip()


@router.post("/{repo_id}/issue")
async def locate_issue(
    req: IssueRequest,
    repo: RepoRecord = Depends(get_repo),
    state: AppState = Depends(get_state),
) -> dict[str, Any]:
    """Where an issue lives in the code: the places in reading order, each with why it was
    chosen, the tests that call them, and test files named after their files."""
    from glowfin.api.engine import index_problem
    from glowfin.explore.issues import (
        IssueFetchError,
        fetch_issue,
        is_issue_url,
        issue_from_text,
        issue_markdown,
        issue_payload,
        locate,
    )

    if repo.status != "ready":
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Repo {repo.id!r} is not ready (status: {repo.status})"
        )
    problem = index_problem(state, repo)
    if problem:
        raise HTTPException(status.HTTP_409_CONFLICT, problem)
    if is_issue_url(req.issue):
        try:
            issue = await asyncio.to_thread(fetch_issue, req.issue)
        except IssueFetchError as exc:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    else:
        issue = issue_from_text(req.issue)
    result = await locate(state, repo, issue, steps=req.steps)
    data = await asyncio.to_thread(issue_payload, state, repo, result)
    return {**data, "markdown": issue_markdown(data)}
