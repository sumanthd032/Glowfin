"""Repository management endpoints: add, list, get, delete, and indexing progress (SSE)."""

from __future__ import annotations

import asyncio
import shutil
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, model_validator
from sse_starlette.sse import EventSourceResponse

from glowfin.api.deps import get_repo, get_state
from glowfin.api.engine import AppState, sse
from glowfin.api.security import is_safe_clone_url
from glowfin.storage.paths import repo_dir
from glowfin.storage.pipeline import IndexProgress
from glowfin.storage.snapshots import SnapshotError, checkout_ref, is_snapshot
from glowfin.utils.links import forge_for

if TYPE_CHECKING:
    from glowfin.storage.metadata import RepoRecord

router = APIRouter(prefix="/api/repos", tags=["repos"])

_TERMINAL = {"done", "error"}


class AddRepoRequest(BaseModel):
    """Request body for adding a repository (a local path or a clone URL)."""

    name: str | None = None
    path: str | None = None
    url: str | None = None
    # A tag, branch or commit of the local `path` to index instead of its working tree.
    ref: str | None = None

    @model_validator(mode="after")
    def _require_source(self) -> AddRepoRequest:
        if not self.path and not self.url:
            raise ValueError("either 'path' or 'url' is required")
        return self


def repo_dict(state: AppState, record: RepoRecord) -> dict[str, Any]:
    """A repo as the API returns it: its record, where it is hosted, and indexing progress."""
    data = asdict(record)
    forge = forge_for(str(Path(record.source).resolve())) if record.source else None
    data["web_url"] = forge.web_url if forge else None
    data["forge"] = forge.kind if forge else None
    busy = record.status in ("pending", "indexing")
    data["progress"] = state.index_progress.get(record.id) if busy else None
    return data


def _clone_dir(state: AppState, repo_id: str) -> Path:
    return Path(state.data_dir) / "clones" / repo_id


async def _resolve_source(state: AppState, req: AddRepoRequest, repo_id: str) -> tuple[str, str]:
    """Return ``(source_path, name)`` for the request, cloning a URL if needed."""
    if req.path:
        root = Path(req.path).expanduser().resolve()
        if not root.is_dir():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Not a directory: {root}")
        if req.ref:
            try:
                snapshot, _ = await asyncio.to_thread(checkout_ref, root, req.ref, state.data_dir)
            except SnapshotError as exc:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
            return str(snapshot), req.name or f"{root.name}@{req.ref}"
        return str(root), req.name or root.name

    from git import GitError, Repo  # local import: only needed for URL clones

    assert req.url is not None  # guaranteed by AddRepoRequest validator
    if not is_safe_clone_url(req.url):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Only https://, ssh:// and git@host:path URLs can be cloned.",
        )
    target = _clone_dir(state, repo_id)
    try:
        await asyncio.to_thread(Repo.clone_from, req.url, target)
    except GitError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Clone failed: {exc}") from exc
    name = req.name or req.url.rstrip("/").split("/")[-1].removesuffix(".git")
    return str(target), name


async def _run_index(state: AppState, repo_id: str, source: str, name: str) -> None:
    """Background task: run the indexing pipeline, publishing progress to the repo's queue."""
    queue = state.index_queues.setdefault(repo_id, asyncio.Queue())
    loop = asyncio.get_running_loop()

    def on_progress(event: IndexProgress) -> None:
        data = asdict(event)
        state.index_progress[repo_id] = data
        loop.call_soon_threadsafe(queue.put_nowait, data)

    try:
        await asyncio.to_thread(state.pipeline.index, source, repo_id, name, on_progress)
        await queue.put({"stage": "done", "message": "Indexing complete"})
    except Exception as exc:  # noqa: BLE001 - already logged + marked errored by pipeline.index()
        await queue.put({"stage": "error", "message": str(exc)})
    finally:
        state.index_progress.pop(repo_id, None)


@router.post("", status_code=status.HTTP_201_CREATED)
async def add_repo(req: AddRepoRequest, state: AppState = Depends(get_state)) -> dict[str, Any]:
    """Register a repo and kick off background indexing.

    Adding a local path that is already registered re-indexes that repo in place (same id, so
    its conversations and drift history are kept) rather than creating a duplicate.
    """
    repo_id = str(uuid.uuid4())
    source, name = await _resolve_source(state, req, repo_id)
    existing = state.metadata.find_repo_by_source(source) if req.path else None
    if existing is not None:
        repo_id, name = existing.id, req.name or existing.name
    record = state.metadata.upsert_repo(repo_id, name, source, status="pending")
    state.index_queues[repo_id] = asyncio.Queue()
    asyncio.create_task(_run_index(state, repo_id, source, name))  # noqa: RUF006
    return repo_dict(state, record)


@router.get("")
async def list_repos(state: AppState = Depends(get_state)) -> list[dict[str, Any]]:
    return [repo_dict(state, r) for r in state.metadata.list_repos()]


@router.get("/{repo_id}")
async def get_repo_details(
    repo: RepoRecord = Depends(get_repo), state: AppState = Depends(get_state)
) -> dict[str, Any]:
    return repo_dict(state, repo)


@router.post("/{repo_id}/reindex", status_code=status.HTTP_202_ACCEPTED)
async def reindex_repo(
    repo: RepoRecord = Depends(get_repo), state: AppState = Depends(get_state)
) -> dict[str, Any]:
    """Index the repository again (only files that changed are re-read)."""
    if repo.status in ("pending", "indexing"):
        raise HTTPException(status.HTTP_409_CONFLICT, "The repository is already being indexed")
    if not Path(repo.source).is_dir():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{repo.source} no longer exists")
    record = state.metadata.upsert_repo(repo.id, repo.name, repo.source, status="pending")
    state.index_queues[repo.id] = asyncio.Queue()
    asyncio.create_task(_run_index(state, repo.id, repo.source, repo.name))  # noqa: RUF006
    return repo_dict(state, record)


@router.delete("/{repo_id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
async def delete_repo(
    repo: RepoRecord = Depends(get_repo), state: AppState = Depends(get_state)
) -> None:
    state.metadata.delete_repo(repo.id)
    state.index_queues.pop(repo.id, None)
    shutil.rmtree(repo_dir(state.data_dir, repo.id), ignore_errors=True)
    shutil.rmtree(_clone_dir(state, repo.id), ignore_errors=True)
    if is_snapshot(repo.source, state.data_dir):
        shutil.rmtree(repo.source, ignore_errors=True)


@router.get("/{repo_id}/index")
async def index_progress(
    repo: RepoRecord = Depends(get_repo), state: AppState = Depends(get_state)
) -> EventSourceResponse:
    """Stream indexing progress for a repo as SSE events."""
    # If indexing already settled, report the terminal state once instead of blocking.
    if repo.status in {"ready", "error"} and repo.id not in state.index_queues:
        stage = "error" if repo.status == "error" else "done"
        message = repo.error or "Indexing complete"

        async def settled() -> Any:
            yield sse(stage, {"stage": stage, "message": message})

        return EventSourceResponse(settled())

    queue = state.index_queues.setdefault(repo.id, asyncio.Queue())

    async def stream() -> Any:
        while True:
            event = await queue.get()
            stage = event.get("stage", "progress")
            yield sse(stage if stage in _TERMINAL else "progress", event)
            if stage in _TERMINAL:
                break

    return EventSourceResponse(stream())
