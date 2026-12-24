"""Two forms of one text: normalised for searching and comparing, raw for quoting.

Some files hold ligatures such as U+FB01 where a reader, and a model, sees two letters. A quote is
found in the normalised form, then published as the raw characters at that position.
"""

from __future__ import annotations

import unicodedata

_PLAIN = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u00ad": ""}
)


def normalise(text: str) -> str:
    return _with_positions(text)[0].strip()


def search_form(text: str) -> str:
    return normalise(text).casefold()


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
