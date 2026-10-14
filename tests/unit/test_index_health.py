"""Index health: when an index can't serve questions, and what to tell the user."""

from __future__ import annotations

from glowfin.config import Config
from glowfin.models import embedder_fingerprint
from glowfin.storage.health import index_problem
from glowfin.storage.metadata import INDEX_FORMAT_VERSION, RepoRecord

CODE_MODEL = "jinaai/jina-embeddings-v2-base-code"


def _repo(embedder: str) -> RepoRecord:
    return RepoRecord(
        id="r1",
        name="widget",
        source="/src/widget",
        status="ready",
        index_version=INDEX_FORMAT_VERSION,
        embedder=embedder,
    )


def test_an_index_built_with_the_configured_model_is_fine() -> None:
    config = Config()
    assert index_problem(config, _repo(embedder_fingerprint(config.index.embedding_model))) is None


def test_another_model_asks_for_a_rebuild_or_the_setting_that_keeps_it() -> None:
    config = Config()
    assert config.index.embedding_model != CODE_MODEL
    problem = index_problem(config, _repo(embedder_fingerprint(CODE_MODEL)))
    assert problem is not None
    assert "glowfin index /src/widget" in problem
    assert f'embedding_model = "{CODE_MODEL}"' in problem


def test_weights_no_setting_can_select_again_get_only_the_rebuild() -> None:
    old = f"{CODE_MODEL}@0000000000000000000000000000000000000000#onnx/model_quantized.onnx"
    problem = index_problem(Config(), _repo(old))
    assert problem is not None
    assert "glowfin index /src/widget" in problem
    assert "embedding_model =" not in problem
