"""Tests for reading documentation as statements."""

from __future__ import annotations

from glowfin.drift.statements import code_spans, read_statements

DOC = """\
# Config

Intro sentence one. Second `sentence` here.

- item `alpha_beta` one
- item two

| Key | Default |
|---|---|
| `timeout` | `30` |

```bash
glowfin serve --port 8000
```

```mermaid
graph TD; A-->B
```

<!-- glowfin-ignore -->
Ignored line `gone_name`.

<!-- glowfin-ignore-start -->
Ignored too.
<!-- glowfin-ignore-end -->
Last line.
"""


def test_statements_with_lines_and_kinds() -> None:
    found = [(s.line, s.text) for s in read_statements("README.md", DOC)]
    assert found == [
        (3, "Intro sentence one."),
        (3, "Second `sentence` here."),
        (5, "item `alpha_beta` one"),
        (6, "item two"),
        (10, "| `timeout` | `30` |"),
        (13, "glowfin serve --port 8000"),
        (26, "Last line."),
    ]


def test_table_rows_carry_headers_and_cells() -> None:
    row = next(s for s in read_statements("README.md", DOC) if s.line == 10)
    assert row.context == "Config | columns: Key, Default"
    assert row.columns == ("`timeout`", "`30`")
    assert row.code_spans == ("timeout", "30")
    assert not row.in_code_block


def test_code_block_lines_know_their_language() -> None:
    line = next(s for s in read_statements("README.md", DOC) if s.line == 13)
    assert line.block == "bash" and line.in_code_block
    assert line.context == "Config"


def test_sentences_start_on_their_own_line() -> None:
    text = "First sentence\ncontinues here. Second one\nends.\n"
    found = [(s.line, s.text) for s in read_statements("a.md", text)]
    assert found == [(1, "First sentence continues here."), (2, "Second one ends.")]


def test_headings_nest_and_reset() -> None:
    text = "# A\n\n## B\n\nUnder b.\n\n## C\n\nUnder c.\n"
    contexts = {s.text: s.context for s in read_statements("a.md", text)}
    assert contexts == {"Under b.": "A > B", "Under c.": "A > C"}


def test_ignore_file_marker_skips_everything() -> None:
    assert read_statements("a.md", "<!-- glowfin-ignore-file -->\n\nAnything `x_y`.\n") == []


def test_inline_ignore_marker_skips_only_its_line() -> None:
    text = "Keep this. <!-- glowfin-ignore -->\nAnd this.\n"
    assert [s.text for s in read_statements("a.md", text)] == ["And this."]


def test_images_and_html_are_not_statements() -> None:
    text = '![logo](logo.png)\n<p align="center">\n<img src="x.png">\n</p>\n\nReal text.\n'
    assert [s.text for s in read_statements("a.md", text)] == ["Real text."]


def test_code_spans() -> None:
    assert code_spans("Run `a b` then ``c`d`` and `e`.") == ("a b", "c`d", "e")
