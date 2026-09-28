"""Masking secrets in code excerpts before they are sent to a hosted LLM.

Code that answers a question can contain real credentials: a committed key in a config file, a
test fixture with a live token, a private key. Excerpts bound for a hosted provider pass through
:func:`redact_text` first. A recognised secret is replaced on its own line, so line numbers (and
therefore citations, which are validated against the file on disk) are unchanged.

Precision matters as much as recall here: masking ordinary code such as
``api_key = settings.get_key()`` would hide exactly what a question is about. So beyond
well-known key formats, only *literal* values that look random are masked.
"""

from __future__ import annotations

import dataclasses
import math
import re
from collections import Counter
from collections.abc import Iterable

from glowfin.generation.prompt import ContextExcerpt

MASK = "[REDACTED]"

# Credentials with a distinctive, documented shape. Order matters only for readability.
_KNOWN_FORMATS = re.compile(
    r"""
    \b(?:AKIA|ASIA)[0-9A-Z]{16}\b                     # AWS access key id
  | \bgh[pousr]_[A-Za-z0-9]{36,255}\b                 # GitHub tokens
  | \bgithub_pat_[A-Za-z0-9_]{60,255}\b               # GitHub fine-grained tokens
  | \bglpat-[A-Za-z0-9_-]{20,}\b                      # GitLab
  | \bxox[abposr]-[A-Za-z0-9-]{10,}\b                 # Slack
  | \b[sr]k_(?:live|test)_[A-Za-z0-9]{16,}\b          # Stripe
  | \bsk-ant-[A-Za-z0-9_-]{20,}                       # Anthropic
  | \bsk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{32,} # OpenAI
  | \bgsk_[A-Za-z0-9]{20,}\b                          # Groq
  | \bAIza[0-9A-Za-z_-]{35}\b                         # Google API key
  | \bhf_[A-Za-z0-9]{30,}\b                           # Hugging Face
  | \bnpm_[A-Za-z0-9]{36}\b                           # npm
  | \beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}  # JWT
    """,
    re.VERBOSE,
)

# NAME = "value" / NAME: value / NAME=value where NAME sounds secret and value is a literal.
_SECRET_ASSIGNMENT = re.compile(
    r"""
    (?P<name>\b[\w.-]*(?:password|passwd|secret|token|api[_-]?key|access[_-]?key
                         |private[_-]?key|client[_-]?secret)[\w.-]*)
    (?P<sep>\s*(?::|=|=>|:=)\s*)
    (?P<quote>["']?)
    (?P<value>[A-Za-z0-9_\-+/=.]{16,})
    (?P=quote)
    (?=\s*(?:[,;)\]}#]|$))
    """,
    re.VERBOSE | re.IGNORECASE,
)

_PRIVATE_KEY_BEGIN = re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----")
_PRIVATE_KEY_END = re.compile(r"-----END (?:[A-Z]+ )*PRIVATE KEY-----")


def _looks_random(value: str) -> bool:
    """Long, mixed-character, high-entropy literals look like keys; words and paths don't."""
    if len(value) < 16 or "/" in value.strip("/") and value.count("/") > 2:
        return False
    classes = sum(any(test(ch) for ch in value) for test in (str.islower, str.isupper, str.isdigit))
    counts = Counter(value)
    entropy = -sum(n / len(value) * math.log2(n / len(value)) for n in counts.values())
    return classes >= 2 and entropy >= 3.5


def redact_lines(lines: Iterable[str]) -> tuple[list[str], int]:
    """Return ``lines`` with secrets masked, plus how many were masked."""
    out: list[str] = []
    masked = 0
    in_private_key = False
    for line in lines:
        if in_private_key:
            if _PRIVATE_KEY_END.search(line):
                in_private_key = False
                out.append(line)
            else:
                out.append(MASK)
            continue
        if _PRIVATE_KEY_BEGIN.search(line):
            masked += 1
            if _PRIVATE_KEY_END.search(line):
                out.append(MASK)  # the whole key on one line (e.g. inside a JSON string)
            else:
                in_private_key = True
                out.append(line)
            continue
        new, hits = _KNOWN_FORMATS.subn(MASK, line)

        def _mask_assignment(match: re.Match[str]) -> str:
            nonlocal hits
            if not _looks_random(match["value"]):
                return match.group(0)
            hits += 1
            return f"{match['name']}{match['sep']}{match['quote']}{MASK}{match['quote']}"

        new = _SECRET_ASSIGNMENT.sub(_mask_assignment, new)
        masked += hits
        out.append(new)
    return out, masked


def redact_text(text: str) -> str:
    """Mask secrets in ``text`` line by line (line count is preserved)."""
    return "\n".join(redact_lines(text.split("\n"))[0])


def redact_excerpts(excerpts: Iterable[ContextExcerpt]) -> tuple[list[ContextExcerpt], int]:
    """Mask secrets in each excerpt's lines; spans (and so citations) are untouched."""
    result: list[ContextExcerpt] = []
    total = 0
    for excerpt in excerpts:
        lines, masked = redact_lines(excerpt.lines)
        total += masked
        result.append(dataclasses.replace(excerpt, lines=tuple(lines)) if masked else excerpt)
    return result, total
