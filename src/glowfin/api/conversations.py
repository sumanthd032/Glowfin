"""Saved conversations: list, read and delete a repository's question-and-answer history."""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends, HTTPException, status

from glowfin.api.deps import get_repo, get_state
from glowfin.api.engine import AppState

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
    repo: RepoRecord = Depends(get_repo), state: AppState = Depends(get_state)
) -> list[dict[str, Any]]:
    """Conversations about this repository, most recently active first."""
    return [asdict(c) for c in state.metadata.list_conversations(repo.id)]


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
