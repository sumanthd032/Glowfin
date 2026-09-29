"""Unit tests for identifier-aware keyword tokens."""

from __future__ import annotations

from glowfin.ingestion.keywords import identifier_parts, keyword_tokens, query_tokens


def test_identifier_parts_split_camel_snake_and_digits() -> None:
    assert identifier_parts("handleRoute") == ["handle", "route"]
    assert identifier_parts("HTTPServer") == ["http", "server"]
    assert identifier_parts("parse_URL2") == ["parse", "url", "2"]


def test_compound_identifiers_are_also_kept_whole() -> None:
    assert keyword_tokens("select_context(x)") == ["selectcontext", "select", "context", "x"]
    # snake_case and camelCase spellings meet on the same whole token
    assert keyword_tokens("selectContext")[0] == keyword_tokens("select_context")[0]


def test_query_tokens_drop_question_words_and_duplicates() -> None:
    assert query_tokens("How does the handleRoute function handle the route?") == [
        "handleroute",
        "handle",
        "route",
    ]
