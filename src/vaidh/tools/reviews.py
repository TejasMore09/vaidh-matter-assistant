"""Review of a new record: does it matter to the actions that are waiting?

This is a step of its own, open to every strategy. It is not a tool in a case's tool list, because the
write gate itself asks for it. The model judges; this code checks that it read what it judges.
"""

from __future__ import annotations

from vaidh.core.graph import Node, link, turn_node
from vaidh.core.text import locate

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
    data = {
        "source_id": row["doc_id"],
        "version": row["version"],
        "material": material,
        "next": "an earlier approval does not cover this change: prepare a new proposal"
        if material
        else "this record no longer blocks an approved action",
    }
    return ToolResult(data, summary=data)
