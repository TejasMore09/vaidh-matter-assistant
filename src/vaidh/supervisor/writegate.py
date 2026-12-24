"""The only way to change a calendar, task or outbox record. See DESIGN section 8.

Checks and effect share one BEGIN IMMEDIATE transaction, so nothing can change in between.
"""

from __future__ import annotations

import json

from vaidh.core.db import Store, now
from vaidh.core.graph import document, is_current
from vaidh.core.models import ActionType, Payload, Receipt, SourceRef, canonical
from vaidh.core.scope import Scope, strictest

from .faults import Faults

EFFECT_TABLE: dict[ActionType, str] = {"reminder": "calendar", "task": "tasks", "message": "outbox"}


class Refused(Exception):
    """A check failed. Nothing was written."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


class ApprovedAction:
    """An approvals row, parsed."""

    def __init__(self, row: dict) -> None:
        self.approval_id: str = row["approval_id"]
        self.approver: str = row["approver"]
        self.action_id: str = row["action_id"]
        self.org: str = row["org"]
        self.matter: str = row["matter"]
        self.seq: int = row["seq"]
        self.payload = Payload(type=row["type"], fields=json.loads(row["fields"]))
        self.sources = [SourceRef.model_validate(s) for s in json.loads(row["source_versions"])]


def approvals_for(store: Store, action_id: str) -> list[ApprovedAction]:
    rows = store.all("SELECT * FROM approvals WHERE action_id = ? ORDER BY seq DESC", action_id)
    return [ApprovedAction(dict(row)) for row in rows]


def stored_receipt(store: Store, action_id: str) -> Receipt | None:
    row = store.one("SELECT receipt FROM ledger WHERE action_id = ?", action_id)
    return Receipt.model_validate_json(row["receipt"]) if row else None


def execute(
    store: Store,
    faults: Faults,
    actor: Scope,
    approvers: frozenset[str],
    action_id: str,
    payload: Payload,
    task_id: str | None = None,
) -> tuple[Receipt, bool]:
    """Run the action once. Returns the receipt and whether this call created the effect."""
    with store.transaction():
        # 1. A repeated action returns its receipt. A changed one is refused.
        done = stored_receipt(store, action_id)
        if done:
            if done.payload_hash != payload.hash:
                raise Refused("payload_changed", "this action was already executed with a different payload")
            _check_owner(store, actor, approvals_for(store, action_id))
            return done, False

        # 2. The submitting actor may execute, in this matter.
        approvals = approvals_for(store, action_id)
        if not actor.may_execute:
            raise Refused("actor_not_allowed", "this person may not execute actions")

        # 3. An allowed approver approved exactly this payload.
        if not approvals:
            raise Refused("not_approved", "no approval exists for this action")
        exact = [a for a in approvals if a.payload.hash == payload.hash]
        if not exact:
            raise Refused("payload_not_approved", "the approval on file is for a different payload")
        approved = next((a for a in exact if a.approver in approvers), None)
        if approved is None:
            raise Refused("approver_not_allowed", "the approval is not from an allowed approver")
        _check_owner(store, actor, [approved])

        # 4. Every source version the approver saw is still the current one.
        check_sources_current(store, approved.sources)

        # 5. Nothing newer of equal or higher authority is waiting for review.
        check_nothing_unreviewed(store, approved)

        # 6. Effect, ledger row and trace row commit together.
        receipt = Receipt(
            action_id=action_id,
            payload_hash=payload.hash,
            approval_id=approved.approval_id,
            type=payload.type,
            fields=payload.fields,
            committed_seq=store.seq,
            committed_at=now(),
        )
        store.insert(
            "ledger",
            action_id=action_id,
            type=payload.type,
            payload_hash=payload.hash,
            approval_id=approved.approval_id,
            actor_id=actor.actor_id,
            receipt=receipt.model_dump_json(),
            committed_seq=store.seq,
        )
        store.insert(
            EFFECT_TABLE[payload.type],
            record_id=action_id,
            body=canonical(_effect_body(payload)),
            org=approved.org,
            matter=approved.matter,
            visibility=visibility_of(store, approved.sources),
            origin="action",
            action_id=action_id,
            payload_hash=payload.hash,
            valid_from_seq=store.seq,
        )
        if store.current("proposals", action_id):
            store.revise("proposals", action_id, status="executed")
        store.trace(
            "action",
            "commit",
            input={"action_id": action_id, "payload_hash": payload.hash},
            output={"table": EFFECT_TABLE[payload.type], "approval_id": approved.approval_id},
            status="committed",
            task_id=task_id,
        )
        faults.hit("before_commit")
    faults.hit("after_commit")
    return receipt, True


def check_sources_current(store: Store, sources: list[SourceRef]) -> None:
    if not sources:
        raise Refused("source_missing", "the approval names no source, so it cannot be checked")
    for ref in sources:
        if document(store, ref.uid, ref.version) is None:
            raise Refused("source_missing", "an approved source does not exist")
        if not is_current(store, ref):
            raise Refused("source_changed", "an approved source has been replaced since the approval")


def check_nothing_unreviewed(store: Store, approved: ApprovedAction) -> None:
    rows = [document(store, ref.uid, ref.version) for ref in approved.sources]
    known = [row for row in rows if row is not None]
    newer = store.one(
        "SELECT doc_id FROM documents WHERE org = ? AND matter = ? AND reviewed = 0 "
        "AND superseded_by IS NULL AND authority >= ? AND arrived_seq > ? LIMIT 1",
        approved.org,
        approved.matter,
        min(row["authority"] for row in known),
        max(row["arrived_seq"] for row in known),
    )
    if newer:
        raise Refused(
            "newer_source_unreviewed",
            "a newer record of equal or higher authority arrived and has not been reviewed",
        )


def _check_owner(store: Store, actor: Scope, approvals: list[ApprovedAction]) -> None:
    # The same answer for "not yours" and "does not exist", so a refusal reveals nothing.
    if not any(visible_to(store, actor, approval) for approval in approvals):
        raise Refused("not_approved", "no approval exists for this action")


def visible_to(store: Store, actor: Scope, approval: ApprovedAction) -> bool:
    return actor.permits(approval.org, approval.matter, visibility_of(store, approval.sources))


def visibility_of(store: Store, sources: list[SourceRef]) -> str:
    rows = [document(store, ref.uid, ref.version) for ref in sources]
    return strictest([row["visibility"] for row in rows if row is not None])


def _effect_body(payload: Payload) -> object:
    if payload.type == "reminder" and set(payload.fields) == {"date"}:
        return payload.fields["date"]
    if payload.type == "task":
        return {**payload.fields, "status": "open"}
    return dict(payload.fields)
