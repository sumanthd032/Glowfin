"""Indexing in two phases: searchable by words and names first, by meaning as embedding goes."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import lancedb
import numpy as np
import pytest

from glowfin.api.engine import AppState
from glowfin.ingestion.chunker import IndexChunk
from glowfin.retrieval.router import is_test_path
from glowfin.storage import pipeline as pipeline_module
from glowfin.storage.chunks import ChunkStore
from glowfin.storage.paths import lancedb_path
from glowfin.storage.pipeline import IndexBusyError, IndexProgress
from tests.e2e.conftest import FakeEncoder, make_state


def _project(root: Path) -> Path:
    (root / "pkg").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "pkg" / "core.py").write_text(
        "def schedule_retry(attempt):\n    return min(2 ** attempt, 60)\n\n\n"
        "def cancel(job):\n    return job.stop()\n"
    )
    (root / "tests" / "test_core.py").write_text(
        "def test_retry_backoff():\n    assert schedule_retry(1) == 2\n"
    )
    (root / "README.md").write_text(
        "# Jobs\n\nA small job runner. Failed jobs are retried, and each retry waits twice as "
        "long as the one before, up to a minute. Cancelling a job stops it at once.\n"
    )
    return root


class RecordingEncoder(FakeEncoder):
    """Records what it embeds; raises ``KeyboardInterrupt`` on call number ``stop_at``."""

    def __init__(self, stop_at: int | None = None) -> None:
        self.seen: list[str] = []
        self.calls = 0
        self.stop_at = stop_at

    def encode(self, sentences: list[str], **kwargs: object) -> np.ndarray:
        self.calls += 1
        if self.calls == self.stop_at:
            raise KeyboardInterrupt
        self.seen += sentences
        return super().encode(sentences, **kwargs)


@pytest.fixture
def state(tmp_path: Path) -> AppState:
    return make_state(tmp_path, "unused")


def _use(state: AppState, encoder: RecordingEncoder) -> RecordingEncoder:
    state.pipeline.embedder._model = encoder
    return encoder


def test_searchable_by_words_before_any_vector(state: AppState, tmp_path: Path) -> None:
    root = _project(tmp_path / "jobs")
    seen: dict[str, object] = {}

    def on_progress(event: IndexProgress) -> None:
        if event.stage == "ready":
            record = state.metadata.find_repo_by_source(str(root))
            assert record is not None
            store = ChunkStore(record.id, state.data_dir)
            found = store.search_keywords(["schedule", "retry"], 5)
            seen.update(
                status=record.status,
                pending=record.vectors_pending,
                total=event.total,
                vectors=store.has_vectors(),
                found=[c.symbol_name for c in found],
            )

    result = state.pipeline.index(root, on_progress=on_progress)
    # Everything but the test file is embedded; tests are found by words and names only.
    wanted = result.num_chunks - 1
    assert seen["status"] == "ready" and seen["vectors"] is False
    assert seen["pending"] == seen["total"] == result.embedded_chunks == wanted
    assert any("schedule_retry" in name for name in seen["found"])  # type: ignore[attr-defined]
    record = state.metadata.get_repo(result.repo_id)
    assert record is not None and record.vectors_pending == 0
    assert record.meaning_progress() == (wanted, wanted)
    assert ChunkStore(result.repo_id, state.data_dir).vector_count() == wanted


@pytest.mark.parametrize("embed_tests", [False, True])
def test_code_is_embedded_before_docs_and_tests_only_when_asked(
    state: AppState, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, embed_tests: bool
) -> None:
    monkeypatch.setattr(pipeline_module, "_VECTOR_BATCH", 1)  # stored one at a time, in order
    state.pipeline.config.index.embed_tests = embed_tests
    encoder = _use(state, RecordingEncoder())
    state.pipeline.index(_project(tmp_path / "jobs"))
    order = [
        "test" if "tests/test_core.py" in text else "docs" if "README.md" in text else "code"
        for text in encoder.seen
    ]
    assert order == sorted(order, key=["code", "docs", "test"].index)
    assert set(order) == ({"code", "docs", "test"} if embed_tests else {"code", "docs"})


def test_an_interrupted_run_leaves_a_usable_index_and_resumes(
    state: AppState, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pipeline_module, "_VECTOR_BATCH", 1)
    root = _project(tmp_path / "jobs")
    _use(state, RecordingEncoder(stop_at=2))
    with pytest.raises(KeyboardInterrupt):
        state.pipeline.index(root)
    record = state.metadata.find_repo_by_source(str(root))
    assert record is not None and record.status == "ready"
    store = ChunkStore(record.id, state.data_dir)
    wanted = store.count() - 1  # the test file is not embedded
    assert store.vector_count() == 1
    assert record.vectors_pending == wanted - 1
    assert record.meaning_progress() == (1, wanted)
    assert len(store.missing_vectors(is_test_path)) == wanted - 1

    encoder = _use(state, RecordingEncoder())
    result = state.pipeline.index(root)
    assert (result.changed_files, result.embedded_chunks) == (0, wanted - 1)
    assert len(encoder.seen) == wanted - 1  # only what was missing
    assert store.vector_count() == wanted and store.missing_vectors(is_test_path) == []
    record = state.metadata.get_repo(record.id)
    assert record is not None and record.vectors_pending == 0


def test_one_run_per_repository_at_a_time(state: AppState, tmp_path: Path) -> None:
    root = _project(tmp_path / "jobs")
    errors: list[str] = []

    def on_progress(event: IndexProgress) -> None:
        if event.stage == "ready":
            with pytest.raises(IndexBusyError) as busy:
                state.pipeline.index(root)
            errors.append(str(busy.value))

    state.pipeline.index(root, on_progress=on_progress)
    assert errors and "already being indexed" in errors[0]
    state.pipeline.index(root)  # the lock is released afterwards


def test_stopping_before_any_change_keeps_the_index(state: AppState, tmp_path: Path) -> None:
    root = _project(tmp_path / "jobs")
    first = state.pipeline.index(root)
    (root / "pkg" / "core.py").write_text("def other():\n    return 1\n")

    def stop(event: IndexProgress) -> None:
        if event.stage == "parse":
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        state.pipeline.index(root, on_progress=stop)
    record = state.metadata.get_repo(first.repo_id)
    assert record is not None and record.status == "ready"

    fresh = _project(tmp_path / "other")
    with pytest.raises(KeyboardInterrupt):
        state.pipeline.index(fresh, on_progress=stop)
    record = state.metadata.find_repo_by_source(str(fresh))
    assert record is not None and record.status == "error"
    assert record.error and "interrupted" in record.error


def test_indexes_with_vectors_beside_the_text_are_still_searched(tmp_path: Path) -> None:
    chunk = IndexChunk(
        file_path="a.py",
        symbol_name="handle",
        symbol_type="function",
        signature="def handle()",
        docstring="",
        body="def handle():\n    return 1\n",
        start_line=1,
        end_line=2,
        language="python",
        token_count=8,
        chunk_id="c1",
    )
    db = lancedb.connect(str(lancedb_path(tmp_path, "old")))
    db.create_table(
        "chunks",
        data=[
            {
                **asdict(chunk),
                "category": "code",
                "keywords": "handle",
                "names": "handle",
                "vector": [1.0, 0.0, 0.0, 0.0],
            }
        ],
    )
    store = ChunkStore("old", tmp_path)
    assert store.has_vectors() and store.vector_count() == 1
    assert store.missing_vectors() == []
    assert [c.chunk_id for c in store.search(np.array([1.0, 0.0, 0.0, 0.0]), 3)] == ["c1"]


def test_the_cli_stops_cleanly_and_resumes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from typer.testing import CliRunner

    from glowfin import cli
    from glowfin import config as config_module
    from glowfin.cli import _common
    from glowfin.config import get_config

    state = make_state(tmp_path, "unused")
    monkeypatch.setattr("glowfin.api.engine.build_state", lambda: state)
    monkeypatch.setattr(_common, "ensure_models", lambda: None)
    monkeypatch.setattr(config_module, "_TOML_CANDIDATES", (tmp_path / ".glowfin.toml",))
    monkeypatch.setenv("GLOWFIN_DATA_DIR", str(state.data_dir))
    monkeypatch.setattr(pipeline_module, "_VECTOR_BATCH", 1)
    get_config.cache_clear()
    root = _project(tmp_path / "jobs")

    _use(state, RecordingEncoder(stop_at=2))
    stopped = CliRunner().invoke(cli.app, ["index", str(root)])
    assert stopped.exit_code == 130, stopped.output
    printed = " ".join(stopped.output.split())
    assert "Stopped. jobs can be asked about; search by meaning covers 1 of 2 sections (50%)" in (
        printed
    )
    assert "Finish with: glowfin index jobs" in printed
    listed = CliRunner().invoke(cli.app, ["list"])
    assert "meaning" in listed.output
    checked = CliRunner().invoke(cli.app, ["doctor", "--offline", "--json"])
    assert any(
        "embedding isn't finished" in check["message"] for check in json.loads(checked.stdout)
    )

    _use(state, RecordingEncoder())
    resumed = CliRunner().invoke(cli.app, ["index", "jobs"])
    assert resumed.exit_code == 0, resumed.output
    assert "finished embedding the last" in " ".join(resumed.output.split())
