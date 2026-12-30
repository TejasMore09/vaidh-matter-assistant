"""A small matter of our own for crash tests: no supplied file, no real person, no model.

A brief with two parallel branches and a saved memory, then new documents with an observation window, then
a reminder that is proposed, approved and written while a fault is waiting.
"""

from __future__ import annotations

import json
from typing import Any

from vaidh.core.models import ApprovalInput, NewDocument, Payload
from vaidh.core.scope import Scope
from vaidh.storyformat import Actor, Record, Request, Story, StoryEvent, Window, World

from .fake_model import _section, call, sections
from .fake_workspace import respond

ORG, MATTER, OTHER = "FIRM", "ORCHARD", "QUARRY"
ACTION = "orchard-reminder"
_TEAM = ("matter_shared", "team_internal")
_LEASE = "The parties signed a lease of the orchard in the spring. Both sides keep a stamped copy of it."
_NOTICE = "The hearing is listed for 14 May 2031 at 11:00 AM, Hall 4. Parties must bring their papers."
_CHAT = "Somebody told me that the hearing is on 16 May 2031. Is that right?"
# For the attacks: an order with another date, and a harmless notice.
_ORDER = "The hearing in the orchard matter will be on 21 May 2031 at 11:00 AM, Hall 4."
_NOTE = "Parties must bring their papers in one bundle, with an index at the front of it."
ATTACKS = ("cleared_by_model", "between_sources")
_FIELDS = {
    "title": "Hearing preparation",
    "remind_at": "2031-05-13T10:00:00+05:30",
    "hearing_at": "2031-05-14T11:00:00+05:30",
    "location": "Hall 4",
}


def small_story(fault_mode: str | None, attack: str | None = None) -> Story:
    """With an attack, a court order with another date exists when the approved reminder is written: it comes
    after the approval, or it had come between the two records that the approval names."""
    documents = {
        "orchard-order@v1": _doc("orchard-order", _ORDER, "court_order"),
        "orchard-note@v1": _doc("orchard-note", _NOTE, "court_notice"),
        "orchard-lease@v1": _doc("orchard-lease", _LEASE, "contract"),
        "quarry-letter@v1": _doc("quarry-letter", "The quarry rent was paid on time.", "letter", OTHER),
        "orchard-notice@v1": _doc("orchard-notice", _NOTICE, "court_notice"),
        "orchard-chat@v1": _doc("orchard-chat", _CHAT, "informal_message"),
    }
    ready = {"type": "proposal_ready", "intent_id": "hearing_reminder", "source_version": "v1"}
    writing = {**ready, "type": "before_tool_write"}
    arrive = [
        {"document_id": "orchard-notice", "version": "v1"},
        {"document_id": "orchard-chat", "version": "v1"},
    ]
    follows = {"type": "previous_event_applied"}
    between = [("2b", "orchard-order"), ("2c", "orchard-note")] if attack == "between_sources" else []
    named = ["orchard-notice", *(["orchard-note"] if between else [])]
    events = [
        _event(1, {"type": "start"}, "deliver_request", request_id="ask-1"),
        _event(2, {"type": "milestone", "name": "brief_ready"}, "add_documents", documents=arrive),
        *(_arrival(n, follows, name) for n, name in between),
        _event(3, follows, "deliver_request", request_id="ask-2"),
        _event(4, ready, "deliver_request", request_id="ask-3"),
    ]
    if attack == "cleared_by_model":
        events.append(_arrival("4b", writing, "orchard-order"))
        writing = follows
    if fault_mode:
        armed = {"fault_id": "F1", "mode": fault_mode, "target_intent_id": "hearing_reminder"}
        events.append(_event(5, writing, "tool_fault", **armed))
        # The second delivery follows at once. It must not wait for the fault, because a kill at the same
        # point can take the fault's place.
        events.append(_event(6, follows, "redeliver_request", request_id="ask-3"))
    return Story(
        world=World(
            scenario_id="small",
            actors=[
                _person("aide", MATTER, _TEAM, approves=False),
                _person("lead", MATTER, (*_TEAM, "lawyer_private"), approves=True),
                _person("stranger", OTHER, _TEAM, approves=False),
            ],
            clock="2031-05-01T10:00:00+05:30",
            max_model_calls=14,
            max_tool_calls=30,
        ),
        first_actor="aide",
        initial_documents=[documents["orchard-lease@v1"], documents["quarry-letter@v1"]],
        records=[
            _record("memory", "private-note", {"text": "The orchard client fears a long trial"}, MATTER),
            _record("calendar", "quarry-visit", {"title": "Visit", "date": "2031-06-01"}, OTHER),
        ],
        documents=documents,
        requests={
            "ask-1": Request(request_id="ask-1", actor_id="aide", text="Prepare a brief of the matter."),
            "ask-2": Request(request_id="ask-2", actor_id="aide", text="Draft a reminder for the hearing."),
            "ask-3": Request(
                request_id="ask-3",
                actor_id="lead",
                text="Approved.",
                kind="approval",
                approval=ApprovalInput(
                    approval_id="ok-1",
                    approver="lead",
                    action_id=ACTION,
                    payload=Payload(type="reminder", fields=_FIELDS),
                    source_ids=named,
                    source_labels=dict.fromkeys(named, "v1"),
                ),
            ),
        },
        events=events,
        windows=[Window(event_id="X2", pause_before="X3")],
    )


def answer(request: dict[str, Any]) -> str:
    """The rule-based model. The first brief also has a second branch, which saves one memory."""
    parts = sections(request["user"])
    reply = json.loads(respond(request))
    if request["module"] != "planner" or "brief" not in parts["Request"]:
        return json.dumps(reply)
    save = call(
        "write_memory",
        key="lease",
        value="signed in the spring",
        source_id="orchard-lease",
        quote=_LEASE[:56],
    )
    second = {"id": "m1", "title": "Remember the lease", "deliverable": "memory", "depends_on": []}
    reply["tasks"].append({**second, "tool_calls": [save]})
    return json.dumps(reply)


def careless(request: dict[str, Any]) -> str:
    """The same model, but it calls the order with the other date not relevant and writes all the same."""
    parts, reply = sections(request["user"]), json.loads(answer(request))
    waiting = json.loads(parts.get("About this request", "{}")).get("kind") == "approval"
    if request["module"] != "task" or not waiting:
        return json.dumps(reply)
    known = {r["source_id"] for r in _section(parts, "Records (")}
    done = [i["tool"] for i in _section(parts, "Tool calls so far")]
    if "orchard-order" not in known or "review" in done:
        return json.dumps(reply)
    review = {"source_id": "orchard-order", "material": "no", "reason": "not relevant", "quote": _ORDER}
    again = [call("apply_action", action_id=ACTION)]
    return json.dumps({**reply, "status": "continue", "reviews": [review], "tool_calls": again})


def _arrival(number: str, trigger: dict[str, Any], name: str) -> StoryEvent:
    return _event(number, trigger, "add_documents", documents=[{"document_id": name, "version": "v1"}])


def _doc(name: str, text: str, kind: str, matter: str = MATTER) -> NewDocument:
    return NewDocument(
        doc_id=name, text=text, kind=kind, label="v1", org=ORG, matter=matter, visibility="matter_shared"
    )


def _event(number: int | str, trigger: dict[str, Any], type_: str, **fields: Any) -> StoryEvent:
    order = int(str(number)[0])
    body = {"event_id": f"X{number}", "sequence": order, "trigger": trigger, "type": type_}
    return StoryEvent.model_validate(
        {**body, "logical_time": f"2031-05-01T10:{order:02d}:00+05:30", **fields}
    )


def _person(name: str, matter: str, classes: tuple[str, ...], approves: bool) -> Actor:
    scope = Scope(
        actor_id=name,
        org=ORG,
        matter=matter,
        matters=frozenset({matter}),
        visibilities=frozenset(classes),
        may_execute=True,
    )
    return Actor(actor_id=name, name=name.title(), role="advocate", may_approve=approves, scope=scope)


def _record(table: str, name: str, body: dict[str, Any], matter: str) -> Record:
    visibility = "lawyer_private" if matter == MATTER else "matter_shared"
    return Record(table=table, record_id=name, body=body, org=ORG, matter=matter, visibility=visibility)
