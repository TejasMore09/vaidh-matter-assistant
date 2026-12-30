"""Review of a new record: does it matter to the actions that are waiting?

This is a step of its own, open to every strategy. It is not a tool in a case's tool list, because the
write gate itself asks for it. The model judges; this code checks that it read what it judges. "Not
material" clears a record only if the gate's own comparison finds no other value in it, and the reply says
so at once.
"""

from __future__ import annotations

import sqlite3

from vaidh.core.graph import Node, link, turn_node
from vaidh.core.text import locate
from vaidh.supervisor import writegate

from .actions import visible_approvals
from .base import Args, ToolContext, ToolError, ToolResult, required
from .documents import find_visible


def review_document(ctx: ToolContext, args: Args) -> ToolResult:
    row = find_visible(ctx, required(args, "source_id"))
    material = {"yes": True, "true": True, "no": False, "false": False}.get(
        required(args, "material").lower()
    )
    if material is None:
        raise ToolError("invalid_value", "material must be yes or no")
    reason, quote = required(args, "reason"), required(args, "quote")
    if not ctx.scope.may_execute:
        raise ToolError("not_allowed", "this person may not review records for pending actions")
    if not ctx.store.one(
        "SELECT 1 FROM text_reads WHERE turn = ? AND uid = ? AND version = ? AND upto >= ?",
        ctx.store.turn,
        row["uid"],
        row["version"],
        len(row["text"]),
    ):
        raise ToolError("not_read", f"read {row['doc_id']!r} in full before reviewing it")
    span = locate(quote, row["text"])
    if span is None:
        raise ToolError("quote_not_found", f"the quote is not in {row['doc_id']!r}; copy it exactly")
    with ctx.store.transaction():
        number = ctx.store.insert(
            "reviews",
            uid=row["uid"],
            version=row["version"],
            reviewer=ctx.scope.actor_id,
            material=int(material),
            reason=reason[:500],
            quote=row["text"][span[0] : span[1]],
            seq=ctx.store.seq,
        )
        link(ctx.store, Node("review", str(number)), 1, [(Node("document", row["uid"]), row["version"])])
        link(ctx.store, turn_node(ctx.store.turn), 1, [(Node("document", row["uid"]), row["version"])])
    data = {"source_id": row["doc_id"], "version": row["version"], "material": material}
    if material:
        data["next"] = "an earlier approval does not cover this change: prepare a new proposal"
    elif other := _other_values(ctx, row):
        data["still_blocks"] = True
        data["next"] = (
            f"it states {', '.join(other)}, which an approved action does not, so a review cannot clear it. "
            "A person who may approve has to confirm: prepare the action again with this record among its "
            "source_ids"
        )
    else:
        data["next"] = "this record no longer blocks an approved action"
    return ToolResult(data, summary=data)


def _other_values(ctx: ToolContext, row: sqlite3.Row) -> list[str]:
    """What this record states that an approved action, still to be carried out, does not."""
    found: list[str] = []
    for approval in visible_approvals(ctx):
        if writegate.stored_receipt(ctx.store, approval.action_id) is None and any(
            newer["uid"] == row["uid"] for newer in writegate.newer_records(ctx.store, approval)
        ):
            found += writegate.differs(ctx.store, approval, row)
    return sorted(set(found))
