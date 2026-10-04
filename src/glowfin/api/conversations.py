"""Saved conversations: list, search, read, rename, export and delete a repository's
question-and-answer history, and record feedback on answers."""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from glowfin.api.deps import get_repo, get_state
from glowfin.api.engine import AppState
from glowfin.generation.export import conversation_markdown
from glowfin.utils.links import forge_for

if TYPE_CHECKING:
    from glowfin.storage.metadata import Conversation, RepoRecord

router = APIRouter(prefix="/api/repos", tags=["conversations"])


def _owned(state: AppState, repo: RepoRecord, conversation_id: str) -> Conversation:
    conversation = state.metadata.get_conversation(conversation_id)
    if conversation is None or conversation.repo_id != repo.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return conversation


@router.get("/{repo_id}/conversations")
async def list_conversations(
    q: str = Query("", max_length=200),
    repo: RepoRecord = Depends(get_repo),
    state: AppState = Depends(get_state),
) -> list[dict[str, Any]]:
    """Conversations about this repository, most recently active first; ``q`` searches their
    titles and messages."""
    found = (
        state.metadata.search_conversations(repo.id, q.strip())
        if q.strip()
        else state.metadata.list_conversations(repo.id)
    )
    return [asdict(c) for c in found]


@router.get("/{repo_id}/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: str,
    repo: RepoRecord = Depends(get_repo),
    state: AppState = Depends(get_state),
) -> dict[str, Any]:
    """One conversation with all its messages (answers carry citations and grounding)."""
    conversation = _owned(state, repo, conversation_id)
    messages = [asdict(m) for m in state.metadata.list_messages(conversation.id)]
    return {**asdict(conversation), "messages": messages}


class RenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)


@router.patch("/{repo_id}/conversations/{conversation_id}")
async def rename_conversation(
    conversation_id: str,
    req: RenameRequest,
    repo: RepoRecord = Depends(get_repo),
    state: AppState = Depends(get_state),
) -> dict[str, Any]:
    _owned(state, repo, conversation_id)
    state.metadata.rename_conversation(conversation_id, " ".join(req.title.split()))
    return asdict(_owned(state, repo, conversation_id))


@router.get("/{repo_id}/conversations/{conversation_id}/export", response_class=PlainTextResponse)
async def export_conversation(
    conversation_id: str,
    repo: RepoRecord = Depends(get_repo),
    state: AppState = Depends(get_state),
) -> PlainTextResponse:
    """The conversation as Markdown, citations linked to the indexed commit on the forge."""
    conversation = _owned(state, repo, conversation_id)
    messages = state.metadata.list_messages(conversation.id)
    forge = forge_for(str(Path(repo.source).resolve()))
    text = conversation_markdown(repo, conversation, messages, forge)
    return PlainTextResponse(text, media_type="text/markdown; charset=utf-8")


class FeedbackRequest(BaseModel):
    # None clears earlier feedback.
    rating: Literal["up", "down"] | None
    note: str | None = Field(default=None, max_length=2000)


@router.post("/{repo_id}/conversations/{conversation_id}/messages/{message_id}/feedback")
async def answer_feedback(
    conversation_id: str,
    message_id: int,
    req: FeedbackRequest,
    repo: RepoRecord = Depends(get_repo),
    state: AppState = Depends(get_state),
) -> dict[str, Any]:
    """Rate an answer. Ratings stay on this machine, as a personal record of what worked."""
    _owned(state, repo, conversation_id)
    message = state.metadata.get_message(message_id)
    if message is None or message.conversation_id != conversation_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    if message.role != "assistant":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only answers can be rated")
    feedback = (
        {"rating": req.rating, "note": req.note, "at": datetime.now(UTC).isoformat()}
        if req.rating
        else None
    )
    updated = state.metadata.update_message_meta(message_id, {"feedback": feedback})
    assert updated is not None
    return asdict(updated)


@router.delete(
    "/{repo_id}/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
)
async def delete_conversation(
    conversation_id: str,
    repo: RepoRecord = Depends(get_repo),
    state: AppState = Depends(get_state),
) -> None:
    _owned(state, repo, conversation_id)
    state.metadata.delete_conversation(conversation_id)
