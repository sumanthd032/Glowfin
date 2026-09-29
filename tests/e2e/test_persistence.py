"""Conversations and drift reports are saved, and survive a server restart."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from glowfin.models import embedder_fingerprint
from glowfin.server import create_app
from glowfin.storage.metadata import INDEX_FORMAT_VERSION
from tests.e2e.conftest import collect_sse, index_demo, make_state

_GROUNDED = "The handle_route function dispatches to resolve [router.py:1-2]."
_CLAIMS = json.dumps([{"claim": "handle_route returns resolve of the path", "line": 3}])


def client_for(app: object) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")


async def test_questions_and_answers_are_saved_to_a_conversation(tmp_path: Path) -> None:
    state = make_state(tmp_path, _GROUNDED)
    repo_id = index_demo(state, tmp_path)
    async with client_for(create_app(state=state)) as client:
        first = await collect_sse(
            client, "POST", f"/api/repos/{repo_id}/ask", json={"query": "how does routing work"}
        )
        assert first[0][0] == "conversation"
        conversation_id = first[0][1]["id"]

        follow_up = await collect_sse(
            client,
            "POST",
            f"/api/repos/{repo_id}/ask",
            json={"query": "and what does resolve do?", "conversation_id": conversation_id},
        )
        assert follow_up[0] == ("conversation", {"id": conversation_id})

        listed = (await client.get(f"/api/repos/{repo_id}/conversations")).json()
        assert [c["id"] for c in listed] == [conversation_id]
        assert listed[0]["title"] == "how does routing work"

        detail = (await client.get(f"/api/repos/{repo_id}/conversations/{conversation_id}")).json()
        roles = [m["role"] for m in detail["messages"]]
        assert roles == ["user", "assistant", "user", "assistant"]
        answer = detail["messages"][1]
        assert "handle_route" in answer["content"]
        assert answer["meta"]["citations"][0]["file"] == "router.py"
        assert "score" in answer["meta"]["grounding"]

        deleted = await client.delete(f"/api/repos/{repo_id}/conversations/{conversation_id}")
        assert deleted.status_code == 204
        assert (await client.get(f"/api/repos/{repo_id}/conversations")).json() == []


async def test_unknown_or_foreign_conversation_is_404(tmp_path: Path) -> None:
    state = make_state(tmp_path, _GROUNDED)
    repo_id = index_demo(state, tmp_path)
    other = state.metadata.upsert_repo("other", "other", str(tmp_path), status="ready")
    foreign = state.metadata.create_conversation("c-other", other.id, "elsewhere")
    async with client_for(create_app(state=state)) as client:
        for conversation_id in ("missing", foreign.id):
            resp = await client.post(
                f"/api/repos/{repo_id}/ask",
                json={"query": "hi", "conversation_id": conversation_id},
            )
            assert resp.status_code == 404
            got = await client.get(f"/api/repos/{repo_id}/conversations/{conversation_id}")
            assert got.status_code == 404


async def test_drift_report_survives_restart(tmp_path: Path) -> None:
    state = make_state(tmp_path, _CLAIMS)
    repo_id = index_demo(state, tmp_path)
    async with client_for(create_app(state=state)) as client:
        assert (await client.post(f"/api/repos/{repo_id}/drift")).status_code == 200

    restarted = make_state(tmp_path, _CLAIMS)  # same data dir, fresh process state
    async with client_for(create_app(state=restarted)) as client:
        latest = await client.get(f"/api/repos/{repo_id}/drift/latest")
    assert latest.status_code == 200
    assert latest.json()["findings"]


async def test_index_records_format_and_embedder(tmp_path: Path) -> None:
    state = make_state(tmp_path, _GROUNDED)
    repo_id = index_demo(state, tmp_path)
    record = state.metadata.get_repo(repo_id)
    assert record is not None
    assert record.index_version == INDEX_FORMAT_VERSION
    assert record.embedder == embedder_fingerprint(state.config.index.embedding_model)


def test_reindexing_a_path_rebuilds_the_same_repo(tmp_path: Path) -> None:
    from glowfin.storage.chunks import ChunkStore

    state = make_state(tmp_path, _GROUNDED)
    repo_id = index_demo(state, tmp_path)
    state.metadata.create_conversation("c1", repo_id, "kept across re-index")

    (tmp_path / "demo" / "router.py").write_text(
        "def only_this(path, default=None):\n"
        "    value = lookup(path)\n"
        "    return value or default\n",
        encoding="utf-8",
    )
    rebuilt = state.pipeline.index(tmp_path / "demo")

    assert rebuilt.repo_id == repo_id
    assert rebuilt.num_chunks > 0
    assert [r.id for r in state.metadata.list_repos()] == [repo_id]
    assert state.metadata.get_conversation("c1") is not None
    # Chunks of the old code are gone: the table holds exactly the new chunks.
    assert ChunkStore(repo_id, state.data_dir).count() == rebuilt.num_chunks

    # A rebuild that finds nothing at all must not leave the previous build behind either.
    (tmp_path / "demo" / "router.py").unlink()
    (tmp_path / "demo" / "README.md").unlink()
    emptied = state.pipeline.index(tmp_path / "demo")
    assert emptied.num_chunks == 0
    assert ChunkStore(repo_id, state.data_dir).count() == 0
    assert state.metadata.list_files(repo_id) == []
