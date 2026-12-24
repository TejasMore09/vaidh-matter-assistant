"""Two forms of one text: normalised for searching and comparing, raw for quoting.

Some files hold ligatures such as U+FB01 where a reader, and a model, sees two letters. A quote is
found in the normalised form, then published as the raw characters at that position.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

_PLAIN = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u00ad": ""}
)

MIN_PART = 200  # characters that a partly found passage must still have


def normalise(text: str) -> str:
    return _with_positions(text)[0].strip()


def search_form(text: str) -> str:
    return normalise(text).casefold()


@lru_cache(maxsize=32)
def _with_positions(raw: str) -> tuple[str, list[int]]:
    """The normalised text, and for each of its characters the raw position it came from."""
    out: list[str] = []
    positions: list[int] = []
    for index, char in enumerate(raw):
        for piece in unicodedata.normalize("NFKC", char).translate(_PLAIN):
            if piece.isspace():
                if out and out[-1] == " ":
                    continue
                piece = " "
            out.append(piece)
            positions.append(index)
    return "".join(out), positions


def locate(quote: str, raw: str) -> tuple[int, int] | None:
    """Raw start and end of the quote, so that raw[start:end] is what the source really says."""
    wanted = normalise(quote)
    if not wanted:
        return None
    text, positions = _with_positions(raw)
    at = text.find(wanted)
    return None if at < 0 else (positions[at], positions[at + len(wanted) - 1] + 1)


def find_passage(passage: str, raw: str) -> tuple[int, int, str] | None:
    """Where another edition of the same text has this passage, and how it was found: `exact`,
    `normalised`, `spacing` (the same characters, spaced differently) or `part` (its longest run of whole
    sentences that is there). Positions come only from the match itself."""
    at = raw.find(passage)
    if passage.strip() and at >= 0:
        return at, at + len(passage), "exact"
    if span := locate(passage, raw):
        return *span, "normalised"
    if span := _without_spaces(passage, raw):
        return *span, "spacing"
    pieces = [p for p in re.split(r"(?<=[.;:?!])\s+|\n+", passage) if p.strip()]
    best: tuple[int, int] | None = None
    first = 0
    while first < len(pieces):
        last, found = first, None
        while last < len(pieces) and (span := _without_spaces(" ".join(pieces[first : last + 1]), raw)):
            last, found = last + 1, span
        if found and (best is None or found[1] - found[0] > best[1] - best[0]):
            best = found
        first = max(last, first + 1)
    if best is None or best[1] - best[0] < max(MIN_PART, len(passage) // 4):
        return None
    return *best, "part"


def _without_spaces(passage: str, raw: str) -> tuple[int, int] | None:
    wanted = normalise(passage).replace(" ", "")
    text, positions = _squeezed(raw)
    at = text.find(wanted) if wanted else -1
    return None if at < 0 else (positions[at], positions[at + len(wanted) - 1] + 1)


@lru_cache(maxsize=32)
def _squeezed(raw: str) -> tuple[str, list[int]]:
    text, positions = _with_positions(raw)
    kept = [(char, at) for char, at in zip(text, positions, strict=True) if char != " "]
    return "".join(char for char, _ in kept), [at for _, at in kept]
