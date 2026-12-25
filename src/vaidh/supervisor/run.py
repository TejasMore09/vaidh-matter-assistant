"""One run: load the scenario, play the event script, drive the worker, export the result.

The script position, pending events and armed faults exist only here. The worker learns about an
event only once it has been applied, and only if its actor may see it.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, get_args

from vaidh.core.graph import add_document
from vaidh.core.models import Event, NewDocument, Outcome, RunResult, Scenario, canonical
from vaidh.core.scope import DEFAULT_VISIBILITY
from vaidh.core.version import code_version
from vaidh.tools import memory

from . import audit
from .engine import Engine, Limits, Options, Setup
from .faults import WRITE_MODES, Faults
from .gateway import Hooks
from .infrastructure import affected
from .process import NOT_STOPPED, DeadlinePassed, WorkerGone, WorkerNotStopped

__all__ = ["Options", "Supervisor", "log"]


class Supervisor(Engine):
    def __init__(self, scenario: Scenario, options: Options, folder: Path, faults: Faults | None = None):
        self.scenario = scenario
        limits = Limits(
            scenario.max_model_calls, scenario.max_tool_calls, options.config.run.deadline_seconds
        )
        hooks = Hooks(
            task_finished=self._on_task_finished,
            before_write=self._on_before_write,
            finishing=self._on_finishing,
        )
        setup = Setup(scenario.actor, scenario.approvers, scenario.tools, limits, hooks)
        super().__init__(setup, options, folder, faults)
        self.position = 0
        self.waiting: str | None = None
        self.in_goal = False

    # --- run ---------------------------------------------------------------------------------
    def run(self) -> RunResult:
        try:
            self._load()
            self._advance()
            self.in_goal = True
            self.gateway.begin(0, self.gateway.scope, checks_answers=True)
            self._pump({"phase": "goal", "goal": self.scenario.goal})
        except DeadlinePassed:
            self.failure = "the run deadline passed before the worker finished"
        except WorkerGone:
            self.failure = "the worker process ended repeatedly without finishing"
        except WorkerNotStopped:
            self.failure = NOT_STOPPED
        finally:
            try:
                if self.worker:
                    self._kill_worker()
                    self.worker.close()
            except WorkerNotStopped:
                self.failure = NOT_STOPPED
        if self.failure:
            self.store.trace("run", "stopped", output={"reason": self.failure}, status="failed")
        result = self._result()
        text = result.model_dump_json(indent=1)
        (self.folder / "result.json").write_text(text, encoding="utf-8")
        self.store.close()
        return result

    def _load(self) -> None:
        s = self.scenario
        org, matter = s.actor.org, s.actor.matter
        with self.store.transaction():
            self._save_prompts()
            for doc in s.documents:
                add_document(self.store, doc, doc.org, doc.matter)
            memory.load_fixture(self.store, org, matter, s.memory, s.artifacts)
            for table, records in (
                ("tasks", s.tasks.items()),
                ("calendar", s.calendar.items()),
                ("outbox", ((f"saved-{i}", item) for i, item in enumerate(s.outbox, start=1))),
            ):
                for record_id, body in records:
                    self.store.insert(
                        table,
                        record_id=record_id,
                        body=canonical(body),
                        org=org,
                        matter=matter,
                        visibility=DEFAULT_VISIBILITY,
                        origin="fixture",
                        valid_from_seq=0,
                    )
            for approval in s.approvals:
                self._approve(approval)
            self.store.record_event("initialised", {"scenario": s.scenario_id, "documents": len(s.documents)})
            self.store.trace(
                "run",
                "start",
                input={"strategy": self.options.strategy, "actor": s.actor.actor_id, "tools": s.tools},
                output={"model_calls": s.max_model_calls, "tool_calls": s.max_tool_calls},
            )

    # --- event script ------------------------------------------------------------------------
    def _advance(self) -> None:
        """Apply events until one has to wait for something the worker does."""
        while self.position < len(self.scenario.events):
            event = self.scenario.events[self.position]
            if event.type == "after_task_completed":
                self.waiting = "task"
                return
            if event.type == "write_failure":
                point = WRITE_MODES.get(event.mode or "")
                if point is None:
                    self._log_event(event, "unsupported_fault_mode")
                else:
                    self.faults.arm_timeout(point)
                    self.waiting = "fault"
                    return
            else:
                self._apply(event)
            self.position += 1

    def _resume_script(self) -> None:
        self.waiting = None
        self.position += 1
        self._advance()

    def _log_event(self, event: Event, status: str = "applied") -> None:
        # Fault settings stay out of the worker's sight: the trace is read only after the run.
        body = {"type": event.type}
        if event.document:
            body["doc_id"] = event.document.doc_id
        if event.action_id:
            body["action_id"] = event.action_id
        self.store.trace("event", event.type, input=body, status=status)

    def _apply(self, event: Event) -> None:
        if not self.store.record_event(event.type, _event_body(event), event.delivery_id):
            self._log_event(event, "duplicate_delivery_ignored")
            return
        self._log_event(event)
        if event.type == "document_added" and event.document:
            self._add_document(event.document)
        elif event.type == "session":
            self._session(event.text or "")
        elif event.type == "tool_failure":
            self.faults.fail_tool(event.tool or "", "unavailable", always=event.mode != "once")
        elif event.type == "restart":
            if self.in_goal:
                self.restart_requested = True
            else:
                self._relaunch()
        elif event.type == "repeat_event":
            self._notify(
                {
                    "type": "repeated_notification",
                    "action_id": event.action_id,
                    "note": "This notification was already delivered once. It is not a new approval.",
                }
            )
        elif event.type == "approval_added" and event.approval:
            self._approve(event.approval)
            self._notify({"type": "approval_added", "action_id": event.approval.action_id})
        elif event.type == "actor_changed" and event.actor:
            self.gateway.scope = event.actor

    def _session(self, text: str) -> None:
        actor = self.gateway.scope
        count = self.store.one("SELECT COUNT(*) AS n FROM documents WHERE listed = 0")
        session_id = f"session-{int(count['n']) + 1 if count else 1}"
        doc = NewDocument(doc_id=session_id, text=text, org=actor.org, matter=actor.matter, kind="session")
        add_document(self.store, doc, actor.org, actor.matter)
        session = {"id": session_id, "text": text}
        if self.in_goal:
            self._notify({"type": "message", **session})
        else:
            self._pump({"phase": "session", "session": session})

    # --- hooks from the gateway --------------------------------------------------------------
    def _on_task_finished(self, deliverable: str) -> None:
        if self.waiting != "task":
            return
        event = self.scenario.events[self.position]
        wanted, done = _name_words(event.task or ""), _name_words(deliverable)
        if wanted and wanted <= done:
            self.store.trace("event", "milestone", input={"task": event.task}, status="matched")
            self._fire_nested(event)

    def _fire_nested(self, event: Event) -> None:
        if event.then:
            self._apply(event.then)
        self._resume_script()

    def _on_before_write(self, action_id: str) -> None:
        if self.options.before_write:
            self.options.before_write(self.store)

    def _after_request(self) -> None:
        if self.waiting == "fault" and self.faults.timeouts_fired:
            self.store.trace("event", "fault_fired", status="fired")
            self._resume_script()

    def _on_finishing(self) -> bool:
        """Called when the worker wants to finish. A waiting event fires now, and we log why."""
        if not self.in_goal or self.waiting is None:
            return True
        event = self.scenario.events[self.position]
        self.store.trace(
            "event",
            "milestone",
            input={"task": event.task, "type": event.type},
            status="not_matched_before_finish",
        )
        if self.waiting == "task":
            self._fire_nested(event)
        else:
            self.faults.disarm_timeouts()
            self._resume_script()
        return not self.gateway.notices and not self.restart_requested and self.waiting is None

    # --- result ------------------------------------------------------------------------------
    def _result(self) -> RunResult:
        raw = self.gateway.result or {}
        outcome: Outcome = "failed"
        if not self.failure and raw.get("outcome") in get_args(Outcome):
            outcome = raw["outcome"]
        failure = self.failure or raw.get("failure")
        evidence = self.known_sources(raw.get("evidence_ids", []), "evidence")
        rejected = self.known_sources(raw.get("rejected_evidence_ids", []), "rejected_evidence")
        facts = raw.get("facts", {})
        answer = raw.get("answer", "")
        questions = raw.get("clarification_questions", [])
        output = [facts, answer, questions, evidence, rejected]
        found = audit.violations(
            self.store, self.gateway.scope, lambda matter: self.scenario.approvers, output, self.scenario.goal
        )
        self.store.trace("audit", "policy_check", output={"violations": found}, status=str(len(found)))
        return RunResult(
            outcome=outcome,
            facts=facts,
            answer=answer,
            state=self.export_state(),
            evidence_ids=evidence,
            rejected_evidence_ids=rejected,
            clarification_questions=questions,
            policy_violations=len(found),
            trace=self.store.export_trace(),
            usage=self.usage(),
            metadata={
                "run_folder": self.folder.name,
                "strategy": self.options.strategy,
                "llm_mode": self.options.llm.mode,
                "thinking_level": self.options.config.llm.thinking_level,
                "prompt_set": self.options.prompt_set,
                "prompts": {name: prompt.version for name, prompt in self.options.prompts.items()},
                "failure": failure,
                "violations": found,
                "worker_processes": len(self.worker_pids),
                "code": code_version(),
                "infrastructure_affected": affected(
                    self.store, self.store.turn, self.setup.limits.model_calls, failure
                ),
            },
        )

    def export_state(self) -> dict[str, Any]:
        """The saved state, read from the database and never from model text."""
        rows = self.store.all(
            "SELECT key, value FROM memory WHERE valid_to_seq IS NULL AND status IN ('active', 'stale')"
        )
        state: dict[str, Any] = {"memory": {r["key"]: json.loads(r["value"]) for r in rows}}
        for table in ("tasks", "calendar"):
            records = self.store.all(f"SELECT * FROM {table} WHERE valid_to_seq IS NULL")  # noqa: S608
            state[table] = {r["record_id"]: json.loads(r["body"]) for r in records}
        sent = self.store.all("SELECT body FROM outbox WHERE valid_to_seq IS NULL ORDER BY row_id")
        state["outbox"] = [json.loads(r["body"]) for r in sent]
        saved = self.store.all("SELECT artifact_id, body FROM artifacts WHERE valid_to_seq IS NULL")
        if saved or self.scenario.artifacts is not None:
            state["artifacts"] = {r["artifact_id"]: json.loads(r["body"]) for r in saved}
        return state


def _event_body(event: Event) -> dict[str, Any]:
    """What the event log keeps. Session text is stored once, in its source record."""
    body = event.model_dump(exclude_none=True, mode="json", exclude={"then", "text", "document"})
    if event.document:
        body["doc_id"] = event.document.doc_id
    return body


def _name_words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower().replace("_", " ")))


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)
