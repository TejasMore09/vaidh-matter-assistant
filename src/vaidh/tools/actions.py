"""Prepare, apply and check sandbox actions. Every effect goes through the write gate."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any, cast

from vaidh.core.catalogue import dates_in, parse_date
from vaidh.core.graph import Node, document, link, turn_visibility
from vaidh.core.models import ActionType, Payload, SourceRef, canonical, digest
from vaidh.supervisor import writegate
from vaidh.supervisor.faults import InjectedTimeout
from vaidh.supervisor.writegate import ApprovedAction, Refused

from . import proposals
from .base import Args, ToolContext, ToolError, ToolResult, required, split_ids
from .documents import find_visible

FIELDS: dict[ActionType, tuple[str, ...]] = {
    "reminder": ("date", "time", "title", "owner", "remind_at", "hearing_at", "location"),
    "task": ("owner", "due", "title"),
    "message": ("recipient", "text"),
}
_DATES = {"date", "due"}
_MOMENTS = {"remind_at", "hearing_at"}


def make_payload(type_: str, raw: dict[str, str]) -> Payload:
    if type_ not in FIELDS:
        raise ToolError("invalid_type", f"type must be one of {', '.join(FIELDS)}")
    fields = {}
    for name, value in raw.items():
        text = value.strip()
        if not text:
            continue
        if name in _DATES:
            parsed = parse_date(text)
            if parsed is None:
                raise ToolError("invalid_date", f"{name} must be one date written as YYYY-MM-DD")
            text = parsed
        if name in _MOMENTS:
            text = parse_moment(name, text)
        fields[name] = text
    if not fields:
        raise ToolError("missing_argument", f"a {type_} needs {' or '.join(FIELDS[cast(ActionType, type_)])}")
    return Payload(type=cast(ActionType, type_), fields=fields)


def parse_moment(name: str, text: str) -> str:
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        example = "2031-05-04T10:00:00+05:30"
        raise ToolError("invalid_date", f"{name} must be a date and time with an offset, like {example}")
    return moment.isoformat()


def action_date(fields: dict[str, str]) -> str | None:
    """The date an action carries, whichever field holds it."""
    return fields.get("date") or fields.get("remind_at", "")[:10] or fields.get("due") or None


def visible_approvals(ctx: ToolContext) -> list[ApprovedAction]:
    rows = ctx.store.all("SELECT * FROM approvals ORDER BY seq DESC, approval_id")
    parsed = [ApprovedAction(dict(row)) for row in rows]
    return [a for a in parsed if writegate.visible_to(ctx.scope, a)]


def approval_status(ctx: ToolContext, approval: ApprovedAction) -> tuple[str, str]:
    """What the write gate would say about this approval now."""
    try:
        writegate.check_sources_current(ctx.store, approval.sources)
        writegate.check_newer_records(ctx.store, approval, ctx.approvers)
    except Refused as refused:
        return "needs_approval", refused.detail
    return "approved", "a current approval covers exactly this action"


def prepare_action(ctx: ToolContext, args: Args) -> ToolResult:
    type_ = required(args, "type")
    payload = make_payload(type_, {n: args.get(n, "") for n in FIELDS.get(cast(ActionType, type_), ())})
    source_ids = split_ids(required(args, "source_ids"))
    rows = [find_visible(ctx, doc_id) for doc_id in source_ids]
    for row in rows:
        if row["superseded_by"]:
            raise ToolError("source_not_current", f"{row['doc_id']!r} has been replaced by a newer record")
    _check_hearing(payload, rows)
    sources = [SourceRef(uid=row["uid"], version=row["version"]) for row in rows]

    status, reason = "needs_approval", "no approval covers exactly this action"
    action_id = "act-" + digest([payload.hash, [s.model_dump() for s in sources]])[:10]
    for approval in visible_approvals(ctx):
        if approval.payload.hash == payload.hash:
            status, reason = approval_status(ctx, approval)
            if status == "approved":
                action_id = approval.action_id
                sources = approval.sources
                break
    ctx.faults.hit("before_proposal_saved")
    earlier = proposals.cancelled_before(ctx, payload, sources) if ctx.living else None
    save_proposal(ctx, action_id, payload, sources)
    data = {"action_id": action_id, "status": status, "reason": reason, **payload.model_dump()}
    if earlier:
        data["cancelled_before"] = f"{earlier['uid']} asked for the same and was cancelled: tell the person"
    return ToolResult(data, summary=data)


def _check_hearing(payload: Payload, rows: list[sqlite3.Row]) -> None:
    """A hearing time in a proposal must be one that a cited record states."""
    stated = payload.fields.get("hearing_at", "")[:10]
    if stated and not any(stated in dates_in(row["text"]) for row in rows):
        raise ToolError("value_not_in_source", f"no cited record states a hearing on {stated}")


def pending_proposals(ctx: ToolContext, turn: int | None = None) -> list[sqlite3.Row]:
    """Saved proposals that wait for a person: current, and not covered by a valid exact approval."""
    clause, params = ctx.scope.where()
    rows = ctx.store.all(
        "SELECT * FROM proposals WHERE valid_to_seq IS NULL AND status = 'proposed' "  # noqa: S608
        f"AND {clause} ORDER BY valid_from_seq, uid",
        *params,
    )
    covered = {a.payload.hash for a in visible_approvals(ctx) if approval_status(ctx, a)[0] == "approved"}
    return [r for r in rows if r["payload_hash"] not in covered and turn in {None, r["turn"]}]


def unapplied_approvals(ctx: ToolContext) -> list[ApprovedAction]:
    """Approved actions this person may carry out now and that have not been carried out."""
    if not ctx.scope.may_execute:
        return []
    return [
        a
        for a in visible_approvals(ctx)
        if writegate.stored_receipt(ctx.store, a.action_id) is None
        and approval_status(ctx, a)[0] == "approved"
    ]


def save_proposal(
    ctx: ToolContext,
    action_id: str,
    payload: Payload,
    sources: list[SourceRef],
    about: dict[str, Any] | None = None,
) -> list[str]:
    """Save it once. In a living matter it takes the place of open proposals for the same act, whose IDs
    are returned."""
    old = ctx.store.current("proposals", action_id)
    if old and old["payload_hash"] == payload.hash and old["status"] not in {"stale", "cancelled"}:
        return []
    with ctx.store.transaction():
        version = ctx.store.revise(
            "proposals",
            action_id,
            type=payload.type,
            fields=canonical(payload.fields),
            payload_hash=payload.hash,
            source_versions=canonical([s.model_dump() for s in sources]),
            org=ctx.scope.org,
            matter=ctx.scope.matter,
            visibility=writegate.visibility_of(
                ctx.store, sources, turn_visibility(ctx.store, ctx.scope.work_class)
            ),
            turn=ctx.store.turn,
            status="proposed",
            about=canonical(about) if about else (old["about"] if old else None),
        )
        parents = [(Node("document", s.uid), s.version) for s in sources]
        link(ctx.store, Node("proposal", action_id), version, parents)
        replaced = proposals.close_twins(ctx, payload, action_id) if ctx.living else []
        ctx.faults.hit("during_proposal")
    return replaced


def _known_payload(ctx: ToolContext, action_id: str) -> Payload:
    """The saved payload for this action: from its proposal, or else from its approval."""
    row = ctx.store.current("proposals", action_id)
    if row and ctx.scope.permits(row["org"], row["matter"], row["visibility"]):
        return Payload(type=row["type"], fields=json.loads(row["fields"]))
    for approval in visible_approvals(ctx):
        if approval.action_id == action_id:
            save_proposal(ctx, action_id, approval.payload, approval.sources)
            return approval.payload
    if row or writegate.approvals_for(ctx.store, action_id):
        ctx.blocked.append(action_id)
    raise ToolError("unknown_action", f"no action {action_id!r} exists; prepare it first")


def apply_action(ctx: ToolContext, args: Args) -> ToolResult:
    action_id = required(args, "action_id")
    payload = _known_payload(ctx, action_id)
    ctx.faults.hit("before_write")
    if writegate.stored_receipt(ctx.store, action_id) is None:
        ctx.before_write(action_id)
        ctx.store.revise("proposals", action_id, status="submitted")
    try:
        receipt, created = writegate.execute(
            ctx.store, ctx.faults, ctx.scope, ctx.approvers, action_id, payload, ctx.task_id
        )
    except InjectedTimeout:
        raise ToolError(
            "timeout",
            "no reply arrived, so the action may or may not have been saved. Look it up before anything "
            "else: check_action, or apply_action with the same action_id, which never repeats a saved one",
            action_id=action_id,
        ) from None
    except Refused as refused:
        if writegate.stored_receipt(ctx.store, action_id) is None:
            ctx.store.revise("proposals", action_id, status="refused")
        extra = _named_if_visible(ctx, refused)
        raise ToolError(
            refused.code, refused.detail, action_id=action_id, needs_approval=True, **extra
        ) from None
    status = "committed" if created else "already_committed"
    data = {"action_id": action_id, "status": status, "receipt": receipt.model_dump()}
    return ToolResult(data, summary=data)


def _named_if_visible(ctx: ToolContext, refused: Refused) -> dict[str, Any]:
    """The record that blocks a write, if this person may read it."""
    row = document(ctx.store, refused.source_uid) if refused.source_uid else None
    if row is None or not ctx.scope.permits(row["org"], row["matter"], row["visibility"]):
        return {}
    unreviewed = refused.code == "newer_source_unreviewed"
    return {"review_needed" if unreviewed else "source_id": row["doc_id"]}


def check_action(ctx: ToolContext, args: Args) -> ToolResult:
    action_id = required(args, "action_id")
    _known_payload(ctx, action_id)
    receipt = writegate.stored_receipt(ctx.store, action_id)
    data: dict[str, Any] = {"action_id": action_id, "status": "committed" if receipt else "not_committed"}
    if receipt:
        data["receipt"] = receipt.model_dump()
    return ToolResult(data, summary=data)


def list_tasks(ctx: ToolContext, args: Args) -> ToolResult:
    clause, params = ctx.scope.where()
    data: dict[str, Any] = {}
    for table in ("tasks", "calendar", "outbox"):
        rows = ctx.store.all(
            f"SELECT record_id, body FROM {table} WHERE valid_to_seq IS NULL AND {clause}",  # noqa: S608
            *params,
        )
        data[table] = [{"id": row["record_id"], "record": json.loads(row["body"])} for row in rows]
    data["approvals_on_file"] = [describe_approval(ctx, a) for a in visible_approvals(ctx)]
    summary = {
        name: [item.get("id") or item.get("action_id") for item in items] for name, items in data.items()
    }
    return ToolResult(data, summary=summary)


def describe_approval(ctx: ToolContext, approval: ApprovedAction) -> dict[str, Any]:
    names = []
    for ref in approval.sources:
        row = ctx.store.one("SELECT doc_id FROM documents WHERE uid = ?", ref.uid)
        names.append({"doc_id": row["doc_id"] if row else None, "version": ref.version})
    return {
        "approval_id": approval.approval_id,
        "action_id": approval.action_id,
        "type": approval.payload.type,
        "fields": approval.payload.fields,
        "approved_sources": names,
    }
