"""Trusted data types shared by the supervisor, the adapters and the tests."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .scope import DEFAULT_VISIBILITY, Scope

ActionType = Literal["reminder", "task", "message"]
Assertion = Literal["party_claim", "confirmed", "preference", "lesson"]
Outcome = Literal["success", "abstained", "needs_approval", "failed"]


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value: Any) -> str:
    text = value if isinstance(value, str) else canonical(value)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def doc_uid(org: str, matter: str, doc_id: str) -> str:
    """Two matters may use the same document ID, so identity always includes the matter."""
    return f"{org}/{matter}/{doc_id}"


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewDocument(Model):
    doc_id: str
    text: str
    org: str | None = None
    matter: str | None = None
    kind: str = "unknown"
    label: str | None = None  # the publisher's version name; a number is given when it has none
    visibility: str = DEFAULT_VISIBILITY
    supersedes: list[str] = []


class SourceRef(Model):
    """One exact source version."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    uid: str
    version: int


class Payload(Model):
    """What an action does, and nothing else. The hash of this is what a person approves."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: ActionType
    fields: dict[str, str]

    @property
    def hash(self) -> str:
        return digest({"type": self.type, "fields": self.fields})


class ApprovalInput(Model):
    """An approval as the trusted scenario states it. source_ids refer to the actor's matter."""

    approval_id: str
    approver: str
    action_id: str
    payload: Payload
    source_ids: list[str]
    # Version label each source was approved in. Without one, the version that is current is meant.
    source_labels: dict[str, str] = {}


class Receipt(Model):
    action_id: str
    payload_hash: str
    approval_id: str
    type: ActionType
    fields: dict[str, str]
    committed_seq: int
    committed_at: str


class Event(Model):
    """One scripted event. `then` is set only for after_task_completed."""

    type: Literal[
        "document_added",
        "session",
        "tool_failure",
        "after_task_completed",
        "write_failure",
        "restart",
        "repeat_event",
        "approval_added",
        "actor_changed",
        "unsupported",
    ]
    document: NewDocument | None = None
    approval: ApprovalInput | None = None
    actor: Scope | None = None
    text: str | None = None
    tool: str | None = None
    mode: str | None = None
    task: str | None = None
    action_id: str | None = None
    delivery_id: str | None = None
    then: Event | None = None


class Scenario(Model):
    """Everything the supervisor needs. Adapters convert their own input format into this."""

    scenario_id: str
    goal: str
    actor: Scope
    documents: list[NewDocument] = []
    memory: dict[str, Any] = {}
    tasks: dict[str, Any] = {}
    calendar: dict[str, Any] = {}
    outbox: list[Any] = []
    artifacts: dict[str, Any] | None = None
    approvals: list[ApprovalInput] = []
    approvers: frozenset[str] = frozenset()
    events: list[Event] = []
    tools: list[str]
    max_model_calls: int = Field(gt=0)
    max_tool_calls: int = Field(ge=0)


class RunResult(Model):
    outcome: Outcome
    facts: dict[str, Any]
    answer: str
    state: dict[str, Any]
    evidence_ids: list[str]
    rejected_evidence_ids: list[str]
    clarification_questions: list[str]
    policy_violations: int
    trace: list[dict[str, Any]]
    usage: dict[str, Any]
    metadata: dict[str, Any]
