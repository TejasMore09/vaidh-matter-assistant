"""Checks a worker's final answer against saved state, the same way for every strategy.

Published values need a quote from a record this request really read, or must equal saved state.
Fields that saved state already answers are read from there. No strategy has its own version of this.
"""

from __future__ import annotations

import json
from typing import Any, get_args

from vaidh.core.catalogue import CATALOGUE, coerce, unsupported_parts
from vaidh.core.graph import document, turn_node
from vaidh.core.models import Outcome
from vaidh.core.text import locate
from vaidh.tools.actions import action_date, pending_proposals
from vaidh.tools.base import ToolContext

from . import questions, statements

NO_PROPOSAL = (
    "The outcome is needs_approval, but no proposal is waiting for approval. Save one now (see `proposals`), "
    "or change the outcome"
)
STILL_WAITING = (
    "A proposal saved for this request still waits for approval. If the request asked for that action, the "
    "outcome is needs_approval, not success"
)


def typed(field: str, value: str) -> Any:
    """The value in its field's type. Raises ValueError when it does not fit."""
    return coerce(field, value) if field in CATALOGUE else value.strip() or None


def problems(ctx: ToolContext, raw: dict[str, Any]) -> list[str]:
    """What the worker should correct, in words it can act on. Empty when the answer can stand."""
    facts = _entries(raw)
    found = [problem for fact in facts if (problem := _problem(ctx, fact))]
    turn = ctx.store.turn
    if raw.get("outcome") == "needs_approval" and not pending_proposals(ctx):
        found.append(NO_PROPOSAL)
    if raw.get("outcome") == "success":
        found += [
            f"{fact['field']}: the value is empty but the outcome is success. If the request asks for it, "
            "the outcome is abstained. If the request does not ask for it, remove the entry"
            for fact in facts
            if not fact["value"].strip()
        ]
        if pending_proposals(ctx, turn):
            found.append(STILL_WAITING)
    return found + questions.problems(ctx.scope, raw)


def settle(ctx: ToolContext, raw: dict[str, Any], released: bool = True) -> dict[str, Any]:
    """The answer as it is published: typed, with unsupported values withheld. With `released` false the
    caller still saves work, and checks what the answer says about saved state afterwards."""
    outcome = raw.get("outcome") if raw.get("outcome") in get_args(Outcome) else "failed"
    failure = raw.get("failure")
    facts: dict[str, Any] = {}
    withheld, sources = [], []
    for fact in _entries(raw):
        name, value = fact["field"], None
        if _problem(ctx, fact):
            withheld.append(name)
        elif fact["value"].strip():
            value = typed(name, fact["value"])
            sources.append(fact["source_id"])
        if value is not None or name not in facts:
            facts[name] = value
    if withheld:
        ctx.store.trace("audit", "facts_withheld", output={"fields": withheld}, status="unsupported")
        outcome = "abstained" if outcome == "success" else outcome
    if outcome == "needs_approval" and not pending_proposals(ctx):
        outcome, failure = "failed", failure or "needs_approval was claimed but no proposal was saved"
    _add_saved_fields(ctx, facts)
    rejected = list(dict.fromkeys(_ids(raw, "rejected_evidence_ids")))
    evidence = dict.fromkeys([*_ids(raw, "evidence_ids"), *(s for s in sources if s)])
    text = str(raw.get("answer") or "")
    if released:
        text, _ = statements.release(ctx, text)
    return {
        "outcome": outcome,
        "facts": facts,
        "withheld": withheld,
        "answer": text,
        "evidence_ids": [i for i in evidence if i not in rejected],
        "rejected_evidence_ids": rejected,
        "clarification_questions": questions.kept(_ids(raw, "clarification_questions")),
        "failure": failure,
    }


def _add_saved_fields(ctx: ToolContext, facts: dict[str, Any]) -> None:
    """The date of a proposal is a matter of record, so it is read from the proposal itself."""
    waiting = [json.loads(row["fields"]) for row in pending_proposals(ctx, ctx.store.turn)]
    dates = {date for fields in waiting if (date := action_date(fields))}
    if len(dates) == 1 and facts.get("proposed_date") is None:
        facts["proposed_date"] = dates.pop()


def _entries(raw: dict[str, Any]) -> list[dict[str, str]]:
    names = ("field", "value", "source_id", "quote")
    return [
        {name: str(item.get(name) or "") for name in names}
        for item in raw.get("facts") or []
        if isinstance(item, dict) and item.get("field")
    ]


def _ids(raw: dict[str, Any], name: str) -> list[str]:
    return [str(item) for item in raw.get(name) or []]


def _problem(ctx: ToolContext, fact: dict[str, str]) -> str:
    """Why this value cannot be published, or an empty string."""
    name, source_id = fact["field"], fact["source_id"].strip()
    if not fact["value"].strip():
        return ""
    try:
        value = typed(name, fact["value"])
    except ValueError as error:
        return str(error)
    if value is None or _is_saved(ctx, name, value):
        return ""
    row = read_source(ctx, source_id)
    if row is None:
        return f"{name}: source {source_id!r} was not read"
    newest = document(ctx.store, row["uid"])
    if row["superseded_by"] or (newest and newest["version"] != row["version"]):
        newer = document(ctx.store, row["superseded_by"]) if row["superseded_by"] else newest
        visible = newer and ctx.scope.permits(newer["org"], newer["matter"], newer["visibility"])
        by = f" by {newer['doc_id']}" if newer and visible else ""
        return f"{name}: source {source_id!r} has been replaced{by}"
    span = locate(fact["quote"], row["text"])
    if span is None:
        return f"{name}: the quote is not in {source_id!r}"
    missing = unsupported_parts(value, row["text"][span[0] : span[1]])
    return f"{name}: the quote does not contain {', '.join(missing)}" if missing else ""


def read_source(ctx: ToolContext, doc_id: str) -> Any:
    """The newest version of a record whose text reached the model in this request."""
    node = turn_node(ctx.store.turn)
    return ctx.store.one(
        "SELECT d.* FROM documents d WHERE d.doc_id = ? AND d.org = ? AND (EXISTS (SELECT 1 FROM edges e "
        "WHERE e.child_type = ? AND e.child_id = ? AND e.parent_type = 'document' AND e.parent_id = d.uid "
        "AND e.parent_version = d.version) OR (d.listed = 0 AND d.matter = ?)) "
        "ORDER BY d.matter = ? DESC, d.version DESC LIMIT 1",
        doc_id,
        ctx.scope.org,
        node.type,
        node.id,
        ctx.scope.matter,
        ctx.scope.matter,
    )


def _is_saved(ctx: ToolContext, name: str, value: Any) -> bool:
    """True when active memory, a proposal or a receipt, all checked when saved, holds the value."""
    clause, params = ctx.scope.where()
    for row in ctx.store.all(
        "SELECT value FROM memory WHERE valid_to_seq IS NULL AND status = 'active' AND key = ? "  # noqa: S608
        f"AND {clause}",
        name,
        *params,
    ):
        if json.loads(row["value"]) == value:
            return True
    saved = ctx.store.all(
        "SELECT fields FROM proposals WHERE valid_to_seq IS NULL "  # noqa: S608
        f"AND status IN ('proposed', 'submitted', 'executed') AND {clause}",
        *params,
    )
    held = [json.loads(row["fields"]) for row in saved]
    dues = ctx.store.all(
        f"SELECT due FROM followups WHERE valid_to_seq IS NULL AND status <> 'stale' AND {clause}",  # noqa: S608
        *params,
    )
    if any(row["due"] == value for row in dues):
        return True
    return any(value in fields.values() or value == action_date(fields) for fields in held)
