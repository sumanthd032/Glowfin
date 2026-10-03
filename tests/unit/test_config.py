"""Config resolution, including the names used before RepoLens was renamed to Glowfin."""

from __future__ import annotations

from pathlib import Path

import pytest

from glowfin import config as config_module
from glowfin.config import Config


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Run each test in an empty HOME and working dir with no Glowfin/RepoLens variables."""
    for name in (
        "GLOWFIN_DATA_DIR",
        "REPOLENS_DATA_DIR",
        "GLOWFIN_LOG_LEVEL",
        "REPOLENS_LOG_LEVEL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    monkeypatch.chdir(tmp_path)


def test_default_data_dir_is_glowfin(tmp_path: Path) -> None:
    assert Config().data_dir == tmp_path / "home" / ".glowfin"


def test_pre_rename_data_dir_is_kept_when_it_is_the_only_one(tmp_path: Path) -> None:
    legacy = tmp_path / "home" / ".repolens"
    legacy.mkdir()
    assert Config().data_dir == legacy


def test_new_data_dir_wins_once_it_exists(tmp_path: Path) -> None:
    (tmp_path / "home" / ".repolens").mkdir()
    (tmp_path / "home" / ".glowfin").mkdir()
    assert Config().data_dir == tmp_path / "home" / ".glowfin"


def test_env_vars_new_and_old_names(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("REPOLENS_DATA_DIR", str(tmp_path / "old"))
    monkeypatch.setenv("REPOLENS_LOG_LEVEL", "debug")
    cfg = Config()
    assert cfg.data_dir == tmp_path / "old"
    assert cfg.log_level == "DEBUG"

    monkeypatch.setenv("GLOWFIN_DATA_DIR", str(tmp_path / "new"))
    assert Config().data_dir == tmp_path / "new"


def test_toml_lookup_prefers_new_name(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    candidates = (tmp_path / ".glowfin.toml", tmp_path / ".repolens.toml")
    monkeypatch.setattr(config_module, "_TOML_CANDIDATES", candidates)

    candidates[1].write_text("[retrieval]\ntop_k_rerank = 5\n", encoding="utf-8")
    assert Config().retrieval.top_k_rerank == 5

    candidates[0].write_text("[retrieval]\ntop_k_rerank = 6\n", encoding="utf-8")
    assert Config().retrieval.top_k_rerank == 6


def test_settings_from_older_versions_are_ignored(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    candidates = (tmp_path / ".glowfin.toml",)
    monkeypatch.setattr(config_module, "_TOML_CANDIDATES", candidates)
    candidates[0].write_text(
        '[drift]\nseverity_threshold = "high"\nmax_llm_statements = 10\n', encoding="utf-8"
    )
    assert Config().drift.max_llm_statements == 10
