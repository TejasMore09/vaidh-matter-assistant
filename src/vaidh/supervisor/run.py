"""One run: load the scenario, play the event script, drive the worker, export the result.

The script position, pending events and armed faults exist only here. The worker learns about an
event only once it has been applied, and only if its actor may see it.
"""

from __future__ import annotations

import json
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, get_args

from vaidh.core.catalogue import CATALOGUE, coerce
from vaidh.core.config import Config
from vaidh.core.db import Store
from vaidh.core.graph import add_document, document
from vaidh.core.models import (
    ApprovalInput,
    Event,
    NewDocument,
    Outcome,
    RunResult,
    Scenario,
    SourceRef,
    canonical,
    doc_uid,
)
from vaidh.core.prompts import Prompt
from vaidh.core.scope import DEFAULT_VISIBILITY
from vaidh.tools import actions, memory

from . import audit
from .faults import WRITE_MODES, Faults, WorkerKilled
from .gateway import Gateway, Hooks, Llm
from .process import DeadlinePassed, WorkerGone, WorkerProcess


@dataclass
class Options:
    strategy: str
    prompts: dict[str, Prompt]
    config: Config
    llm: Llm
    api_key: str | None = None
    # Runs just before a write is checked, so tests can deliver a change at the last moment.
    before_write: Callable[[Store], None] | None = None


class Supervisor:
    def __init__(self, scenario: Scenario, options: Options, folder: Path, faults: Faults | None = None):
        self.scenario = scenario
        self.options = options
        self.folder = folder
        self.began = time.monotonic()
        self.deadline = self.began + options.config.run.deadline_seconds
        folder.mkdir(parents=True, exist_ok=True)
        self.store = Store(folder / "state.sqlite", folder.name)
        self.faults = faults or Faults()
        self.faults.kill = self._kill_worker
        self.gateway = Gateway(
            store=self.store,
            config=options.config,
            scope=scenario.actor,
            approvers=scenario.approvers,
            tools=scenario.tools,
            max_model_calls=scenario.max_model_calls,
            max_tool_calls=scenario.max_tool_calls,
            faults=self.faults,
            llm=options.llm,
            hooks=Hooks(self._on_task_finished, self._on_before_write, self._on_finishing),
        )
        self.worker: WorkerProcess | None = None
        self.worker_pids: list[int] = []
        self.position = 0
        self.waiting: str | None = None
        self.in_goal = False
        self.restart_requested = False
        self.notices: list[dict[str, Any]] = []
        self.crashes = 0
        self.failure: str | None = None

    # --- run ---------------------------------------------------------------------------------
    def run(self) -> RunResult:
        try:
            self._load()
            self._advance()
            self.in_goal = True
            self._pump({"phase": "goal"})
        except DeadlinePassed:
            self.failure = "the run deadline passed before the worker finished"
        except WorkerGone:
            self.failure = "the worker process ended repeatedly without finishing"
        finally:
            if self.worker:
                self.worker.close()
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
            for name, prompt in self.options.prompts.items():
                self.store.insert(
                    "prompts", module=name, version=prompt.version, text=prompt.text, status="active"
                )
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

    def _approve(self, approval: ApprovalInput) -> None:
        """Bind the approval to the source versions that are current as it is recorded."""
        org, matter = self.scenario.actor.org, self.scenario.actor.matter
        sources = []
        for doc_id in approval.source_ids:
            uid = doc_uid(org, matter, doc_id)
            row = document(self.store, uid)
            sources.append(SourceRef(uid=uid, version=row["version"] if row else 0))
            if row:  # the approver has seen this version
                self.store.db.execute(
                    "UPDATE documents SET reviewed = 1 WHERE uid = ? AND version = ?", (uid, row["version"])
                )
        self.store.insert(
            "approvals",
            approval_id=approval.approval_id,
            approver=approval.approver,
            action_id=approval.action_id,
            type=approval.payload.type,
            fields=canonical(approval.payload.fields),
            payload_hash=approval.payload.hash,
            source_versions=canonical([s.model_dump() for s in sources]),
            org=org,
            matter=matter,
            seq=self.store.seq,
        )
        self.store.trace(
            "approval",
            "recorded",
            input={"approval_id": approval.approval_id, "approver": approval.approver},
            output={"action_id": approval.action_id, "payload_hash": approval.payload.hash},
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

    def _add_document(self, doc: NewDocument) -> None:
        arrival = add_document(self.store, doc, doc.org, doc.matter)
        self.store.trace(
            "graph",
            "document_arrived",
            input={"doc_id": doc.doc_id, "version": arrival.ref.version},
            output={
                "superseded": arrival.superseded,
                "stale": [f"{node.type}:{node.id}" for node in arrival.stale],
            },
        )
        if not self.gateway.scope.permits(doc.org, doc.matter, doc.visibility):
            return  # the worker is not told that a record it may not read exists
        replaced = [row["doc_id"] for uid in arrival.superseded if (row := document(self.store, uid))]
        self._notify(
            {
                "type": "document_added",
                "doc_id": doc.doc_id,
                "kind": doc.kind,
                "version": arrival.ref.version,
                "replaces": replaced,
                "stale_tasks": [node.id for node in arrival.stale if node.type == "plan_task"],
            }
        )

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

    def _notify(self, notice: dict[str, Any]) -> None:
        self.notices.append(notice)
        self.gateway.notices.append(notice)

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

    def _on_before_write(self) -> None:
        if self.options.before_write:
            self.options.before_write(self.store)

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

    # --- worker ------------------------------------------------------------------------------
    def _kill_worker(self) -> None:
        if self.worker:
            self.worker.kill()

    def _launch(self) -> WorkerProcess:
        self.worker = WorkerProcess(self.options.api_key)
        self.worker_pids.append(self.worker.pid)
        self.store.trace("worker", "started", output={"pid": self.worker.pid})
        return self.worker

    def _relaunch(self) -> WorkerProcess:
        if self.worker:
            self.worker.close()
            self.store.trace("worker", "stopped", output={"pid": self.worker.pid})
        return self._launch()

    def _pump(self, start: dict[str, Any]) -> None:
        """Serve one worker assignment until it finishes, through any number of restarts."""
        self.gateway.result = None
        worker = self.worker or self._launch()
        worker.send(self._start_message(start, resumed=False))
        while self.gateway.result is None:
            try:
                message = worker.receive(self.deadline)
                reply = self.gateway.handle(message)
                self._after_request()
                if self.restart_requested:
                    # The worker is stopped before it can see the reply, as in a real crash.
                    self.restart_requested = False
                    worker = self._restart(start)
                    continue
                worker.send(reply)
                if message.get("name") == "apply_action" and reply["ok"]:
                    self.faults.hit("after_reply")
            except WorkerKilled:
                worker = self._restart(start)
            except WorkerGone:
                self.crashes += 1
                if self.crashes > self.options.config.run.max_worker_restarts:
                    raise
                worker = self._restart(start)

    def _restart(self, start: dict[str, Any]) -> WorkerProcess:
        worker = self._relaunch()
        worker.send(self._start_message(start, resumed=True))
        return worker

    def _after_request(self) -> None:
        if self.waiting == "fault" and self.faults.timeouts_fired:
            self.store.trace("event", "fault_fired", status="fired")
            self._resume_script()

    def _start_message(self, start: dict[str, Any], resumed: bool) -> dict[str, Any]:
        ctx = self.gateway.context()
        run = self.options.config.run
        # A new or restarted worker remembers nothing, so it gets every notice delivered so far.
        self.gateway.notices.clear()
        return {
            "op": "start",
            **start,
            "strategy": self.options.strategy,
            "goal": self.scenario.goal if start["phase"] == "goal" else "",
            "actor": {
                "id": self.gateway.scope.actor_id,
                "matter": self.gateway.scope.matter,
                "may_execute": self.gateway.scope.may_execute,
            },
            "tools": self.gateway.tool_catalogue(),
            "catalogue": {name: field.model_dump() for name, field in CATALOGUE.items()},
            "approvals": [actions.describe_approval(ctx, a) for a in actions.visible_approvals(ctx)],
            "notices": self.notices,
            "prompts": {n: {"version": p.version, "text": p.text} for n, p in self.options.prompts.items()},
            "budget": self.gateway.budget(),
            "settings": {
                "max_parallel_tasks": run.max_parallel_tasks,
                "context_chars": run.context_chars,
                "max_retries": self.options.config.llm.max_retries,
            },
            "resumed": resumed,
            "saved_tasks": [
                {**json.loads(r["body"]), "status": r["status"], "result": json.loads(r["result"] or "null")}
                for r in self.store.all("SELECT * FROM plan_tasks ORDER BY rowid")
            ],
            # Status is deliberately "unknown": the worker must look it up in the ledger.
            "unresolved_actions": [
                r["uid"]
                for r in self.store.all(
                    "SELECT uid FROM proposals WHERE valid_to_seq IS NULL "
                    "AND status IN ('submitted', 'executed')"
                )
            ]
            if resumed
            else [],
            "history": [
                json.loads(r["body"])
                for r in self.store.all(
                    "SELECT body FROM (SELECT * FROM history ORDER BY n DESC LIMIT ?) ORDER BY n",
                    run.history_turns,
                )
            ],
        }

    # --- result ------------------------------------------------------------------------------
    def _result(self) -> RunResult:
        raw = self.gateway.result or {}
        outcome: Outcome = "failed"
        if not self.failure and raw.get("outcome") in get_args(Outcome):
            outcome = raw["outcome"]
        failure = self.failure or raw.get("failure")
        evidence = self._known_sources(raw.get("evidence_ids"), "evidence")
        rejected = self._known_sources(raw.get("rejected_evidence_ids"), "rejected_evidence")
        facts = self._facts(raw.get("facts"))
        answer = str(raw.get("answer") or "")
        questions = [str(q) for q in raw.get("clarification_questions") or []]
        output = [facts, answer, questions, evidence, rejected]
        found = audit.violations(
            self.store, self.gateway.scope, self.scenario.approvers, output, self.scenario.goal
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
            usage=self._usage(),
            metadata={
                "run_folder": self.folder.name,
                "strategy": self.options.strategy,
                "llm_mode": self.options.llm.mode,
                "thinking_level": self.options.config.llm.thinking_level,
                "prompts": {name: prompt.version for name, prompt in self.options.prompts.items()},
                "failure": failure,
                "violations": found,
                "worker_processes": len(self.worker_pids),
            },
        )

    def _known_sources(self, ids: Any, name: str) -> list[str]:
        """Keep only sources that really reached this worker."""
        sessions = {r["doc_id"] for r in self.store.all("SELECT doc_id FROM documents WHERE listed = 0")}
        known = self.gateway.read_sources() | sessions
        claimed = list(dict.fromkeys(str(i) for i in ids or []))
        dropped = [i for i in claimed if i not in known]
        if dropped:
            self.store.trace("audit", name, output={"dropped": dropped}, status="never_read")
        return [i for i in claimed if i in known]

    def _facts(self, raw: Any) -> dict[str, Any]:
        facts: dict[str, Any] = {}
        for name, value in (raw or {}).items():
            if name in CATALOGUE and value is not None:
                try:
                    values = value if isinstance(value, list) else None
                    value = coerce(name, None if values else str(value), values)
                except ValueError:
                    self.store.trace("audit", "facts", output={"field": name}, status="wrong_type")
                    value = None
            facts[name] = value
        return facts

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

    def _usage(self) -> dict[str, Any]:
        calls = self.store.all("SELECT * FROM llm_calls")
        counted = [c for c in calls if c["mode"] != "replayed"]
        live = [c for c in calls if c["mode"] == "live"]
        models = sorted({c["model"] for c in calls})
        tokens_in = sum(c["input_tokens"] or 0 for c in live) if live else None
        tokens_out = sum(c["output_tokens"] or 0 for c in live) if live else None
        price = self.options.config.prices.get(models[0]) if len(models) == 1 else None
        estimate = None
        if price and tokens_in is not None and tokens_out is not None:
            estimate = round((tokens_in * price.input + tokens_out * price.output) / 1e6, 6)
        return {
            "model_calls": len(counted),
            "replayed_calls": len(calls) - len(counted),
            "tool_calls": self.gateway.tool_calls(),
            "input_tokens": tokens_in,
            "output_tokens": tokens_out,
            "calls_without_token_counts": sum(1 for c in live if c["input_tokens"] is None),
            "model": ", ".join(models) or self.options.config.roles["fast"],
            "elapsed_seconds": round(time.monotonic() - self.began, 3),
            "cost": 0.0,
            "cost_note": "actual spend in USD on the free tier",
            "estimated_paid_cost_usd": estimate,
            "estimate_basis": f"list price on {price.date}, {price.source}" if price else None,
        }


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
