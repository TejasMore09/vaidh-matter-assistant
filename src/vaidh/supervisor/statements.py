"""What an answer may say about saved state comes from saved state.

A model writes "the tasks have been recorded" whether or not they were. So before an answer is released,
code looks for every statement that this system saved, sent, updated or scheduled something, compares it
with the tables, takes out what does not match, and adds one line per kind that is written from the rows
themselves. Every strategy goes through here, and so does the common benchmark.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from typing import Any

from vaidh.core.catalogue import dates_in
from vaidh.tools.actions import action_date, pending_proposals
from vaidh.tools.base import ToolContext

from . import commitments

# The thing a statement is about. The words closest to the verb decide.
_KINDS = {
    "reminder": r"reminders?|calendar (?:entry|entries|event)|diary entry",
    "message": r"messages?|letters?|e-?mails?",
    "task": r"tasks?|follow-?ups?|commitments?|action items?|to-?dos?",
    "comparison": r"comparisons?",
    "research": r"research (?:notes?|memo|claims?)|authorit(?:y|ies)|claims?",
    "brief": r"(?:working |matter )?brief|working note|summary table|brief items?",
}
_THING = re.compile("|".join(f"(?P<{name}>\\b(?:{words})\\b)" for name, words in _KINDS.items()), re.I)
_VERBS = (
    "saved|stored|recorded|logged|added|created|updated|revised|amended|scheduled|booked|set up|set|sent|"
    "dispatched|e-?mailed|delivered|applied|committed|registered|entered|captured|filed|prepared"
)
_FILL = r"(?:(?:also|now|already|just|all|both|each|successfully|duly|\w+ly)\s+)*"
_NOT = r"(?:not|never|n['\u2019]t)"
# Our own acts: "has been saved", "is now recorded", "I have sent", "successfully updated".
_PASSIVE = re.compile(
    rf"\b(?:(?P<perfect>(?:has|have)\s*(?P<not1>{_NOT}\s+)?(?:yet\s+)?{_FILL}been)|(?P<state>is|are|was|were)"
    rf"(?P<not2>\s+{_NOT}|n['\u2019]t)?)\s+(?:yet\s+)?{_FILL}(?P<verb>{_VERBS})\b",
    re.I,
)
_ACTIVE = re.compile(
    rf"\b(?:I|we)(?:['\u2019]ve|\s+have)?\s+(?P<not>(?:did |have )?{_NOT}\s+)?{_FILL}(?P<verb>{_VERBS})\b",
    re.I,
)
# Someone else's account, a condition, or something that is still to happen is not a statement of ours.
_OTHERS = re.compile(
    r"\b(?:says?|said|states?|stated|according to|claims? that|alleges?|alleged|submits?|if|once|until|"
    r"unless|when|should|would|could|will|to be|awaits?|awaiting|pending|for approval|proposed|proposal|"
    r"draft)\b",
    re.I,
)
_EARLIER = re.compile(r"\b(?:earlier|previous(?:ly)?|before|already)\b", re.I)
_CLAUSES = re.compile(
    r"(?:;\s+|,?\s+(?:and|but|while)\s+(?=[^.;]*?\b(?:has|have|is|are|was|were|I|we)\b)|,\s+(?=(?:I|we)\b))"
)
_SENTENCES = re.compile(r"[^\n.!?]+(?:[.!?]+(?=\s|$)|\.(?=\S)[^\n.!?]*)*[.!?]*\s*|\n+")


@dataclass
class Statement:
    text: str
    kind: str
    negative: bool
    holds: bool


def _statement(ctx: ToolContext, clause: str, sentence: str) -> Statement | None:
    said, kind, negative = None, None, False
    if found := _PASSIVE.search(clause):
        things = list(_THING.finditer(clause, 0, found.start()))
        kind = things[-1].lastgroup if things else None
        # "The letter was sent on 5 May" can be a fact of the case. Only "has been sent" is ours.
        if kind == "message" and not found["perfect"]:
            return None
        said, negative = found, bool(found["not1"] or found["not2"])
    elif found := _ACTIVE.search(clause):
        thing = _THING.search(clause, found.end())
        kind = thing.lastgroup if thing else None
        said, negative = found, bool(found["not"])
    if said is None or kind is None or _OTHERS.search(clause) or _OTHERS.search(sentence.split(clause)[0]):
        return None
    if said["verb"].lower() == "prepared" and kind not in {"brief", "comparison", "research"}:
        return None
    if re.match(r"\s*(?:no|none of the)\b", clause, re.I):
        negative = True
    holds = _exists(ctx, kind, clause)
    return Statement(clause.strip(), kind, negative, holds != negative)


# --- the tables ----------------------------------------------------------------------------------
def _rows(ctx: ToolContext, table: str, where: str = "1 = 1", *params: Any) -> list[sqlite3.Row]:
    clause, scope = ctx.scope.where()
    sql = f"SELECT * FROM {table} WHERE valid_to_seq IS NULL AND {where} AND {clause}"  # noqa: S608
    return ctx.store.all(sql, *params, *scope)


def _effects(ctx: ToolContext, table: str) -> list[sqlite3.Row]:
    return _rows(ctx, table, "origin = 'action'")


def _items(ctx: ToolContext, kind: str, any_time: bool) -> int:
    when = "1 = 1" if any_time else f"turn = {int(ctx.store.turn)}"
    where = f"status <> 'removed' AND {when}"
    if kind == "comparison":
        return len(_rows(ctx, "items", f"{where} AND section = 'comparison'"))
    if kind == "research":
        items = _rows(ctx, "items", f"{where} AND section = 'authorities'")
        return len(items) + len(_rows(ctx, "claims", when))
    return len(_rows(ctx, "items", where))


def _exists(ctx: ToolContext, kind: str, clause: str) -> bool:
    if kind == "reminder":
        dates = dates_in(clause)
        entries = [_fields(r) for r in _effects(ctx, "calendar")]
        return any(not dates or dates & _dates(body) for body in entries)
    if kind == "message":
        return bool(_effects(ctx, "outbox"))
    if kind == "task":
        kept = _rows(ctx, "followups") or _effects(ctx, "tasks")
        return bool(kept) and not commitments.unsaved(ctx)
    return _items(ctx, kind, bool(_EARLIER.search(clause))) > 0


def _fields(entry: sqlite3.Row) -> dict[str, Any]:
    """A calendar entry that is only a day is saved as that day, as the format of the cases asks for."""
    body = json.loads(entry["body"])
    return body if isinstance(body, dict) else {"date": body}


def _dates(body: dict[str, Any]) -> set[str]:
    return dates_in(
        " ".join(str(v)[:10] if re.match(r"\d{4}-\d\d-\d\dT", str(v)) else str(v) for v in body.values())
    )


def describe(ctx: ToolContext, kind: str) -> str:
    """One line about this kind, written from the rows."""
    if kind == "reminder":
        entries = _effects(ctx, "calendar")
        waiting = [r for r in pending_proposals(ctx) if r["type"] == "reminder"]
        said = [f"{_when(_fields(r))} (action {r['action_id']})" for r in entries]
        line = f"Reminder saved: {'; '.join(said)}." if said else "No reminder has been saved."
        if waiting:
            line += f" Waiting for approval: {'; '.join(_when(json.loads(r['fields'])) for r in waiting)}."
        return line
    if kind == "message":
        sent = _effects(ctx, "outbox")
        return f"Messages sent from here: {len(sent) or 'none'}."
    if kind == "task":
        tasks, lost = _rows(ctx, "followups") or _effects(ctx, "tasks"), commitments.unsaved(ctx)
        line = f"Tasks on record: {len(tasks) or 'none'}."
        for entry in lost:
            line += f" Listed in {entry['source']} but not saved: {'; '.join(entry['titles'])}."
        return line
    names = {"comparison": "the comparison", "research": "the research part", "brief": "the brief"}
    return f"Points of {names[kind]} saved or changed in this request: {_items(ctx, kind, False) or 'none'}."


def _when(fields: dict[str, Any]) -> str:
    moment = str(fields.get("remind_at") or "")
    if moment:
        return moment[:16].replace("T", " ")
    return " ".join(str(v) for v in (action_date(fields), fields.get("time")) if v) or "no date"


# --- the answer ----------------------------------------------------------------------------------
def check(ctx: ToolContext, text: str) -> list[Statement]:
    """Every statement about saved state in the text, and whether it is true."""
    found = []
    for sentence in _SENTENCES.findall(text):
        for clause in _CLAUSES.split(sentence):
            if statement := _statement(ctx, clause, sentence):
                found.append(statement)
    return found


def release(ctx: ToolContext, text: str) -> tuple[str, dict[str, Any]]:
    """The text as it may be published, and what was found in it."""
    kinds: dict[str, None] = {}
    removed, out = [], []
    for sentence in _SENTENCES.findall(text):
        kept, rest = [], sentence
        for clause in _CLAUSES.split(sentence):
            statement = _statement(ctx, clause, sentence)
            joint = rest[: rest.index(clause)]
            rest = rest[rest.index(clause) + len(clause) :]
            if statement:
                kinds[statement.kind] = None
            if statement and not statement.holds:
                removed.append(statement.text)
                continue
            kept.append((joint if kept else "") + clause)
        words = "".join(kept)
        if words.strip() and words != sentence:
            words = words.strip()[0].upper() + words.strip()[1:].rstrip(" ,;")
            words += ("" if words[-1] in ".!?" else ".") + " "
        out.append(words)
    if not kinds:
        return text, {}
    notes = [describe(ctx, kind) for kind in kinds]
    body = re.sub(r"[ \t]{2,}", " ", "".join(out)).strip()
    if removed:
        ctx.store.trace(
            "audit",
            "statement_corrected",
            output={"removed": removed, "state": notes},
            status="not_in_saved_state",
        )
    return f"{body}\n\nSaved state: {' '.join(notes)}".strip(), {
        "kinds": list(kinds),
        "removed": removed,
        "notes": notes,
    }
