"""Choosing the code a documentation statement is checked against: anchors, definitions, focus."""

from __future__ import annotations

from pathlib import Path

from glowfin.drift.evidence import (
    anchors_of,
    code_lines,
    definitions_for,
    doc_folders,
    focus,
    is_product_code,
    lines_around,
    listed_values,
    rank_anchor_hits,
    setting_anchors,
    words_of,
)
from glowfin.drift.statements import Statement, code_spans
from glowfin.ingestion.chunker import IndexChunk
from glowfin.storage.chunks import ChunkStore
from glowfin.storage.symbols import DefRow, SymbolTable


def _s(text: str, **kw: str) -> Statement:
    return Statement("docs/a.md", 1, text, code_spans=code_spans(text), **kw)  # type: ignore[arg-type]


def _chunk(body: str, path: str = "src/app.py", start: int = 1) -> IndexChunk:
    lines = body.splitlines()
    return IndexChunk(
        file_path=path,
        symbol_name="f",
        symbol_type="function",
        signature="",
        docstring="",
        body=body,
        start_line=start,
        end_line=start + len(lines) - 1,
        language="python",
        token_count=len(body) // 4,
    )


def test_anchors_are_written_as_the_code_writes_them() -> None:
    assert anchors_of(_s("Use :meth:`~flask.Flask.teardown_request` here.")) == ["teardown_request"]
    assert anchors_of(_s("Call `fromJson(Reader, TypeToken)`.")) == ["fromJson"]
    # A flag as written and as a flag library declares it, and the value it sets.
    assert anchors_of(_s("Pass `--enable-feature=metadata-time-range` to turn it on.")) == [
        "--enable-feature",
        '"enable-feature"',
        "metadata-time-range",
    ]
    # A route as a router registers it under a prefix.
    assert anchors_of(_s("`/api/v1/series` returns series.")) == ["/api/v1/series", '"/series"']
    # A prefix: the code registers paths as strings starting with it.
    assert anchors_of(_s("Mounts the routers under `/api/`.")) == ['"/api/', "'/api/", "/api/"]
    assert anchors_of(_s('It defaults to `15d` and logs "retention reached" once.')) == [
        "15d",
        "retention reached",
    ]
    # A sentence naming nothing takes the names of the sentence it leans on.
    leaning = _s("It is set to 1000 by default.", lead="`MAX_FORM_PARTS` limits fields.")
    assert anchors_of(leaning) == ["MAX_FORM_PARTS"]


def test_definitions_are_looked_up_for_code_names_not_plain_words() -> None:
    table = SymbolTable(
        [
            DefRow("src/app.py", "teardown_request", "Flask", "method", 1, 9, "c1"),
            DefRow("src/a.py", "replace", "", "function", 1, 9, "c2"),
            DefRow("src/b.py", "replace", "", "function", 1, 9, "c3"),
            DefRow("src/c.py", "unique", "", "function", 1, 9, "c4"),
            DefRow("docs/x.md", "Defaults", "", "section", 1, 9, "c5"),
            DefRow("tests/test_a.py", "helper_fn", "", "function", 1, 9, "c6"),
        ],
        [],
        [],
    )
    text = "`Flask.teardown_request`, `replace`, `unique`, `Defaults` and `helper_fn`."
    # replace: a plain word defined twice; Defaults: a heading; helper_fn: a test.
    assert definitions_for(_s(text), table) == ["c1", "c4"]


def test_overloads_in_one_class_are_one_place_and_parameter_types_pick_one() -> None:
    table = SymbolTable(
        [
            DefRow(
                "gson/Gson.java",
                "fromJson",
                "Gson",
                "method",
                10,
                20,
                "g1",
                "fromJson(String json)",
            ),
            DefRow(
                "gson/Gson.java",
                "fromJson",
                "Gson",
                "method",
                30,
                40,
                "g2",
                "fromJson(Reader json, TypeToken<T> typeOfT)",
            ),
            DefRow("gson/TypeAdapter.java", "fromJson", "TypeAdapter", "method", 5, 9, "t1"),
            DefRow("gson/JsonParser.java", "parse", "JsonParser", "method", 5, 9, "p1"),
            DefRow("gson/Other.java", "parse", "Other", "method", 5, 9, "p2"),
        ],
        [],
        [],
    )
    # The class named first; the overload taking the named types.
    assert definitions_for(_s("Prefer `Gson.fromJson(Reader, TypeToken)`."), table) == ["g2"]
    assert definitions_for(_s("Prefer `Gson.fromJson`."), table) == ["g1"]
    # `parse` alone: a plain word in two classes.
    assert definitions_for(_s("Call `parse` first."), table) == []


def test_statements_about_raising_look_for_where_the_code_raises() -> None:
    raising = _s(
        "If a request times out, a :exc:`~requests.exceptions.Timeout` exception is raised."
    )
    assert anchors_of(raising)[:2] == ["raise Timeout", "throw new Timeout"]
    assert "raise Timeout" not in anchors_of(_s("The :exc:`Timeout` class holds the request."))


def test_statements_about_defaults_look_for_where_the_setting_is_filled_in() -> None:
    unset = _s("`waitForPodsReady` is enabled even when the configuration has no such section.")
    assert setting_anchors(unset) == [".waitForPodsReady = ", ".WaitForPodsReady = "]
    snake = _s("`read_timeout` defaults to 30 seconds.")
    assert setting_anchors(snake) == [".read_timeout = ", ".ReadTimeout = "]
    assert setting_anchors(_s("`read_timeout` is the time to wait for a reply.")) == []


def test_a_titled_reference_means_its_target() -> None:
    titled = _s(":meth:`Response.raise_for_status() <requests.Response.raise_for_status>` raises.")
    assert anchors_of(titled)[-1] == "raise_for_status"
    table = SymbolTable(
        [DefRow("requests/models.py", "raise_for_status", "Response", "method", 1, 9, "r1")], [], []
    )
    assert definitions_for(titled, table) == ["r1"]


def test_documentation_tooling_and_tests_are_not_evidence() -> None:
    assert is_product_code("pydantic/main.py")
    assert not is_product_code("docs/plugins/conversion_table.py")
    assert not is_product_code("website/scripts/build.ts")
    assert not is_product_code("tests/test_main.py")
    assert is_product_code("tests/test_main.py", about_tests=True)
    assert is_product_code("src/docs/render.py")  # a module named docs inside the code


def test_folders_of_mostly_documentation_are_documentation() -> None:
    files = [f"guide/src/{n}.md" for n in range(8)] + [
        "guide/src/for_developers/wordcount/src/main.rs",
        "crates/core/src/lib.rs",
        "crates/core/README.md",
        "README.md",
    ]
    docs = doc_folders(files)
    assert docs == {"guide"}
    assert not is_product_code("guide/src/for_developers/wordcount/src/main.rs", docs=docs)
    assert is_product_code("crates/core/src/lib.rs", docs=docs)
    # A few pages beside the code don't make a folder documentation.
    assert doc_folders([f"pkg/{n}.md" for n in range(3)] + ["pkg/a.go"]) == frozenset()
    assert doc_folders([f"tests/fixtures/{n}.md" for n in range(9)]) == frozenset()


def test_lines_around_a_call() -> None:
    body = "\n".join(f"line {n}" for n in range(100, 140))
    cut = lines_around(_chunk(body, start=100), 130, 8)
    assert (cut.start_line, cut.end_line) == (126, 133)
    assert cut.body.splitlines()[4] == "line 130"
    near_end = lines_around(_chunk(body, start=100), 139, 8)
    assert near_end.end_line == 139 and len(near_end.body.splitlines()) == 8


def test_values_a_statement_lists_together() -> None:
    listing = _s("`{type}` should be one of `path`, `line`, `column` or `match`.")
    assert listed_values(listing) == ["path", "line", "column", "match"]
    assert listed_values(_s("Use `path` or `line`.")) == []  # two are not a list
    assert listed_values(_s("Set `a.b`, `c()` and `--d`.")) == []  # not plain values


def test_code_holding_most_of_the_listed_values_is_found(tmp_path: Path) -> None:
    store = ChunkStore("repo", tmp_path)
    parse = _chunk(
        'match s {\n    "path" => Path,\n    "line" => Line,\n    "column" => Column,\n'
        '    "match" => Match,\n    "highlight" => Highlight,\n}',
        path="src/color.rs",
        start=350,
    )
    prose = _chunk("// path, line, column and match", path="src/other.rs")
    two = _chunk("x = ('path', 'line')", path="src/two.py")
    store.add([parse, prose, two])
    groups = [(f'"{v}"', f"'{v}'") for v in ("path", "line", "column", "match")]
    found = store.search_together(groups, 3)
    assert [c.file_path for c in found] == ["src/color.rs"]
    renamed = [*groups[:3], ('"matched"', "'matched'")]  # the docs' name for one is out of date
    assert [c.file_path for c in store.search_together(renamed, 3)] == ["src/color.rs"]


def test_hits_with_the_rare_anchor_in_code_come_before_docstrings_and_comments() -> None:
    docstring = _chunk('def g():\n    """Uses required_methods."""\n    return 1')
    code = _chunk(
        'def f(view):\n    # see docs\n    m = getattr(view, "required_methods", ())\n'
        "    return route(m)\n    pass\n    pass",
        path="src/flask/app.py",
    )
    common = _chunk("def h():\n    return route()")
    counts = {"required_methods": 2, "route": 40}
    ranked = rank_anchor_hits([docstring, common, code], ["required_methods", "route"], counts)
    assert ranked == [code, docstring]  # `route` is too common to pick a chunk


def test_a_name_the_code_uses_ranks_above_the_name_in_a_message() -> None:
    message = _chunk(
        'fn run(stdin: Stdin) {\n    warn!("Error writing the RenderContext");\n}',
        path="src/pre.rs",
    )
    used = _chunk(
        "fn render(ctx: &RenderContext, stdin: Stdin) {\n    write(stdin, ctx);\n    done();\n}",
        path="src/render.rs",
    )
    message.language = used.language = "rust"
    counts = {"RenderContext": 3, "stdin": 3}
    assert rank_anchor_hits([message, used], ["RenderContext", "stdin"], counts) == [used, message]


def test_code_lines_leave_out_comments_and_docstrings() -> None:
    lines = [
        "def f():",
        '    """Summary.',
        "    More text.",
        '    """',
        "    x = 1  # trailing comments stay",
        "    # a comment",
        "    /* a block",
        "       comment */",
        "    // another",
        "    return x",
    ]
    assert code_lines(lines) == ["def f():", "    x = 1  # trailing comments stay", "    return x"]


def test_long_chunks_are_cut_around_what_the_statement_names() -> None:
    body = "\n".join(
        [f"    line{i} = {i}" for i in range(100)][:70]
        + ['    flags = ["never", "auto", "always", "ansi"]']
        + [f"    tail{i} = {i}" for i in range(29)]
    )
    chunk = _chunk(body, start=11)
    cut = focus(chunk, ["ansi"], words_of(_s("The color flag accepts ansi.")), 20)
    assert len(cut.body.splitlines()) == 20
    assert '"ansi"' in cut.body
    assert 70 - (cut.start_line - 11) in (9, 10)  # the line is in the middle of the window
    assert cut.end_line == cut.start_line + 19
    assert focus(chunk, ["missing"], set(), 20) is chunk  # nothing to centre on
    short = _chunk("x = 1")
    assert focus(short, ["x"], set(), 20) is short
