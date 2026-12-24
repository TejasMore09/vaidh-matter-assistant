"""Replays a staged story: delivers each event when its trigger holds, and never before.

The cursor, waiting faults and the clock live in the run database, outside the worker. If a trigger
does not come true within the limits, the run stops and says what is unfinished. Nothing is skipped.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from vaidh.core.authority import COURT
from vaidh.core.deliverables import reaches
from vaidh.core.graph import Arrival, document
from vaidh.core.models import SourceRef
from vaidh.storyformat import Story, StoryEvent, Trigger, action_type, document_key
from vaidh.tools.base import ToolError

from . import writegate
from .engine import Options
from .faults import WRITE_MODES
from .living import Living
from .windows import REVIEW

DELIVERIES = {"deliver_request", "redeliver_request", "add_documents", "worker_restart", "tool_fault"}
EVENT_TYPES = DELIVERIES | {"tool_result_override"}
TRIGGERS = {
    "start",
    "milestone",
    "proposal_ready",
    "before_tool_write",
    "before_unit_return",
    "after_fault",
    "previous_event_applied",
}


class Paused(Exception):
    """The next event belongs inside the running request, but the run was asked to stop before it."""


class StoryRunner(Living):
    def __init__(self, story: Story, options: Options, folder: Path, windows: bool = False) -> None:
        super().__init__(story.world, options, folder)
        self.story = story
        self.windows = {w.event_id: w for w in story.windows} if windows else {}
        self.stalled: str | None = None
        self.until: str | None = None
        self.snapshots = 0
        self.arrivals: list[Arrival] = []

    # --- the run -----------------------------------------------------------------------------
    @property
    def position(self) -> int:
        return int(self.store.load_state("position", 0))

    @property
    def event(self) -> StoryEvent | None:
        """The next event that has not been applied."""
        return self.story.events[self.position] if self.position < len(self.story.events) else None

    def play(self, until: str | None = None) -> dict[str, Any]:
        """Run to the end, to a named event, or to the first trigger that does not come true."""
        self.until = until
        if self.store.seq == 0:
            self.load_story(self.story)
        else:
            self.reopen_failed()
            saved = self.store.load_state("options", {})
            if saved.get("workflow") != self.options.workflow:
                self.store.save_state("options", {**saved, "workflow": self.options.workflow})
        self.use_lessons()
        while True:
            row = self.pending()
            if row is not None:
                try:
                    self.serve(row)
                except Paused:  # the request stays unfinished and continues when the run is resumed
                    self._drop_worker()
                    self.store.turn = 0
                    break
                self._save_point("served")
                continue
            if self._stop_here() or self.event is None:
                break
            if not self._advance():
                self.stalled = self.stalled or self._why_not(self.event)
                break
        return self._report()

    def _advance(self) -> bool:
        """Apply the next event if its trigger holds, and every event that follows at once."""
        applied = False
        while (event := self.event) and self.stalled is None and self._holds(event.trigger, applied):
            self._apply(event)
            applied = True
            if self._stop_here():
                break
        return applied

    def _stop_here(self) -> bool:
        return self.until is not None and self._last_id() == self.until

    # --- triggers ----------------------------------------------------------------------------
    def _holds(self, trigger: Trigger, just_applied: bool) -> bool:
        """Only called when no request is running, except for events that follow one just applied."""
        if trigger.type == "previous_event_applied":
            return True
        if trigger.type == "start":
            return self.position == 0
        if trigger.type == "after_fault":
            return trigger.fault_id in self.store.load_state("faults_fired", [])
        if just_applied or self.pending() is not None:
            return False  # these two depend on finished work
        if trigger.type == "milestone":
            return self._reached(trigger.name or "")
        if trigger.type == "proposal_ready":
            return self._proposal_ready(trigger)
        return False

    def _since_last_event(self) -> list[dict[str, Any]]:
        """Results of the requests finished since the last event was applied. A window is no request."""
        rows = self.store.all(
            "SELECT * FROM turns WHERE status = 'finished' AND finished_seq = ? AND kind <> ?",
            self.store.seq,
            REVIEW,
        )
        return [{**json.loads(r["result"]), "turn": r["turn"]} for r in rows]

    def _reached(self, milestone: str) -> bool:
        for result in self._since_last_event():
            for done in result["deliverables"]:
                if reaches(milestone, done["name"], done["revised"]):
                    self.store.trace(
                        "event",
                        "milestone",
                        input={"scope": [], "milestone": milestone},
                        output={"request": result["turn"], **done},
                        status="reached",
                    )
                    return True
        return False

    def _proposal_ready(self, trigger: Trigger) -> bool:
        """A waiting proposal of the named kind on the named court source version, or, where the event
        allows it, a question about that action asked after that version was read."""
        for row in self.store.all(
            "SELECT * FROM proposals WHERE valid_to_seq IS NULL AND status = 'proposed'"
        ):
            refs = [SourceRef.model_validate(s) for s in json.loads(row["source_versions"])]
            if row["type"] == action_type(trigger.intent_id or "") and self._rests_on(
                refs, trigger.source_version
            ):
                self._note_ready(trigger, {"proposal": row["uid"]})
                return True
        if not trigger.accept_reminder_clarification:
            return False
        kind = re.compile(rf"\b{action_type(trigger.intent_id or '')}", re.I)
        for result in self._since_last_event():
            asked = [q for q in result["clarification_questions"] if kind.search(q)]
            if asked and self._was_read(result["turn"], trigger.source_version):
                self._note_ready(trigger, {"clarification": asked[0]})
                return True
        return False

    def _note_ready(self, trigger: Trigger, found: dict[str, str]) -> None:
        asked = {"scope": [], "intent": trigger.intent_id, "source_version": trigger.source_version}
        self.store.trace("event", "proposal_ready", input=asked, output=found, status="reached")

    def _rests_on(self, refs: list[SourceRef], label: str | None) -> bool:
        rows = [document(self.store, ref.uid, ref.version) for ref in refs]
        return any(r and r["authority"] == COURT and label in {None, r["label"]} for r in rows)

    def _was_read(self, turn: int, label: str | None) -> bool:
        rows = self.store.all(
            "SELECT d.label FROM edges e JOIN documents d ON d.uid = e.parent_id "
            "AND d.version = e.parent_version "
            "WHERE e.child_type = 'turn' AND e.child_id = ? AND d.authority = ?",
            str(turn),
            COURT,
        )
        return any(label in {None, r["label"]} for r in rows)

    def _why_not(self, event: StoryEvent | None) -> str:
        assert event  # noqa: S101
        wanted = event.trigger.name or event.trigger.intent_id or event.trigger.fault_id or ""
        return f"{event.event_id} waits for {event.trigger.type} {wanted}".strip() + ", which did not happen"

    # --- events ------------------------------------------------------------------------------
    def _apply(self, event: StoryEvent) -> None:
        if event.type not in EVENT_TYPES or event.trigger.type not in TRIGGERS:
            self.stalled = (
                f"{event.event_id} has an unsupported type or trigger: {event.type}, {event.trigger.type}"
            )
            return
        body = {"event_id": event.event_id, "type": event.type, "logical_time": event.logical_time}
        body |= {k: v for k in ("request_id", "delivery_id") if (v := getattr(event, k))}
        with self.store.transaction():
            if event.logical_time:
                self.store.save_state("clock", event.logical_time)
            self.store.record_event(event.type, body)
            self.store.save_state("position", self.position + 1)
            self.arrivals = []
            status = getattr(self, f"_on_{event.type}")(event) or "applied"
            shown = {**body, "scope": self._concerns(event)}
            self.store.trace("event", event.type, input=shown, status=status)
            review = None
            if event.event_id in self.windows:
                person = self.last_active(self.world.actors[0].actor_id)
                review = self.open_window(event.event_id, self.arrivals, person)
            if event.accompanying_request_id:  # it waits in the queue until the window has closed
                self._queue(event.accompanying_request_id, None)
        self._save_point("event")
        if event.event_id in self.windows:
            self._save_point("window")
            if review is not None:
                self.serve_window(review)
            self._save_point("closed")

    def _concerns(self, event: StoryEvent) -> list[list[str]]:
        """Whose event this is. A person outside this scope never sees it, not even in the trace."""
        named = [event.request_id] if event.request_id else []
        scopes = [self.world.actor(self.story.requests[r].actor_id).scope for r in named]
        docs = [self.story.documents[document_key(d.document_id, d.version)] for d in event.documents]
        found = [[s.org, s.matter, s.work_class] for s in scopes]
        found += [[str(d.org), str(d.matter), d.visibility] for d in docs]
        return found or [["", "", "supervisor only"]]

    def _on_deliver_request(self, event: StoryEvent) -> str | None:
        return self._queue(event.request_id or "", event.delivery_id)

    _on_redeliver_request = _on_deliver_request

    def _queue(self, request_id: str, delivery_id: str | None) -> str | None:
        turn = self.deliver(self.story.requests[request_id], delivery_id)
        return None if turn else "duplicate_delivery_ignored"

    def _on_add_documents(self, event: StoryEvent) -> None:
        for key in event.documents:
            doc = self.story.documents[document_key(key.document_id, key.version)]
            self.arrivals.append(self._add_document(doc))

    def _on_worker_restart(self, event: StoryEvent) -> None:
        if self.store.turn:
            self.restart_requested = True
        else:
            self._relaunch()

    def _on_tool_fault(self, event: StoryEvent) -> str | None:
        fault = {"fault_id": event.fault_id, "mode": event.mode, "intent": event.target_intent_id}
        unit = event.extra.get("target_unit_id") or event.extra.get("unit_id")
        if event.mode not in WRITE_MODES and not unit:
            self.stalled = f"{event.event_id} has an unsupported fault mode: {event.mode}"
            return "unsupported"
        self.store.save_state("faults_waiting", [*self._waiting(), {**fault, "unit": unit}])
        return "armed"

    def _on_tool_result_override(self, event: StoryEvent) -> str | None:
        extra = event.extra
        unit = extra.get("target_unit_id") or extra.get("unit_id") or event.trigger.unit_id
        result = next(
            (extra[k] for k in ("result", "tool_result", "synthetic_result", "override") if k in extra), None
        )
        if unit is None or result is None:
            self.stalled = f"{event.event_id} names no unit or no result to substitute"
            return "unsupported"
        saved = {"unit": unit, "result": result, "document_id": extra.get("document_id")}
        self.store.save_state("overrides", [*self.store.load_state("overrides", []), saved])
        return "armed"

    # --- faults ------------------------------------------------------------------------------
    def _waiting(self) -> list[dict[str, Any]]:
        return self.store.load_state("faults_waiting", [])

    def _on_before_write(self, action_id: str) -> None:
        super()._on_before_write(action_id)
        event = self.event
        if event and event.trigger.type == "before_tool_write" and self._is_write(event.trigger, action_id):
            if self._stop_here():
                raise Paused(event.event_id)
            self._apply(event)
            self._advance_after()
        kind = self._kind_of(action_id)
        for fault in self._waiting():
            if not fault["unit"] and action_type(fault["intent"] or kind) == kind:
                self.faults.arm_timeout(WRITE_MODES[fault["mode"]])

    def _advance_after(self) -> None:
        """Events that follow at once are applied before the worker continues."""
        while (
            self._last_id() != self.until
            and (event := self.event)
            and self.stalled is None
            and self._holds(event.trigger, True)
        ):
            self._apply(event)

    def _kind_of(self, action_id: str) -> str:
        row = self.store.current("proposals", action_id)
        return row["type"] if row else ""

    def _is_write(self, trigger: Trigger, action_id: str) -> bool:
        if self._kind_of(action_id) != action_type(trigger.intent_id or ""):
            return False
        approvals = writegate.approvals_for(self.store, action_id)
        return any(self._rests_on(a.sources, trigger.source_version) for a in approvals)

    def _after_request(self) -> None:
        """A write fault has just fired: note it, and apply the events that wait for it."""
        if not self.faults.timeouts_fired:
            return
        fired = {point for point in self.faults.timeouts_fired}
        self.faults.timeouts_fired.clear()
        done = [f for f in self._waiting() if WRITE_MODES.get(f["mode"]) in fired]
        self.store.save_state("faults_waiting", [f for f in self._waiting() if f not in done])
        earlier = self.store.load_state("faults_fired", [])
        self.store.save_state("faults_fired", [*earlier, *(f["fault_id"] for f in done)])
        hidden = {"scope": [["", "", "supervisor only"]], "faults": [f["fault_id"] for f in done]}
        self.store.trace("event", "fault_fired", input=hidden, status="fired")
        if self.event and self.event.trigger.type == "after_fault":
            self._advance_after()
        self._save_point("write")

    def _on_unit_result(self, name: str, data: dict[str, Any]) -> dict[str, Any]:
        """Runs after a library unit answered and before the worker receives the answer."""
        unit = name.removeprefix("unit_")
        event = self.event
        if event and event.trigger.type == "before_unit_return" and event.trigger.unit_id in {None, unit}:
            if self._stop_here():
                raise Paused(event.event_id)
            self._apply(event)
            self._advance_after()
        for fault in self._waiting():
            if fault["unit"] == unit:
                self.store.save_state("faults_waiting", [f for f in self._waiting() if f != fault])
                earlier = self.store.load_state("faults_fired", [])
                self.store.save_state("faults_fired", [*earlier, fault["fault_id"]])
                raise ToolError("unavailable", f"{name} failed: {fault['mode']}")
        for override in self.store.load_state("overrides", []):
            if override["unit"] == unit and override["document_id"] in {None, data.get("document_id")}:
                rest = [o for o in self.store.load_state("overrides", []) if o != override]
                self.store.save_state("overrides", rest)
                self.store.trace("event", "unit_result_replaced", input={"unit": unit}, status="synthetic")
                replaced = override["result"]
                return replaced if isinstance(replaced, dict) else {**data, "data": replaced}
        return data

    # --- snapshots ---------------------------------------------------------------------------
    def _last_id(self) -> str | None:
        return self.story.events[self.position - 1].event_id if self.position else None

    def _save_point(self, why: str) -> None:
        self.snapshots = max(self.snapshots, len(list((self.folder / "snapshots").glob("*.json")))) + 1
        self.snapshot(f"{self.snapshots:02d}-{self._last_id() or 'start'}-{why}")

    # --- report ------------------------------------------------------------------------------
    def _report(self) -> dict[str, Any]:
        left = [e.event_id for e in self.story.events[self.position :]]
        status = "completed" if not left else "stopped_as_asked" if self._stop_here() else "stalled"
        unfinished = [
            {
                "request": r["request_id"],
                "status": r["status"],
                "failure": json.loads(r["result"] or "{}").get("failure"),
            }
            for r in self.store.all("SELECT * FROM turns WHERE status <> 'finished' ORDER BY turn")
        ]
        report = {
            "run": self.folder.name,
            "status": status,
            "reason": self.stalled,
            "last_event": self._last_id(),
            "events_not_applied": left,
            "unfinished_requests": unfinished,
            "code": self.store.load_state("code", []),
            "requests": [
                {k: r[k] for k in ("turn", "request_id", "actor_id", "status", "outcome", "visibility")}
                | {
                    "infrastructure_affected": json.loads(r["result"] or "{}").get(
                        "infrastructure_affected", []
                    )
                }
                for r in self.store.all("SELECT * FROM turns ORDER BY turn")
            ],
            "trace_chain_intact": self.store.verify_trace() is None,
            "usage": self.usage(),
        }
        self.store.trace(
            "run", "stopped", input={"scope": []}, output={"status": status, "reason": self.stalled}
        )
        self._save_point("end")
        (self.folder / "story.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n"
        )
        return report
