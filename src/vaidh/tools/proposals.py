"""One act, one open proposal. Decides whether two proposals ask for the same thing."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from vaidh.core.graph import is_current
from vaidh.core.models import Payload, SourceRef, canonical
from vaidh.core.text import normalise
from vaidh.supervisor import writegate

from .base import ToolContext


def same_act(one: Payload, other: Payload) -> bool:
    """The same kind of action about the same thing. A field that only one of them states does not
    separate them; a field that both state differently does."""
    if one.type != other.type:
        return False
    a, b = one.fields, other.fields
    if one.type == "reminder":
        if a.get("hearing_at") and b.get("hearing_at"):
            return _agree(a, b, "hearing_at", "remind_at", "date", "owner")
        return _agree(a, b, "remind_at", "date", "owner") and _alike(a.get("title", ""), b.get("title", ""))
    if one.type == "task":
        return _agree(a, b, "owner", "due") and _alike(a.get("title", ""), b.get("title", ""))
    return _agree(a, b, "recipient") and _alike(a.get("text", ""), b.get("text", ""), 0.7)


def _agree(a: dict[str, str], b: dict[str, str], *names: str) -> bool:
    return all(not a.get(n) or not b.get(n) or a[n].lower() == b[n].lower() for n in names)


def _alike(one: str, other: str, share: float = 0.5) -> bool:
    a, b = _words(one), _words(other)
    return not a or not b or len(a & b) >= share * min(len(a), len(b))


def _words(text: str) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z0-9]{3,}", normalise(text).lower())}


def payload_of(row: sqlite3.Row) -> Payload:
    return Payload(type=row["type"], fields=json.loads(row["fields"]))


def alike(ctx: ToolContext, payload: Payload, status: tuple[str, ...]) -> list[sqlite3.Row]:
    """Current proposals of this matter for the same act, newest first, that this person may see."""
    rows = ctx.store.all(
        "SELECT * FROM proposals WHERE valid_to_seq IS NULL AND org = ? AND matter = ? ORDER BY rowid DESC",
        ctx.scope.org,
        ctx.scope.matter,
    )
    return [
        r
        for r in rows
        if r["status"] in status
        and ctx.scope.permits(r["org"], r["matter"], r["visibility"])
        and same_act(payload_of(r), payload)
    ]


def cancelled_before(ctx: ToolContext, payload: Payload, sources: list[SourceRef]) -> sqlite3.Row | None:
    """A cancelled proposal for this act when none of the cited sources is news since the cancellation."""
    for row in alike(ctx, payload, ("cancelled",)):
        known = {(s["uid"], s["version"]) for s in json.loads(row["source_versions"])}
        known |= {(s["uid"], s["version"]) for s in _about(row).get("cancelled_on", [])}
        if all((ref.uid, ref.version) in known for ref in sources):
            return row
    return None


def carried_out(ctx: ToolContext, payload: Payload) -> str | None:
    """The action that has already done this, or an approval that is valid and waits to be carried out."""
    for row in alike(ctx, payload, ("executed",)):
        return row["uid"]
    for row in ctx.store.all("SELECT * FROM approvals ORDER BY seq DESC"):
        approved = writegate.ApprovedAction(dict(row))
        if not writegate.visible_to(ctx.scope, approved) or not same_act(approved.payload, payload):
            continue
        if writegate.stored_receipt(ctx.store, approved.action_id):
            return approved.action_id
        if all(is_current(ctx.store, ref) for ref in approved.sources):
            return approved.action_id
    return None


def close_twins(ctx: ToolContext, payload: Payload, keep: str) -> list[str]:
    """After a proposal is saved, earlier open ones for the same act are replaced by it."""
    done = []
    for row in alike(ctx, payload, ("proposed", "stale")):
        if row["uid"] != keep:
            about = {**_about(row), "replaced_by": keep}
            ctx.store.revise("proposals", row["uid"], status="replaced", about=canonical(about))
            done.append(row["uid"])
    return done


def agreed(ctx: ToolContext, uid: str, title: str, owner: str | None, due: str | None) -> list[str]:
    """A task that is on record as agreed needs no decision any more, so a waiting proposal for it ends."""
    fields = {k: v for k, v in (("title", title), ("owner", owner), ("due", due)) if v}
    return close_twins(ctx, Payload(type="task", fields=fields), uid)


def _about(row: sqlite3.Row) -> dict[str, Any]:
    return json.loads(row["about"] or "{}")
