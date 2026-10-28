"""The second try after "not found": the code the model asked for, and where it already is."""

from __future__ import annotations

from glowfin.api.engine import named_definitions, where_named
from glowfin.generation.prompt import ContextExcerpt, build_user_message
from glowfin.storage.symbols import DefRow

_CLI = [
    DefRow("src/cli.py", "ScriptInfo", "", "class", 10, 40, "c-info"),
    DefRow("src/cli.py", "__init__", "ScriptInfo", "method", 13, 20, "c-info"),
    DefRow("src/cli.py", "load_app", "ScriptInfo", "method", 22, 40, "c-load"),
    DefRow("tests/test_cli.py", "load_app", "Fake", "method", 5, 9, "c-fake"),
    DefRow("src/a.py", "get", "A", "method", 1, 3, "c-a"),
    DefRow("src/b.py", "get", "B", "method", 1, 3, "c-b"),
    DefRow("src/c.py", "get", "C", "method", 1, 3, "c-c"),
]


class _Symbols:
    def lookup(self, identifier: str) -> list[DefRow]:
        container, _, name = identifier.rpartition(".")
        found = [d for d in _CLI if d.name == name]
        return [d for d in found if d.parent == container] or found if container else found


def _excerpt(path: str, start: int, lines: list[str]) -> ContextExcerpt:
    return ContextExcerpt(path, start, start + len(lines) - 1, "x", "code", "python", tuple(lines))


_SHOWN = [
    _excerpt(
        "src/cli.py", 10, ["class ScriptInfo:", *["    pass"] * 9, "    self._loaded_app = None"]
    ),
    _excerpt("src/app.py", 1, ["from cli import ScriptInfo"]),
]


def test_the_definitions_asked_for_that_were_not_shown_are_added() -> None:
    found = named_definitions(_Symbols(), ["ScriptInfo", "load_app", "_loaded_app"], _SHOWN)  # type: ignore[arg-type]
    # ScriptInfo is shown; load_app is defined in a shown file, so the test double is left out.
    assert [d.chunk_id for d in found] == ["c-load"]


def test_a_name_defined_in_many_places_is_left_to_the_search() -> None:
    assert named_definitions(_Symbols(), ["get"], _SHOWN) == []  # type: ignore[arg-type]


def test_the_model_is_told_where_the_names_it_looked_for_are() -> None:
    notes = where_named(_Symbols(), ["ScriptInfo", "_loaded_app", "app.py", "missing"], _SHOWN)  # type: ignore[arg-type]
    assert notes == [
        "`ScriptInfo` is defined in C1 at line 10",
        "`_loaded_app` appears in C1 at line 20",
        "`app.py` is C2",
    ]


def test_the_second_message_points_at_them_after_the_question() -> None:
    message = build_user_message(
        "Why is the app loaded lazily?",
        _SHOWN,
        look_again=["`load_app` is defined in C1 at line 22"],
    )
    assert message.endswith(
        "Question: Why is the app loaded lazily?\n\nThe code you looked for is in the excerpts: "
        "`load_app` is defined in C1 at line 22. Answer from what that code does, as rule 6 says, "
        'and end with a "Not shown:" sentence for any part of the question it doesn\'t settle.'
    )
    assert "you looked for" not in build_user_message("Why?", _SHOWN)
