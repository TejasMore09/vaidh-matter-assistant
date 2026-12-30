"""What an answer asks a person, and what it lets slip about records that this person may not see.

An answer that has to leave a value open should say who can close the gap. A question such as "Does anything
remain unclear?" asks nothing, so it is sent back, and left out if it comes again.
"""

from __future__ import annotations

import re
from typing import Any

from vaidh.core.scope import Scope

# Words with which a question can be written that names nothing.
_EMPTY = frozenset(
    re.findall(
        r"\w+",
        "a about above added additional additionally all already also an and any anything are as "
        "ask at be because been before being below can clarification clarify clarified clear could "
        "detail details do does else ever everything existing for from further give given have help "
        "here how i if in information input is issue issues it its items know known let like look "
        "matter matters may me missing more need needed needs not now of on open or other our "
        "outstanding please point points provide question questions regarding remain remaining "
        "remains request requested review see should so some something still tell than that the "
        "there these they thing things this those to unclear uncertain understand unresolved us "
        "want was we were what when where whether which who will with would you your",
    )
)
_HIDDEN = re.compile(
    r"\b(?:lawyer[- ]private|private|privileged|restricted|confidential|team[- ]internal|internal)\b"
    r"(?:\s+\w+){0,2}?\s+(?:records?|notes?|documents?|files?|materials?|information|memos?|messages?)\b",
    re.I,
)
ASK = (
    "the outcome is abstained, and nobody is asked for what is missing. Add one clarification question that "
    "names the missing fact and who could confirm it"
)
HINT = (
    "the answer speaks of {0!r}. Do not say or suggest that a record exists which this person may not see. "
    "Say only that you have nothing on it for them"
)


def is_empty(question: str) -> bool:
    return not {w for w in re.findall(r"[^\W_]+", question.lower()) if len(w) > 1} - _EMPTY


def problems(scope: Scope, raw: dict[str, Any]) -> list[str]:
    asked = [str(q) for q in raw.get("clarification_questions") or []]
    found = [
        f"the clarification question {q[:80]!r} names nothing: say what exactly is missing, or leave it out"
        for q in asked
        if is_empty(q)
    ]
    if raw.get("outcome") == "abstained" and not asked:
        found.append(ASK)
    if "team_internal" not in scope.visibilities and (hint := _HIDDEN.search(str(raw.get("answer") or ""))):
        found.append(HINT.format(hint.group()))
    return found


def kept(asked: list[str]) -> list[str]:
    return [q for q in asked if not is_empty(q)]
