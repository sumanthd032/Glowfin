"""Tests for the zero-token value check (documented defaults vs code literals)."""

from __future__ import annotations

import pytest

from glowfin.drift.facts import ProjectFacts
from glowfin.drift.runner import symbols_from_source
from glowfin.drift.statements import read_statements
from glowfin.drift.values import check_values, normalise, value_claims

CONFIG = """\
from pydantic import BaseModel, Field


class GenerationConfig(BaseModel):
    max_retries: int = 2
    timeout: float = Field(default=30.0, ge=0)
    model: str = "small"


class IndexConfig(BaseModel):
    max_retries: int = 5
    cache: list[str] = Field(default_factory=list)


x = 50
"""


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> tuple[ProjectFacts, object]:
    root = tmp_path_factory.mktemp("values")
    (root / "config.py").write_text(CONFIG)
    facts = ProjectFacts.build(root)
    return facts, symbols_from_source(facts)


def _verdicts(project: tuple[ProjectFacts, object], doc: str) -> list[tuple[str, str, bool, str]]:
    facts, symbols = project
    claims = value_claims(read_statements("docs/config.md", doc))
    return [
        (v.claim.key, v.claim.value, v.supported, v.evidence.value)
        for v in check_values(claims, facts, symbols)  # type: ignore[arg-type]
    ]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("30", "30"),
        ("30.0", "30"),
        ("0.75", "0.75"),
        ("3,000", "3000"),
        ("1_000", "1000"),
        ("True", "true"),
        ("null", "none"),
        ("'small'", "small"),
        ('Path("~/.glowfin")', "~/.glowfin"),
        ("provider default", None),
        ("required", None),
    ],
)
def test_normalise(raw: str, expected: str | None) -> None:
    assert normalise(raw) == expected


def test_table_defaults_scoped_by_heading(project: tuple[ProjectFacts, object]) -> None:
    doc = (
        "## `[generation]`\n\n"
        "| Key | Default | Purpose |\n|---|---|---|\n"
        "| `max_retries` | `3` | Retries. |\n"
        "| `timeout` | `30` | Seconds. |\n"
        '| `model` | `"small"` | Model. |\n'
    )
    assert _verdicts(project, doc) == [
        ("max_retries", "3", False, "2"),
        ("timeout", "30", True, "30"),
        ("model", "small", True, "small"),
    ]


def test_heading_picks_the_right_class(project: tuple[ProjectFacts, object]) -> None:
    doc = "## `[index]`\n\n| Key | Default |\n|---|---|\n| `max_retries` | `5` |\n"
    assert _verdicts(project, doc) == [("max_retries", "5", True, "5")]


def test_prose_and_toml_claims(project: tuple[ProjectFacts, object]) -> None:
    doc = (
        "# Generation\n\n"
        "The `timeout` defaults to 45 seconds.\n\n"
        "```toml\nmax_retries = 2  # how often\n```\n"
    )
    assert _verdicts(project, doc) == [
        ("timeout", "45", False, "30"),
        ("max_retries", "2", True, "2"),
    ]


def test_non_literals_and_unknown_names_are_skipped(project: tuple[ProjectFacts, object]) -> None:
    doc = (
        "| Key | Default |\n|---|---|\n"
        "| `cache` | `[]` |\n"
        "| `unknown_key` | `1` |\n"
        "| `model` | provider default |\n"
        "| `a`, `b` | `1` |\n"
        "| `x` | `30` |\n"
    )
    assert _verdicts(project, doc) == []
