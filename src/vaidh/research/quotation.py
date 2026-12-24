"""Sees whether a passage of a judgment stands inside a longer quotation, and what introduces it.

Judgments repeat pages of earlier judgments, letters, statutes and orders under appeal. The words are
then somebody else's. Quotation marks in these texts are often plain and sometimes missing, so this is a
signal for the reader who decides, never a decision.
"""

from __future__ import annotations

import re
from typing import Any

REACH = 9000  # characters to look back for the mark that opened the quotation
FIRM = 4500  # a quotation that has been open for longer has probably lost its closing mark
PHRASE = 160  # a shorter quotation inside a sentence is a term or a phrase, not a passage
LEAD = 420  # characters before the quotation: they say whose words follow
_MARK = re.compile(r"[\"\u201c\u201d]|''|``")
_SAID = re.compile(r"(?:[:\-]|\b(?:held|observed|said|stated|reads|under|follows))\s*$", re.IGNORECASE)
_PARTY = r"[A-Z][\w.&'\u2019()/-]*(?:,?\s+(?:[A-Z][\w.&'\u2019()/-]*|of|and|the|for|&)){0,9}"
CASE = re.compile(rf"{_PARTY}\s+[vV](?:s|ersus|S)?\.?\s+{_PARTY}")


_PARAGRAPH = re.compile(r"\n\s*\d{1,3}\s?\.\s?")
_RULED = re.compile(
    r"\b(?:court|bench)\b.{0,60}?\b(?:held|observed|ruled|laid down|reiterated|said|opined|noted)\b"
    r"|\bit (?:was|has been) (?:further )?(?:held|observed|ruled|laid down|said)\b",
    re.IGNORECASE | re.DOTALL,
)
_OWN_VIEW = re.compile(
    r"\b(?:we (?:are|find|hold|think|agree|do not|have)|in our (?:view|opinion|judgment)|"
    r"in the (?:present|instant) case|in the case (?:on|at) hand|applying)\b",
    re.IGNORECASE,
)


def reported(text: str, start: int) -> dict[str, str] | None:
    """An earlier case whose ruling the same paragraph was reporting, without quotation marks, when these
    words began. The report ends where the court turns to its own view."""
    floor = max(0, start - 2500)
    breaks = [m.start() for m in _PARAGRAPH.finditer(text, floor, start)]
    before = text[breaks[-1] if breaks else max(floor, start - 900) : start]
    found = None
    for case in CASE.finditer(before):
        ruled = _RULED.search(before, case.end(), case.end() + 160)
        if ruled and not _OWN_VIEW.search(before, ruled.end()):
            found = {
                "case_named": " ".join(case.group().split()),
                "said_as": " ".join(before[case.start() : ruled.end()].split()),
            }
    return found


def _kind(text: str, at: int, mark: str) -> str:
    if mark == "\u201c":
        return "open"
    if mark == "\u201d":
        return "close"
    before = text[at - 1] if at else " "
    after = text[at + len(mark)] if at + len(mark) < len(text) else " "
    if before.isspace() == after.isspace():  # the layout does not tell: the sentence before it does
        ended = text[:at].rstrip()[-1:]
        return "close" if ended in {".", ";", "?", "!", ")", ","} else "open"
    return "open" if before.isspace() or before in ":-(" else "close"


def quotation(text: str, start: int, end: int) -> dict[str, Any] | None:
    """The quotation that the words from `start` to `end` stand in, or None."""
    floor = max(0, start - REACH)
    found = _MARK.finditer(text, floor, start)
    marks = [(m.start(), m.end(), _kind(text, m.start(), m.group())) for m in found]
    left: list[tuple[int, int, str]] = []
    for mark in marks:
        if mark[2] == "close" and left and left[-1][2] == "open" and mark[0] - left[-1][1] <= PHRASE:
            left.pop()
        else:
            left.append(mark)
    if not left or left[-1][2] != "open":
        return None
    # Every paragraph of a long quotation can start with a mark. The first of the row opened it.
    first = len(left) - 1
    while first and left[first - 1][2] == "open":
        first -= 1
    opened, after, _ = left[first]
    if start <= opened or (start - after <= 2 and end - start <= PHRASE and _closes(text, end)):
        return None
    lead = text[max(0, opened - LEAD) : opened].strip()
    named = [" ".join(m.group().split()) for m in CASE.finditer(lead)]
    return {
        "opened_at": opened,
        "introduced_by": " ".join(lead.split()),
        "case_named": named[-1] if named else "",
        "firm": bool(_SAID.search(lead)) and start - opened <= FIRM,
    }


def _closes(text: str, end: int) -> bool:
    found = _MARK.search(text, end, end + 3)
    return bool(found)
