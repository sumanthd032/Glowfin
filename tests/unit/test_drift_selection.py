"""Choosing the documentation statements worth an LLM check."""

from __future__ import annotations

import dataclasses

from glowfin.drift.selection import CodeNames, choose, priority
from glowfin.drift.statements import Statement, code_spans
from glowfin.storage.symbols import DefRow, SymbolTable


def _names() -> CodeNames:
    table = SymbolTable(
        [
            DefRow("src/flask/app.py", "Flask", "", "class", 1, 90, None),
            DefRow("src/flask/app.py", "run", "Flask", "method", 10, 20, None),
            DefRow("src/flask/app.py", "make_response", "Flask", "method", 30, 40, None),
            DefRow("src/flask/globals.py", "current_app", "", "function", 1, 3, None),
            DefRow("src/flask/helpers.py", "get", "", "function", 1, 3, None),
            DefRow("src/flask/helpers.py", "lock", "", "function", 5, 9, None),
            DefRow("src/flask/helpers.py", "toml", "", "function", 10, 12, None),
            DefRow("tests/test_basic.py", "test_helper", "", "function", 1, 3, None),
            DefRow("docs/config.rst", "Defaults", "", "section", 1, 3, None),
        ],
        [],
        [],
    )
    return CodeNames(table)


def _s(text: str, doc: str = "docs/api.rst", line: int = 1, **kw: str) -> Statement:
    return Statement(doc, line, text, code_spans=code_spans(text), **kw)  # type: ignore[arg-type]


def test_names_of_this_repositorys_code_count_and_other_projects_do_not() -> None:
    names = _names()
    assert names.ours("~flask.Flask.run")
    assert names.ours(".current_app")
    assert names.ours("make_response()")
    assert names.ours("Flask.make_response")
    assert not names.ours("werkzeug.datastructures.MultiDict.get")  # another project's `get`
    assert not names.ours("json.loads")
    assert not names.ours("test_helper")  # tests don't count
    assert not names.ours("Defaults")  # a docs heading isn't code
    assert not names.ours("timedelta(days=31)")  # not a name
    assert not names.ours("flask.lock")  # a file, though `flask` is ours and so is `lock`
    assert not names.ours("app.toml")


def test_checkable_statements_about_this_code_rank_first() -> None:
    names = _names()
    about_code = _s("By default :meth:`~flask.Flask.run` listens on port ``5000``.")
    value = _s("The default timeout is 30 seconds.")
    elsewhere = _s("The ``--host`` option of ``waitress.serve`` binds to 127.0.0.1 only.")
    narration = _s("Here is an example for a ``404`` page using ``make_response``:")
    advice = _s("Use ``current_app._get_current_object()`` instead.")
    history = _s("As of Flask 0.9, ``make_response`` also accepts a tuple.")
    scores = {s.text: priority(s, names) for s in (about_code, value, elsewhere, narration, advice)}
    assert scores[about_code.text] == 5
    assert scores[value.text] == 2  # no code named, but a value and a behaviour
    assert scores[elsewhere.text] < 2
    assert scores[narration.text] < 2
    assert scores[advice.text] < 2
    assert priority(history, names) == 2  # history counts against it, the name for it


def test_instructions_hedges_and_the_readers_situation_count_against_a_statement() -> None:
    names = _names()
    fact = _s("``make_response`` only accepts a tuple.")
    for text in (
        "Debug your code and verify that ``make_response`` is used.",
        "Be careful with ``make_response`` because it only accepts a tuple.",
        "Possibly ``make_response`` only accepts a tuple.",
        "You have called ``make_response``, but it only accepts a tuple.",
        "If you are using ``make_response``, it only accepts a tuple.",
        "Always include ``make_response`` because it only accepts a tuple.",
    ):
        assert priority(_s(text), names) == priority(fact, names) - 2, text


def test_headings_naming_the_code_anchor_a_statement() -> None:
    names = CodeNames(None, files=["src/glowfin/generation/scorer.py"])
    under_file = _s("high: >= 0.75", context="Generation > scorer.py: Grounding scorer")
    plain = _s("high: >= 0.75", context="Generation > Grounding")
    assert priority(under_file, names) >= 2
    assert priority(plain, names) < 2


def test_choose_keeps_the_best_spread_over_files() -> None:
    names = _names()
    statements = [
        _s(f"``Flask.run`` returns {n} at most.", doc="docs/a.rst", line=n) for n in range(1, 5)
    ] + [
        _s("``make_response`` returns 1 response.", doc="docs/b.rst", line=1),
        _s("Here is an example:", doc="docs/b.rst", line=2),
    ]
    chosen = choose(statements, names, limit=3)
    assert [(s.doc_file, s.line) for s in chosen] == [
        ("docs/a.rst", 1),
        ("docs/b.rst", 1),
        ("docs/a.rst", 2),
    ]
    assert len(choose(statements, names, limit=10)) == 5  # the example intro is left out


def test_the_sentence_a_statement_leans_on_anchors_it() -> None:
    names = _names()
    alone = _s("It is set to 1000 by default.")
    leaning = _s("It is set to 1000 by default.", lead="``Flask.make_response`` limits parts.")
    assert priority(leaning, names) == priority(alone, names) + 2


def test_a_sentence_repeated_in_several_places_is_asked_about_once() -> None:
    names = _names()
    repeated = "If ``Flask.run`` gets no port, it listens on 5000."
    statements = [_s(repeated, doc="docs/a.rst", line=n) for n in (1, 9, 20)]
    chosen = choose(statements, names, limit=10)
    assert [(s.doc_file, s.line) for s in chosen] == [("docs/a.rst", 1)]


def test_how_it_used_to_be_counts_against_a_statement() -> None:
    names = _names()
    now = _s("``make_response`` only accepts a tuple.")
    before = _s("Traditionally, ``make_response`` only accepts a tuple.")
    assert priority(before, names) == priority(now, names) - 1
    later = dataclasses.replace(
        now,
        paragraph="Traditionally, responses were lists. ``make_response`` only accepts a tuple.",
    )
    assert priority(later, names) == priority(now, names) - 1
    always = _s("``make_response`` always returns a tuple.")
    assert priority(_s("Always returns a tuple from ``make_response``."), names) >= 2
    assert priority(always, names) >= priority(now, names)
