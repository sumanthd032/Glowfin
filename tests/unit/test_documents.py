"""Unit tests for splitting docs, configuration and build files into sections."""

from __future__ import annotations

import json

from glowfin.ingestion.documents import category, parse_document


def _sections(content: str, language: str) -> list[tuple[str, int, int]]:
    parsed = parse_document("f", content, language)
    return [(d.qualified_name, d.start_line, d.end_line) for d in parsed.walk()]


def test_markdown_sections_follow_headings_but_not_fenced_code() -> None:
    content = (
        "Intro line\n"
        "# Install\n"
        "pip install x\n"
        "```bash\n"
        "# not a heading\n"
        "```\n"
        "## With Docker\n"
        "docker compose up\n"
    )
    assert _sections(content, "markdown") == [
        ("", 1, 1),
        ("Install", 2, 6),
        ("Install > With Docker", 7, 8),
    ]


def test_toml_tables() -> None:
    content = '[project]\nname = "x"\n\n[tool.ruff]\nline-length = 99\n'
    assert _sections(content, "toml") == [("project", 1, 2), ("tool.ruff", 4, 5)]


def test_yaml_top_level_keys_hold_second_level_keys() -> None:
    content = "name: CI\non: push\njobs:\n  lint:\n    runs-on: x\n  test:\n    runs-on: y\n"
    assert _sections(content, "yaml") == [
        ("name", 1, 1),
        ("on", 2, 2),
        ("jobs", 3, 7),
        ("jobs.lint", 4, 5),
        ("jobs.test", 6, 7),
    ]


def test_makefile_targets_and_dockerfile_stages() -> None:
    make = "# helpers\ntest:\n\tpytest\n\nlint: deps\n\truff check\n"
    assert _sections(make, "make") == [("", 1, 1), ("test", 2, 3), ("lint", 5, 6)]
    docker = "ARG V=1\nFROM python:3.12 AS build\nRUN make\nFROM debian\nCOPY . .\n"
    assert _sections(docker, "dockerfile") == [
        ("stage build", 1, 3),
        ("stage debian", 4, 5),
    ]


def test_notebook_cells_keep_their_lines_in_the_json_file() -> None:
    notebook = {
        "cells": [
            {"cell_type": "markdown", "source": ["# Title\n"], "metadata": {}},
            {
                "cell_type": "code",
                "source": ["x = load()\n", "print(x)\n"],
                "outputs": [{"text": ["huge output"]}],
                "metadata": {},
            },
        ],
        "metadata": {},
        "nbformat": 4,
    }
    content = json.dumps(notebook, indent=1)
    lines = content.splitlines()
    parsed = parse_document("nb.ipynb", content, "notebook")
    assert not parsed.index_gaps
    cell = parsed.definitions[-1]
    assert [lines[i - 1].strip() for i in range(cell.start_line, cell.end_line + 1)] == [
        '"x = load()\\n",',
        '"print(x)\\n"',
    ]


def test_categories() -> None:
    assert category("markdown") == "docs"
    assert category("yaml") == "config"
    assert category("python") == "code"
    assert category("sql") == "code"
