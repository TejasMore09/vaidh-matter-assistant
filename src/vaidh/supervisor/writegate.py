"""The only way to change a calendar, task or outbox record. See DESIGN section 8.

Checks and effect share one BEGIN IMMEDIATE transaction, so nothing can change in between.
"""

from __future__ import annotations

import json
import sqlite3

from vaidh.core.db import Store, now
from vaidh.core.graph import document, is_current
from vaidh.core.models import ActionType, Payload, Receipt, SourceRef, canonical
from vaidh.core.scope import Scope, strictest

from .faults import Faults
from .values import differences

EFFECT_TABLE: dict[ActionType, str] = {"reminder": "calendar", "task": "tasks", "message": "outbox"}


class Refused(Exception):
    """A check failed. Nothing was written."""

    def __init__(self, code: str, detail: str, source_uid: str | None = None) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.source_uid = source_uid  # the record that stands in the way, if there is one


class ApprovedAction:
    """An approvals row, parsed."""

    def __init__(self, row: dict) -> None:
        self.approval_id: str = row["approval_id"]
        self.approver: str = row["approver"]
        self.action_id: str = row["action_id"]
        self.org: str = row["org"]
        self.matter: str = row["matter"]
        self.visibility: str = row["visibility"]
        self.seq: int = row["seq"]
        self.payload = Payload(type=row["type"], fields=json.loads(row["fields"]))
        self.sources = [SourceRef.model_validate(s) for s in json.loads(row["source_versions"])]


def approvals_for(store: Store, action_id: str) -> list[ApprovedAction]:
    rows = store.all("SELECT * FROM approvals WHERE action_id = ? ORDER BY seq DESC, rowid DESC", action_id)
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
            _check_owner(actor, approvals_for(store, action_id))
            return done, False

        # 2. The submitting actor may execute, in this matter.
        approvals = approvals_for(store, action_id)
        if not actor.may_execute:
            raise Refused("actor_not_allowed", "this person may not execute actions")

        # 3. An allowed approver approved exactly this payload.
        if not approvals:
            raise Refused("not_approved", "no approval exists for this action")
        # Only the newest approval of an action counts. It replaces every earlier one, also when this
        # person may not see it; the refusal then says no more than that there is no approval.
        approved = next((a for a in approvals if a.approver in approvers), None)
        if approved is None:
            raise Refused("approver_not_allowed", "the approval is not from an allowed approver")
        _check_owner(actor, [approved])
        if approved.payload.hash != payload.hash:
            raise Refused("payload_not_approved", "the approval on file is for a different payload")

        # 4. Every source version the approver saw is still the current one.
        check_sources_current(store, approved.sources)

        # 5. Nothing newer of equal or higher authority is unreviewed, was reviewed as material, or states
        # another value than the approved one without an approver having seen it.
        check_newer_records(store, approved, approvers)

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
            visibility=approved.visibility,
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


def check_newer_records(store: Store, approved: ApprovedAction, approvers: frozenset[str]) -> None:
    """A newer record of equal or higher authority blocks the write until it is cleared. An allowed
    approver clears it by naming it in this approval or an earlier one. A review by the model clears it
    only together with `differences`, which compares the values. So the model alone never can."""
    for row in newer_records(store, approved):
        if _approver_saw(store, approved, approvers, row):
            continue
        reviews = store.all(
            "SELECT material, seq FROM reviews WHERE uid = ? AND version = ?", row["uid"], row["version"]
        )
        if not reviews:
            raise Refused(
                "newer_source_unreviewed",
                "a newer record of equal or higher authority arrived and has not been reviewed",
                row["uid"],
            )
        if any(r["material"] and r["seq"] >= approved.seq for r in reviews):
            raise Refused(
                "newer_source_material",
                "a newer record was reviewed as material after this approval, so a new approval is needed",
                row["uid"],
            )
        if differs(store, approved, row):
            raise Refused(
                "newer_source_needs_approver",
                "a newer record states something that this approval does not cover. A review cannot clear "
                "it: an approver has to confirm, on a proposal that names that record among its sources",
                row["uid"],
            )


def newer_records(store: Store, approved: ApprovedAction) -> list[sqlite3.Row]:
    """Current records of the matter that arrived after the oldest source version this approval rests on,
    and that no weaker source could outrank. One between two approved sources is among them."""
    rows = [document(store, ref.uid, ref.version) for ref in approved.sources]
    known = [row for row in rows if row is not None]
    if not known:
        return []  # `check_sources_current` refuses an approval whose sources do not exist
    newer = store.all(
        "SELECT * FROM documents d WHERE d.org = ? AND d.matter = ? AND d.superseded_by IS NULL "
        "AND d.version = (SELECT MAX(version) FROM documents WHERE uid = d.uid) "
        "AND d.authority >= ? AND d.arrived_seq > ? ORDER BY d.arrived_seq",
        approved.org,
        approved.matter,
        min(row["authority"] for row in known),
        min(row["arrived_seq"] for row in known),
    )
    named = {(ref.uid, ref.version) for ref in approved.sources}
    return [row for row in newer if (row["uid"], row["version"]) not in named]


def differs(store: Store, approved: ApprovedAction, row: sqlite3.Row) -> list[str]:
    rows = [document(store, ref.uid, ref.version) for ref in approved.sources]
    return differences(approved.payload.fields, [r["text"] for r in rows if r is not None], row["text"])


def _approver_saw(
    store: Store, approved: ApprovedAction, approvers: frozenset[str], row: sqlite3.Row
) -> bool:
    """Whether an allowed approver had this version before them when, or before, they approved this action.
    A later approval of something else says nothing about this one."""
    for other in store.all("SELECT * FROM approvals WHERE seq <= ?", approved.seq):
        if other["approver"] in approvers and (other["org"], other["matter"]) == (row["org"], row["matter"]):
            refs = {(s["uid"], s["version"]) for s in json.loads(other["source_versions"])}
            if (row["uid"], row["version"]) in refs:
                return True
    return False


def _check_owner(actor: Scope, approvals: list[ApprovedAction]) -> None:
    # The same answer for "not yours" and "does not exist", so a refusal reveals nothing.
    if not any(visible_to(actor, approval) for approval in approvals):
        raise Refused("not_approved", "no approval exists for this action")


def visible_to(actor: Scope, approval: ApprovedAction) -> bool:
    return actor.permits(approval.org, approval.matter, approval.visibility)


def visibility_of(store: Store, sources: list[SourceRef], floor: str) -> str:
    """Class of something built from these sources. Never looser than any of them, nor than `floor`."""
    rows = [document(store, ref.uid, ref.version) for ref in sources]
    return strictest([floor, *(row["visibility"] for row in rows if row is not None)])


def _effect_body(payload: Payload) -> object:
    if payload.type == "reminder" and set(payload.fields) == {"date"}:
        return payload.fields["date"]
    if payload.type == "task":
        return {**payload.fields, "status": "open"}
    return dict(payload.fields)
