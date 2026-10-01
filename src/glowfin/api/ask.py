"""Question-answering endpoint: streams grounded answer tokens + citations over SSE.

Every question and answer is saved to a conversation (a new one unless ``conversation_id`` is
given), so history survives reloads and restarts. The stream opens with a ``conversation``
event carrying the conversation id.
"""

from __future__ import annotations

import json
import uuid
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, field_validator
from sse_starlette.sse import EventSourceResponse

from glowfin.api.deps import get_repo, get_state
from glowfin.api.engine import AppState, Focus, answer_events, sse
from glowfin.utils.logger import get_logger

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from glowfin.storage.metadata import Conversation, RepoRecord

logger = get_logger("api.ask")

router = APIRouter(prefix="/api/repos", tags=["ask"])


class FocusRequest(BaseModel):
    """Ask about the definition at this line (an editor's "explain this")."""

    file: str
    line: int


class AskRequest(BaseModel):
    query: str
    conversation_id: str | None = None
    focus: FocusRequest | None = None

    @field_validator("query")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query must not be empty")
        return value


@router.post("/{repo_id}/ask")
async def ask(
    req: AskRequest,
    repo: RepoRecord = Depends(get_repo),
    state: AppState = Depends(get_state),
) -> EventSourceResponse:
    """Answer a question about a repo, streaming token/citation/grounding/done events."""
    if repo.status != "ready":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Repo {repo.id!r} is not ready (status: {repo.status})",
        )
    conversation = _conversation_for(state, repo, req)
    history = _history(state, conversation.id)
    state.metadata.add_message(conversation.id, "user", req.query)
    focus = Focus(req.focus.file, req.focus.line) if req.focus else None
    return EventSourceResponse(_recorded(state, repo, conversation.id, req.query, history, focus))


def _history(state: AppState, conversation_id: str) -> list[tuple[str, str]]:
    """Earlier answered turns of the conversation as ``(question, answer)``, oldest first."""
    turns: list[tuple[str, str]] = []
    question: str | None = None
    for message in state.metadata.list_messages(conversation_id):
        if message.role == "user":
            question = message.content
        elif question is not None and message.content and not message.meta.get("error"):
            turns.append((question, message.content))
            question = None
    return turns


def _conversation_for(state: AppState, repo: RepoRecord, req: AskRequest) -> Conversation:
    """The conversation named in the request (it must belong to this repo), or a new one."""
    if req.conversation_id:
        conversation = state.metadata.get_conversation(req.conversation_id)
        if conversation is None or conversation.repo_id != repo.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
        return conversation
    title = " ".join(req.query.split())[:80]
    return state.metadata.create_conversation(str(uuid.uuid4()), repo.id, title)


async def _recorded(
    state: AppState,
    repo: RepoRecord,
    conversation_id: str,
    query: str,
    history: list[tuple[str, str]],
    focus: Focus | None = None,
) -> AsyncIterator[dict[str, str]]:
    """Stream the answer, then save it with its citations and grounding."""
    yield sse("conversation", {"id": conversation_id})
    text: list[str] = []
    meta: dict[str, Any] = {"citations": []}
    try:
        async for event in answer_events(state, repo, query, history=history, focus=focus):
            kind, data = event["event"], json.loads(event["data"])
            if kind == "token":
                text.append(data["text"])
            elif kind == "citation":
                meta["citations"].append(data)
            elif kind in ("grounding", "error", "usage", "notice"):
                meta[kind] = data
            yield event
    finally:
        # Also runs when the client disconnects mid-answer; mark what was cut short.
        if "grounding" not in meta and "error" not in meta:
            meta["incomplete"] = True
        state.metadata.add_message(conversation_id, "assistant", "".join(text).strip(), meta)
