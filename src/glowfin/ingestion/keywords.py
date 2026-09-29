"""Keyword text for full-text (BM25) search over code.

Code identifiers are indexed both whole and split into their parts (``camelCase``, ``snake_case``,
digits), all lowercased. A question that says "handle route" then finds ``handleRoute``, and one
that names ``select_context`` exactly prefers the chunk containing that identifier (the whole form
is rare, so BM25 weighs it highly) over chunks that merely mention "select" and "context".

The whole form drops underscores, so ``select_context``, ``selectContext`` and ``SelectContext``
all meet as ``selectcontext``.
"""

from __future__ import annotations

import re

_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# Splits an identifier run into camelCase / digit parts:
#   "HTTPServer" -> ["HTTP", "Server"], "parseURL2" -> ["parse", "URL", "2"]
_CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")
_MAX_TOKEN_CHARS = 40  # the FTS index drops longer tokens anyway

# Words that carry no search signal in a question about code.
QUERY_STOPWORDS = frozenset(
    """
    a about above after again all also am an and any are as at be because been before being
    between both but by can could did do does doing done during each few for from further get
    gets got had has have having he her here hers him his how i if in into is it its itself just
    me more most my no nor not now of off on once only or other our ours out over own same she
    should so some such than that the their them then there these they this those through to too
    under until up very was we were what when where which while who whom why will with would
    you your yours
    work works working happen happens happening done exactly actually
    code codebase repo repository project file files function functions
    """.split()
)


def identifier_parts(word: str) -> list[str]:
    """``"parseURL_v2"`` -> ``["parse", "url", "v", "2"]``."""
    return [piece.lower() for part in word.split("_") if part for piece in _CAMEL_RE.findall(part)]


def keyword_tokens(text: str) -> list[str]:
    """Lowercase search tokens for ``text``: each identifier whole (if compound) plus its parts."""
    tokens: list[str] = []
    for word in _IDENT_RE.findall(text):
        parts = identifier_parts(word)
        if len(parts) > 1:
            whole = word.replace("_", "").lower()
            if whole and len(whole) <= _MAX_TOKEN_CHARS:
                tokens.append(whole)
        tokens.extend(p for p in parts if len(p) <= _MAX_TOKEN_CHARS)
    return tokens


def keyword_text(text: str) -> str:
    """:func:`keyword_tokens` joined by spaces, for a whitespace-tokenised FTS column."""
    return " ".join(keyword_tokens(text))


def query_tokens(query: str) -> list[str]:
    """Search tokens for a question: :func:`keyword_tokens` without question filler words."""
    seen: set[str] = set()
    out: list[str] = []
    for token in keyword_tokens(query):
        if token in QUERY_STOPWORDS or token in seen:
            continue
        seen.add(token)
        out.append(token)
    return out
