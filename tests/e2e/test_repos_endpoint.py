"""End-to-end tests for the repo management endpoints (add, list, get, delete)."""

from __future__ import annotations

from pathlib import Path

import httpx

from glowfin.server import create_app
from tests.e2e.conftest import make_state, wait_until_indexed, write_demo_repo


def client_for(app: object) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")


async def test_add_list_get_repo(tmp_path: Path) -> None:
    state = make_state(tmp_path, "unused")
    repo_path = write_demo_repo(tmp_path)
    async with client_for(create_app(state=state)) as client:
        added = await client.post("/api/repos", json={"path": str(repo_path), "name": "demo"})
        assert added.status_code == 201
        repo_id = added.json()["id"]
        assert (await wait_until_indexed(client, repo_id))["stage"] == "done"

        listed = await client.get("/api/repos")
        assert listed.status_code == 200
        assert any(r["id"] == repo_id for r in listed.json())

        got = await client.get(f"/api/repos/{repo_id}")
        assert got.status_code == 200
        assert got.json()["name"] == "demo"


async def test_add_repo_requires_path_or_url(tmp_path: Path) -> None:
    state = make_state(tmp_path, "unused")
    async with client_for(create_app(state=state)) as client:
        resp = await client.post("/api/repos", json={"name": "demo"})
    assert resp.status_code == 422


async def test_delete_repo_returns_empty_204(tmp_path: Path) -> None:
    """Regression test: the route must register without the FastAPI 204-body assertion
    failing, and must actually respond with an empty body."""
    state = make_state(tmp_path, "unused")
    repo_path = write_demo_repo(tmp_path)
    async with client_for(create_app(state=state)) as client:
        added = await client.post("/api/repos", json={"path": str(repo_path), "name": "demo"})
        repo_id = added.json()["id"]
        await wait_until_indexed(client, repo_id)

        deleted = await client.delete(f"/api/repos/{repo_id}")
        assert deleted.status_code == 204
        assert deleted.content == b""

        missing = await client.get(f"/api/repos/{repo_id}")
        assert missing.status_code == 404


async def test_delete_unknown_repo_404(tmp_path: Path) -> None:
    state = make_state(tmp_path, "unused")
    async with client_for(create_app(state=state)) as client:
        resp = await client.delete("/api/repos/nope")
    assert resp.status_code == 404


async def test_get_unknown_repo_404(tmp_path: Path) -> None:
    state = make_state(tmp_path, "unused")
    async with client_for(create_app(state=state)) as client:
        resp = await client.get("/api/repos/nope")
    assert resp.status_code == 404


async def test_a_repo_being_embedded_is_ready_and_can_be_removed(tmp_path: Path) -> None:
    import asyncio
    import threading

    from tests.e2e.conftest import FakeEncoder

    class SlowEncoder(FakeEncoder):
        """Holds the first batch until released, so the test sees the run mid-embedding."""

        def __init__(self) -> None:
            self.started, self.release = threading.Event(), threading.Event()

        def encode(self, sentences: list[str], **kwargs: object) -> object:
            self.started.set()
            self.release.wait(10)
            return super().encode(sentences, **kwargs)

    state = make_state(tmp_path, "unused")
    encoder = SlowEncoder()
    state.pipeline.embedder._model = encoder
    repo_path = write_demo_repo(tmp_path)
    async with client_for(create_app(state=state)) as client:
        added = await client.post("/api/repos", json={"path": str(repo_path), "name": "demo"})
        repo_id = added.json()["id"]
        assert await asyncio.to_thread(encoder.started.wait, 10)

        repo = (await client.get(f"/api/repos/{repo_id}")).json()
        assert repo["status"] == "ready" and repo["vectors_pending"] > 0
        assert repo["progress"]["stage"] in ("ready", "embed")
        again = await client.post(f"/api/repos/{repo_id}/reindex")
        assert again.status_code == 409

        removing = asyncio.create_task(client.delete(f"/api/repos/{repo_id}"))
        await asyncio.sleep(0.05)
        encoder.release.set()
        assert (await removing).status_code == 204
        assert (await client.get(f"/api/repos/{repo_id}")).status_code == 404
        assert repo_id not in state.index_jobs
