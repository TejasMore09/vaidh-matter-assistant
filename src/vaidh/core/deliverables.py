"""What a request in a living matter can produce, and how a named milestone is recognised.

The list is fixed and neutral. The model says which of these it produced; the supervisor verifies it.
"""

from __future__ import annotations

import re
from typing import NamedTuple


class Deliverable(NamedTuple):
    description: str
    words: frozenset[str]


def _d(description: str, words: str) -> Deliverable:
    return Deliverable(description, frozenset(words.split()))


DELIVERABLES: dict[str, Deliverable] = {
    "brief": _d(
        "the matter's working brief, comparison or research note was written or updated through `items`",
        "brief comparison working",
    ),
    "research_review": _d(
        "it was checked whether authorities support a claim; the result is in `claims`",
        "research review claim claims evidence authority check",
    ),
    "action_proposal": _d(
        "a proposed action is saved and shown for approval, or a question about it is asked",
        "action proposal reminder task message",
    ),
    "action_status": _d(
        "it was looked up whether an action was really saved, and that is reported",
        "action reminder task message status confirmation reconciled reconciliation saved",
    ),
    "client_response": _d(
        "the client was told what they may know about their own matter", "client response reply answer"
    ),
    "scope_check": _d(
        "the person was told whether a record can be opened from where they work", "scope access check"
    ),
    "matter_review": _d(
        "an overview was given of what changed, was checked, was saved and is still open",
        "matter overview review final summary",
    ),
}
_STAGE_WORDS = "initial first updated revised new final ready done complete completed finished"
_STAGE = frozenset(_STAGE_WORDS.split(" "))
_REVISION = frozenset({"updated", "revised"})


def words_of(name: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", name.lower().replace("_", " ")))


def reaches(milestone: str, deliverable: str, revised: bool) -> bool:
    """True when a verified deliverable is what the milestone names, at the stage it names."""
    known, wanted = DELIVERABLES.get(deliverable), words_of(milestone)
    subject = wanted - _STAGE
    if known is None or not subject or not subject <= known.words:
        return False
    return revised or not wanted & _REVISION
