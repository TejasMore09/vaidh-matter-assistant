"""The best draft of a request, kept until the request ends.

A request can end before its answer is accepted: the provider stops answering, the calls or the time run
out, or the worker dies. If a draft was written by then, it is checked and published like any other answer,
and says that it is a draft. The same for every strategy: what is kept, and what is published, is decided
here and not by the worker.
"""

from __future__ import annotations

from typing import Any

from vaidh.tools.actions import unapplied_approvals
from vaidh.tools.base import ToolContext

from . import coverage

KEY = "draft"
_REASONS = (
    ("budget_exhausted", "no model calls were left"),
    ("daily_limit", "no model calls were left today"),
    ("time limit", "the time for one request ran out"),
    ("deadline", "the time for one request ran out"),
    ("worker process", "the worker stopped"),
)


def keep(ctx: ToolContext, raw: dict[str, Any], asked_seq: int, submitted: bool) -> None:
    """Save this draft unless a better one is there. One written after a new record always replaces one
    written before it. Otherwise the one with fewer open parts counts, then the one with more points, then
    the later one."""
    if raw.get("failure") or not (str(raw.get("answer") or "").strip() or raw.get("items")):
        return
    points = sum(len(raw.get(name) or []) for name in ("items", "claims", "facts", "followups"))
    rank = [_newest(ctx, asked_seq), -len(coverage.problems(ctx, raw)), points]
    old = load(ctx)
    if old and (old["rank"] > rank):
        return
    body = {"turn": ctx.store.turn, "rank": rank, "asked_seq": asked_seq, "submitted": submitted, "raw": raw}
    ctx.store.save_state(KEY, body)


def load(ctx: ToolContext) -> dict[str, Any] | None:
    kept = ctx.store.load_state(KEY)
    return kept if kept and kept["turn"] == ctx.store.turn else None


def last(ctx: ToolContext, failure: str) -> dict[str, Any] | None:
    """The kept draft as an answer to be settled. What it could not do is added as an open part."""
    kept = load(ctx)
    if kept is None:
        return None
    raw = {**kept["raw"], "failure": None}
    parts = [p for p in raw.get("parts") or [] if isinstance(p, dict)]
    if raw.get("proposals") and not kept["submitted"]:
        parts += [
            _open(f"the proposed {p.get('type', 'action')}", "it was not saved") for p in raw["proposals"]
        ]
        raw["outcome"] = "success" if raw.get("outcome") == "needs_approval" else raw.get("outcome")
    if ctx.approval_request:
        why = "it is approved and was not carried out"
        parts += [_open(f"action {a.action_id}", why) for a in unapplied_approvals(ctx)]
    parts += [
        _open(f"new record {name}", "it came after this draft") for name in _later(ctx, kept["asked_seq"])
    ]
    ctx.store.trace(
        "run", "draft_used", output={"because": failure, "open": parts_open(parts)}, status="rescued"
    )
    return {**raw, "parts": parts}


def note(failure: str) -> str:
    reason = next((text for word, text in _REASONS if word in failure), "the model service did not answer")
    return f"This is the last complete draft. The request ended early because {reason}.\n\n"


def parts_open(parts: list[dict[str, Any]]) -> list[str]:
    return [str(p.get("part")) for p in parts if p.get("status") == "not_covered"]


def _open(part: str, why: str) -> dict[str, str]:
    return {"part": part, "status": "not_covered", "note": why}


def _newest(ctx: ToolContext, asked_seq: int) -> int:
    """The last record this person may see that had arrived when the draft was asked for."""
    clause, params = ctx.scope.where()
    row = ctx.store.one(
        f"SELECT COALESCE(MAX(arrived_seq), 0) AS n FROM documents WHERE arrived_seq <= ? AND {clause}",  # noqa: S608
        asked_seq,
        *params,
    )
    return int(row["n"]) if row else 0


def _later(ctx: ToolContext, asked_seq: int) -> list[str]:
    clause, params = ctx.scope.where()
    rows = ctx.store.all(
        f"SELECT DISTINCT doc_id FROM documents WHERE arrived_seq > ? AND listed = 1 AND {clause} "  # noqa: S608
        "ORDER BY doc_id",
        asked_seq,
        *params,
    )
    return [row["doc_id"] for row in rows]
