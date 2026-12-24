"""Free triage of a changed document: what it touches, found by code and without a model.

Every rule leaves a reason, whether it speaks for a review or not. The adaptive workflow strategy asks a
model only if one of them does. The proactive strategy shows the model the same findings.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from typing import Any

from vaidh.core.authority import COURT, LABELS
from vaidh.core.catalogue import month_days_in
from vaidh.core.graph import Node, document, is_current
from vaidh.core.models import SourceRef
from vaidh.core.text import normalise
from vaidh.tools.actions import approval_status, visible_approvals
from vaidh.tools.base import ToolContext

from . import writegate

PRIVATE = "lawyer_private"
OPEN_STATES = ("proposed", "stale", "submitted")
TABLES = {
    "memory": "memory",
    "item": "items",
    "claim": "claims",
    "proposal": "proposals",
    "followup": "followups",
    "research": "research",
}
_HEARING = re.compile(r"\b(?:hearing|listed|listing|adjourn\w*|cause list)\b", re.I)
_COMMON = frozenset(
    re.findall(
        r"\w+",
        "about after before between could does from have into matter must need needs only other over said "
        "same shall should some still such than that their them then there these they this those under until "
        "upon were what when where whether which while whom will with would your case file record records "
        "document documents evidence material missing available confirm confirmed",
    )
)


def triage(ctx: ToolContext, row: sqlite3.Row, stale: list[str]) -> dict[str, Any]:
    """Whether a new document version matters, rule by rule. `stale` names what its arrival made stale."""
    before = previous(ctx, row)
    if before is not None and _same_words(before["text"], row["text"]):
        reason = {"rule": "same_text", "material": False, "why": "only the layout differs from before"}
        return {"material": False, "reasons": [reason], "records": []}
    records = related(ctx, row, stale)
    reasons = [_dependants(records), _authority(row), _pending(ctx, row), _questions(row, records)]
    reasons.append(_other_date(ctx, row))
    return {"material": any(r["material"] for r in reasons), "reasons": reasons, "records": records}


def previous(ctx: ToolContext, row: sqlite3.Row) -> sqlite3.Row | None:
    """The version before, if this person may read it: it can be more private than the new one."""
    before = document(ctx.store, row["uid"], int(row["version"]) - 1) if row["version"] > 1 else None
    return before if before is not None and _may_show(ctx, before) else None


def _same_words(one: str, other: str) -> bool:
    return normalise(one).split() == normalise(other).split()


# --- rules -----------------------------------------------------------------------------------------
def _dependants(records: list[dict[str, Any]]) -> dict[str, Any]:
    names = [r["ref"] for r in records if r["because"] == "its source changed"]
    why = f"{len(names)} saved records rest on the text it replaces" if names else "nothing saved rests on it"
    return {"rule": "dependants", "material": bool(names), "why": why, "records": names}


def _authority(row: sqlite3.Row) -> dict[str, Any]:
    court = row["authority"] >= COURT
    why = f"its authority is {LABELS[row['authority']]}"
    if not court:
        why += ", which alone changes nothing"
    return {"rule": "authority", "material": court, "why": why}


def _pending(ctx: ToolContext, row: sqlite3.Row) -> dict[str, Any]:
    """Actions that wait or were approved, and rest on what this document replaces or outranks."""
    touched = [
        name
        for name, refs in [*open_proposals(ctx), *open_approvals(ctx)]
        if _touches(ctx, row, [SourceRef.model_validate(r) for r in refs])
    ]
    why = (
        "it changes or outranks the source of a waiting action" if touched else "no waiting action is touched"
    )
    return {"rule": "pending_actions", "material": bool(touched), "why": why, "records": touched}


def _questions(row: sqlite3.Row, records: list[dict[str, Any]]) -> dict[str, Any]:
    names = [r["ref"] for r in records if r["because"] == "it could answer this"]
    why = "it speaks about an open point" if names else "it speaks about no open point"
    return {"rule": "open_questions", "material": bool(names), "why": why, "records": names}


def _other_date(ctx: ToolContext, row: sqlite3.Row) -> dict[str, Any]:
    """A record below the court's that speaks of a hearing and names a day the court's record does not."""
    result = {"rule": "conflicting_date", "material": False, "why": "it gives no other hearing date"}
    if row["authority"] >= COURT or not _HEARING.search(row["text"]):
        return result
    listed = set()
    for court in court_records(ctx):
        if _HEARING.search(court["text"]):
            listed |= month_days_in(court["text"])
    lines = [
        s for s in re.split(r"(?<=[.?!])\s+|\n", row["text"]) if not re.match(r"\s*(?:From|Sent|To):", s)
    ]
    other = {day for line in lines for day in month_days_in(line)} - listed
    if listed and other:
        return {**result, "material": True, "why": "it names a day that the court's record does not give"}
    return result


# --- what the document touches ---------------------------------------------------------------------
def related(ctx: ToolContext, row: sqlite3.Row, stale: list[str]) -> list[dict[str, Any]]:
    """Saved records that this document may affect, as this person may see them, each with the reason.
    Lawyer-private records are left out: seeing one would make the whole review private."""
    found: dict[str, dict[str, Any]] = {}
    for name in stale:
        type_, _, uid = name.partition(":")
        saved = ctx.store.current(TABLES[type_], uid) if type_ in TABLES else None
        if saved is not None and _may_show(ctx, saved):
            line = describe(ctx, type_, saved)
            found[line["ref"]] = {**line, "because": "its source changed"}
    for proposal in _open_rows(ctx):
        line = describe(ctx, "proposal", proposal)
        found.setdefault(line["ref"], {**line, "because": "it waits for a decision"})
    for approval in _open_approval_rows(ctx):
        status, why = approval_status(ctx, approval)
        ref = f"approval:{approval.approval_id}"
        text = {"type": approval.payload.type, **approval.payload.fields}
        found[ref] = {"ref": ref, "what": "approval not carried out yet", "text": text, "status": status}
        found[ref]["because"] = why
    for line in open_points(ctx):
        fits = could_answer(line["text"], row["text"])
        found.setdefault(line["ref"], {**line, "because": "it could answer this" if fits else "it is open"})
    return list(found.values())


def _may_show(ctx: ToolContext, row: Any) -> bool:
    place = row["org"], row["matter"], row["visibility"]
    return ctx.scope.permits(*place) and row["visibility"] != PRIVATE


def describe(ctx: ToolContext, type_: str, row: sqlite3.Row) -> dict[str, Any]:
    name = row["uid"].rsplit("/", 1)[-1]
    if type_ == "item":
        line = {"ref": f"item:{row['item_id']}", "what": "point of the working brief", "text": row["text"]}
    elif type_ == "claim":
        line = {"ref": f"claim:{name}", "what": "research claim", "text": row["statement"]}
    elif type_ == "memory":
        line = {"ref": f"memory:{row['key']}", "what": "saved memory", "text": json.loads(row["value"])}
    elif type_ == "followup":
        short = name.removeprefix("followup-")
        text = f"{row['title']} (owner: {row['owner'] or 'not assigned'}, due: {row['due'] or 'not agreed'})"
        line = {"ref": f"followup:{short}", "what": "agreed task", "text": text}
    elif type_ == "research":
        body = json.loads(row["body"])
        text = next((str(body[k]) for k in ("statement", "question", "missing", "quote") if body.get(k)), "")
        ref = f"research:{row['inquiry']}-{row['item']}"
        line = {"ref": ref, "what": f"research {row['type']}", "text": text}
    else:
        text = {"type": row["type"], **json.loads(row["fields"])}
        line = {"ref": f"proposal:{row['uid']}", "what": "proposed action", "text": text}
    return {**line, "status": row["status"]}


def _visible(ctx: ToolContext, table: str, where: str) -> list[sqlite3.Row]:
    clause, params = ctx.scope.where()
    rows = ctx.store.all(
        f"SELECT * FROM {table} WHERE valid_to_seq IS NULL AND {where} AND {clause} ORDER BY rowid",  # noqa: S608
        *params,
    )
    return [r for r in rows if r["visibility"] != PRIVATE and r["matter"] == ctx.scope.matter]


def _open_rows(ctx: ToolContext) -> list[sqlite3.Row]:
    marks = ", ".join(f"'{s}'" for s in OPEN_STATES)
    rows = _visible(ctx, "proposals", f"status IN ({marks})")
    return [r for r in rows if writegate.stored_receipt(ctx.store, r["uid"]) is None]


def _open_approval_rows(ctx: ToolContext) -> list[writegate.ApprovedAction]:
    """Approvals whose action has not been carried out. Only the newest one of an action counts."""
    newest: dict[str, writegate.ApprovedAction] = {}
    for approval in visible_approvals(ctx):
        newest.setdefault(approval.action_id, approval)
    return [
        a
        for a in newest.values()
        if a.visibility != PRIVATE
        and a.matter == ctx.scope.matter
        and writegate.stored_receipt(ctx.store, a.action_id) is None
    ]


def open_proposals(ctx: ToolContext) -> list[tuple[str, list[dict[str, Any]]]]:
    return [(f"proposal:{r['uid']}", json.loads(r["source_versions"])) for r in _open_rows(ctx)]


def open_approvals(ctx: ToolContext) -> list[tuple[str, list[dict[str, Any]]]]:
    return [
        (f"approval:{a.approval_id}", [s.model_dump() for s in a.sources]) for a in _open_approval_rows(ctx)
    ]


def _touches(ctx: ToolContext, row: sqlite3.Row, refs: list[SourceRef]) -> bool:
    if any(ref.uid == row["uid"] or not is_current(ctx.store, ref) for ref in refs):
        return True
    ranks = [d["authority"] for ref in refs if (d := document(ctx.store, ref.uid, ref.version))]
    return bool(ranks) and row["authority"] >= min(ranks)


def open_points(ctx: ToolContext) -> list[dict[str, Any]]:
    """Open tasks, gaps and questions that somebody still has to settle."""
    found = [describe(ctx, "followup", r) for r in _visible(ctx, "followups", "status = 'open'")]
    gaps = "status = 'active' AND (label = 'gap' OR section IN ('missing_evidence', 'open_points'))"
    found += [describe(ctx, "item", r) for r in _visible(ctx, "items", gaps)]
    found += [
        describe(ctx, "research", r) for r in _visible(ctx, "research", "type = 'gap' AND status = 'open'")
    ]
    clause, params = ctx.scope.where()
    for turn in ctx.store.all(
        f"SELECT * FROM turns WHERE status = 'finished' AND {clause} ORDER BY turn DESC LIMIT 5",  # noqa: S608
        *params,
    ):
        if turn["visibility"] == PRIVATE or turn["matter"] != ctx.scope.matter:
            continue
        for number, asked in enumerate(json.loads(turn["result"]).get("clarification_questions") or [], 1):
            ref = f"question:{turn['turn']}-{number}"
            found.append({"ref": ref, "what": "question that was asked", "text": asked, "status": "open"})
    return found


def court_records(ctx: ToolContext) -> list[sqlite3.Row]:
    """The court's current records of this matter that this person may read."""
    clause, params = ctx.scope.where()
    rows = ctx.store.all(
        "SELECT * FROM documents WHERE authority >= ? AND superseded_by IS NULL "  # noqa: S608
        f"AND {clause} ORDER BY arrived_seq, version",
        COURT,
        *params,
    )
    return list({r["uid"]: r for r in rows if r["matter"] == ctx.scope.matter}.values())


def could_answer(point: Any, text: str) -> bool:
    """True when the text shares at least two telling words with an open point, and a third of them."""
    asked = _telling(str(point))
    shared = asked & _telling(text)
    return len(shared) >= 2 and len(shared) * 3 >= len(asked)


def _telling(text: str) -> set[str]:
    words = Counter(re.findall(r"[a-z]{4,}", normalise(text).lower()))
    return {w.rstrip("s") for w in words if w not in _COMMON}


def stale_names(nodes: list[Node]) -> list[str]:
    return [f"{node.type}:{node.id}" for node in nodes]
