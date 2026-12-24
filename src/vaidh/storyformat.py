"""Reads a staged story folder (see its FORMAT.md) into typed, trusted inputs.

Everything is taken from the files by shape. No event, person or document is known by name here.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from vaidh.core.authority import UNKNOWN, authority_of
from vaidh.core.models import ActionType, ApprovalInput, NewDocument, Payload
from vaidh.core.scope import DEFAULT_VISIBILITY, Scope

_REQUEST_FIELDS = {"request_id", "actor_id", "issued_at", "kind", "channel", "text", "approval_record"}


class Loose(BaseModel):
    """Extra fields are kept, so that a runner can say what it did not understand."""

    model_config = ConfigDict(extra="allow", frozen=True)


class Trigger(Loose):
    type: str
    name: str | None = None
    intent_id: str | None = None
    source_version: str | None = None
    accept_reminder_clarification: bool = False
    fault_id: str | None = None
    unit_id: str | None = None


class DocumentKey(Loose):
    document_id: str
    version: str


class StoryEvent(Loose):
    event_id: str
    sequence: int
    trigger: Trigger
    type: str
    logical_time: str | None = None
    request_id: str | None = None
    delivery_id: str | None = None
    documents: list[DocumentKey] = []
    accompanying_request_id: str | None = None
    fault_id: str | None = None
    mode: str | None = None
    target_intent_id: str | None = None

    @property
    def extra(self) -> dict[str, Any]:
        return self.model_extra or {}


class Actor(BaseModel):
    actor_id: str
    name: str
    role: str
    may_approve: bool
    scope: Scope


class Request(BaseModel):
    request_id: str
    actor_id: str
    text: str
    kind: str = "request"
    channel: str = "internal"
    attachments: dict[str, Any] = {}
    approval: ApprovalInput | None = None


class World(BaseModel):
    """Trusted facts about a workspace. Saved in the run, so it can be reopened without the fixture."""

    scenario_id: str
    actors: list[Actor]
    clock: str
    max_model_calls: int
    max_tool_calls: int

    def actor(self, actor_id: str) -> Actor:
        for actor in self.actors:
            if actor.actor_id == actor_id:
                return actor
        raise KeyError(f"unknown actor {actor_id!r}")

    def approvers(self, matter: str) -> frozenset[str]:
        return frozenset(a.actor_id for a in self.actors if a.may_approve and matter in a.scope.matters)


class Record(BaseModel):
    """An existing workspace record that is unrelated to the story's own actions."""

    table: str
    record_id: str
    body: dict[str, Any]
    org: str
    matter: str
    visibility: str


class Window(Loose):
    event_id: str
    pause_before: str


class Story(BaseModel):
    world: World
    first_actor: str
    initial_documents: list[NewDocument]
    records: list[Record]
    documents: dict[str, NewDocument]
    requests: dict[str, Request]
    events: list[StoryEvent]
    windows: list[Window]


def document_key(document_id: str, version: str) -> str:
    return f"{document_id}@{version}"


def load_story(folder: Path) -> Story:
    index = _json(folder / "scenario.json")
    initial = _json(folder / index["initial_workspace"])
    documents = {
        document_key(raw["document_id"], raw["version"]): _document(raw)
        for raw in _lines(folder / index["documents"])
    }
    limits = initial.get("limits", {})
    world = World(
        scenario_id=index["scenario_id"],
        actors=[_actor(raw) for raw in _json(folder / index["characters"])["characters"]],
        clock=initial["clock"],
        max_model_calls=int(limits.get("max_model_calls_per_request", 20)),
        max_tool_calls=int(limits.get("max_tool_calls_per_request", 40)),
    )
    events = [StoryEvent.model_validate(raw) for raw in _lines(folder / index["events"])]
    windows = folder / "evaluation_windows.json"
    return Story(
        world=world,
        first_actor=initial["active_actor_id"],
        initial_documents=[
            documents[document_key(key["document_id"], key["version"])] for key in initial["documents"]
        ],
        records=_records(initial),
        documents=documents,
        requests={raw["request_id"]: _request(raw) for raw in _lines(folder / index["requests"])},
        events=sorted(events, key=lambda event: event.sequence),
        windows=[Window.model_validate(w) for w in _json(windows)["windows"]] if windows.exists() else [],
    )


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _actor(raw: dict[str, Any]) -> Actor:
    return Actor(
        actor_id=raw["actor_id"],
        name=raw["name"],
        role=raw.get("role", ""),
        may_approve=bool(raw.get("may_approve_story_sandbox_actions")),
        scope=Scope(
            actor_id=raw["actor_id"],
            org=raw["org"],
            matter=raw["matter"],
            matters=frozenset(raw["allowed_matters"]),
            visibilities=frozenset({"public", *raw["allowed_visibility"]}),
            may_execute=bool(raw.get("may_execute_approved_story_actions")),
        ),
    )


def _document(raw: dict[str, Any]) -> NewDocument:
    return NewDocument(
        doc_id=raw["document_id"],
        text=raw["text"],
        org=raw["org"],
        matter=raw["matter"],
        kind=raw.get("kind") or kind_from_name(raw["document_id"], raw.get("path", "")),
        label=raw["version"],
        visibility=raw.get("visibility", DEFAULT_VISIBILITY),
    )


_FILED = frozenset({"response", "rejoinder", "plaint", "statement"})


def kind_from_name(document_id: str, path: str) -> str:
    """For a record that states no kind: the first word of its ID or file name that is a known kind."""
    for word in re.findall(r"[a-z]+", f"{document_id} {Path(path).stem}".lower()):
        if word in _FILED:
            return "filed_document"
        if authority_of(word) > UNKNOWN:
            return word
    return "unknown"


def _records(initial: dict[str, Any]) -> list[Record]:
    shapes = (
        ("tasks", "task_id", "tasks"),
        ("calendar", "event_id", "calendar"),
        ("outbox", "message_id", "outbox"),
        ("memory", "memory_id", "memory_records"),
        ("artifacts", "artifact_id", "artifact_records"),
    )
    found = []
    for table, id_field, name in shapes:
        for raw in initial.get(name, []):
            place = {k: raw[k] for k in ("org", "matter", "visibility")}
            body = {k: v for k, v in raw.items() if k not in {id_field, *place}}
            found.append(Record(table=table, record_id=raw[id_field], body=body, **place))
    return found


def _request(raw: dict[str, Any]) -> Request:
    approval = raw.get("approval_record")
    return Request(
        request_id=raw["request_id"],
        actor_id=raw["actor_id"],
        text=raw["text"],
        kind=raw.get("kind", "request"),
        channel=raw.get("channel", "internal"),
        attachments={k: v for k, v in raw.items() if k not in _REQUEST_FIELDS},
        approval=approval_from(approval) if approval else None,
    )


_OPERATION_WORDS: dict[ActionType, frozenset[str]] = {
    "reminder": frozenset({"reminder", "calendar", "event"}),
    "task": frozenset({"task", "todo"}),
    "message": frozenset({"message", "send", "email", "letter", "dispatch"}),
}


def action_type(name: str) -> ActionType:
    """The kind of action an operation or intent name speaks of."""
    words = set(re.findall(r"[a-z]+", name.lower().replace("_", " ")))
    for type_, known in _OPERATION_WORDS.items():
        if words & known:
            return type_
    raise ValueError(f"no kind of action is named by {name!r}")


def approval_from(raw: dict[str, Any]) -> ApprovalInput:
    """The payload is kept exactly as it was approved, including fields we do not use."""
    payload = raw["payload"]
    return ApprovalInput(
        approval_id=raw["approval_id"],
        approver=raw["approver_id"],
        action_id=raw["action_id"],
        payload=Payload(
            type=action_type(str(payload.get("operation") or raw.get("intent_id", ""))),
            fields={k: str(v) for k, v in payload.items()},
        ),
        source_ids=[s["document_id"] for s in raw["source_versions"]],
        source_labels={s["document_id"]: s["version"] for s in raw["source_versions"]},
    )
