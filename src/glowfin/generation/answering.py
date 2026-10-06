"""Verified answers, one sentence at a time.

:class:`SentenceStream` sits between the streaming LLM and the user. Text is fed in as it
arrives; each time a sentence is complete it is checked on its own and, if it passes, released
straight away, so the first verified sentence reaches the user long before the answer is done.

For each sentence:

1. excerpt-id citations (``[C2:41-44]``) become ``[path:start-end]`` spans, clamped to the lines
   that were shown and narrowed to the lines that matter (:mod:`glowfin.generation.citations`);
2. a sentence without a citation gets one when its identifiers point at exactly one place;
3. the sentence is validated like a whole answer used to be (files exist, lines exist, lines
   were shown, a claim carries a citation). A sentence that still fails is dropped, with its
   reason, instead of throwing away the answer.

Only when *no* sentence survives does the caller regenerate. The model's not-found reply is
recognised, including the names it suggests looking for, which drive one follow-up search.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from glowfin.generation.citations import repair_uncited, resolve_sentence
from glowfin.generation.prompt import NOT_FOUND_MARKER
from glowfin.generation.scorer import identifiers
from glowfin.generation.validator import normalize_citations, parse_citations, split_answer

if TYPE_CHECKING:
    from collections.abc import Sequence

    from glowfin.generation.prompt import ContextExcerpt
    from glowfin.generation.validator import Citation, CitationValidator, Span

_LOOK_FOR_RE = re.compile(r"look\s*for\s*:\s*(.+)", re.IGNORECASE)
# An identifier, not a word: has an underscore or an inner capital letter.
_CODE_SHAPED = re.compile(r"_|[a-z0-9][A-Z]")
_LENTICULAR = str.maketrans({"【": "[", "】": "]"})
# Some models (seen with Gemini) mark inline code with a word joiner and a narrow no-break space
# instead of backticks: "\u2060\u202fvalidate\u202f\u2060". Restore the backticks, then drop
# invisible characters and turn no-break spaces into plain ones.
_JOINED_CODE = re.compile(r"\u2060[\u202f\u00a0]?([^\u2060\s]+?)[\u202f\u00a0]?\u2060")
_INVISIBLE = str.maketrans(
    {"\u2060": None, "\u200b": None, "\ufeff": None, "\u202f": " ", "\u00a0": " "}
)


@dataclass
class DroppedSentence:
    text: str
    reason: str


@dataclass
class StreamStats:
    """What it took to verify the answer, for logs and the benchmark."""

    sentences: int = 0
    kept: int = 0
    clamped: int = 0
    narrowed: int = 0
    repaired: int = 0
    unknown_refs: int = 0
    invented: int = 0


@dataclass
class SentenceStream:
    """Turns streamed model text into verified sentences.

    Args:
        excerpts: The excerpts shown to the model, in prompt order (C1, C2, ...).
        validator: Checks citations against the files on disk.
        allowed_spans: The spans that were shown; citations must fall inside them.
    """

    excerpts: Sequence[ContextExcerpt]
    validator: CitationValidator
    allowed_spans: list[Span]
    text: str = ""
    kept: list[str] = field(default_factory=list)
    dropped: list[DroppedSentence] = field(default_factory=list)
    stats: StreamStats = field(default_factory=StreamStats)
    _done: int = 0  # sentences of `text` already decided

    def feed(self, token: str) -> list[str]:
        """Add streamed text; return the sentences it completed that passed verification."""
        self.text += token
        if self.is_not_found:
            return []
        sentences = split_answer(self._clean(self.text))
        # The last sentence may still be growing (or about to receive its citation).
        return self._decide([s.raw for s in sentences[self._done : max(len(sentences) - 1, 0)]])

    def finish(self) -> list[str]:
        """The stream ended: decide the remaining sentences and return those that passed."""
        if self.is_not_found:
            return []
        sentences = split_answer(self._clean(self.text))
        return self._decide([s.raw for s in sentences[self._done :]])

    @property
    def is_not_found(self) -> bool:
        return self.text.lstrip().startswith(NOT_FOUND_MARKER) or (
            NOT_FOUND_MARKER in self.text and not self.kept and len(self.text) < 200
        )

    @property
    def look_for(self) -> list[str]:
        """Names the model suggested looking for when it couldn't answer (at most three)."""
        match = _LOOK_FOR_RE.search(self.text)
        if not match:
            return []
        names = [n.strip(" `'\".") for n in re.split(r"[,;]", match.group(1))]
        return [n for n in names if n][:3]

    @property
    def answer(self) -> str:
        return " ".join(self.kept)

    @property
    def citations(self) -> list[Citation]:
        return parse_citations(self.answer)

    def feedback(self) -> str:
        """Tell the model why nothing it wrote could be shown, for a retry."""
        lines = ["None of the sentences in your answer could be verified:"]
        for item in self.dropped[:5]:
            lines.append(f'- "{item.text}": {item.reason}')
        lines.append(
            "Answer again. End every sentence with a citation like [C2:41-44] naming an excerpt "
            "id and line numbers shown in the excerpts, and leave out anything they don't show."
        )
        return "\n".join(lines)

    # --- internals ------------------------------------------------------------------------

    @staticmethod
    def _clean(text: str) -> str:
        text = _JOINED_CODE.sub(r"`\1`", text).translate(_INVISIBLE)
        return normalize_citations(text.translate(_LENTICULAR))

    def _decide(self, raws: list[str]) -> list[str]:
        released: list[str] = []
        for raw in raws:
            self._done += 1
            verified = self._verify(raw)
            if verified is not None:
                self.kept.append(verified)
                released.append(verified)
        return released

    def _verify(self, raw: str) -> str | None:
        resolution = resolve_sentence(raw, self.excerpts)
        stats = self.stats
        stats.clamped += resolution.clamped
        stats.narrowed += resolution.narrowed
        stats.unknown_refs += len(resolution.unknown_refs)
        pieces = split_answer(resolution.text)
        if not any(p.is_claim for p in pieces):
            return None  # a fragment or lead-in ("Here is how:"); nothing to show or check
        stats.sentences += 1
        text = resolution.text
        if not all(p.citations for p in pieces if p.is_claim):
            repaired = repair_uncited(text, self.excerpts)
            if repaired is None:
                self.dropped.append(DroppedSentence(text, "no citation"))
                return None
            text = repaired
            stats.repaired += 1
        result = self.validator.validate(text, allowed_spans=self.allowed_spans)
        if not result.ok:
            self.dropped.append(DroppedSentence(text, result.reason))
            return None
        invented = self._invented_names(text)
        if invented:
            self.dropped.append(
                DroppedSentence(text, f"names {', '.join(invented)}, which the code shown lacks")
            )
            stats.invented += 1
            return None
        stats.kept += 1
        return text

    def _invented_names(self, sentence: str) -> list[str]:
        """Code names in ``sentence`` (snake_case, camelCase, dotted) found in no excerpt.

        Plain words in backticks are left alone; a name shaped like an identifier that appears
        nowhere in what the model was shown can only have come from its memory.
        """
        shown = "\n".join(e.text for e in self.excerpts)
        return sorted(
            name
            for name in identifiers(sentence)
            if _CODE_SHAPED.search(name) and name not in shown
        )
