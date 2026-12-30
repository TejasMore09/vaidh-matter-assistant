"""What every run shares, whatever scripts it: the store, the gateway, the worker process, arrivals of
documents and approvals, and the export of saved state.

The benchmark (run.py) and the story (story.py) both build on this, so they cannot differ in their rules.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vaidh.core.catalogue import CATALOGUE
from vaidh.core.config import Config
from vaidh.core.db import Store
from vaidh.core.graph import Arrival, add_document, document
from vaidh.core.models import ApprovalInput, NewDocument, SourceRef, canonical, doc_uid
from vaidh.core.prompts import Prompt
from vaidh.core.scope import Scope
from vaidh.tools import actions
from vaidh.tools.base import ToolSpec
from vaidh.tools.library import Library

from . import writegate
from .faults import Faults, WorkerKilled
from .gateway import Gateway, Hooks, Llm
from .process import WorkerGone, WorkerNotStopped, WorkerProcess


@dataclass
class Options:
    strategy: str
    prompts: dict[str, Prompt]
    config: Config
    llm: Llm
    api_key: str | None = None
    memory: str = "structured"
    # Model for the agent roles, when it is not the one in the config.
    model: str | None = None
    # Tools beyond the standard ones, by name, and the court library they read.
    extra_tools: dict[str, ToolSpec] = field(default_factory=dict)
    library: Library | None = None
    # Active lessons from earlier runs: text, trigger words, source run, and the reason if there is one.
    lessons: list[tuple[str, ...]] = field(default_factory=list)
    # How a legal investigation is carried out: one_shot, iterative or adversarial.
    investigation: str = "iterative"
    # What happens after new documents, before the next request: reactive, proactive or adaptive.
    workflow: str = "adaptive"
    # Name of the prompt set, for the record of the run.
    prompt_set: str = "manual"
    # Off only in the ablation: parts of a request that nothing covers are no longer sent back.
    coverage_check: bool = True
    # Runs just before a write is checked, so tests can deliver a change at the last moment.
    before_write: Callable[[Store], None] | None = None


@dataclass
class Limits:
    model_calls: int
    tool_calls: int
    seconds: float


@dataclass
class Setup:
    """Trusted facts about a run that its script supplies."""

    scope: Scope
    approvers: frozenset[str]
    tools: list[str]
    limits: Limits
    hooks: Hooks = field(default_factory=Hooks)


class Engine:
    def __init__(self, setup: Setup, options: Options, folder: Path, faults: Faults | None = None):
        self.setup = setup
        self.options = options
        self.folder = folder
        self.began = time.monotonic()
        self.deadline = self.began + setup.limits.seconds
        folder.mkdir(parents=True, exist_ok=True)
        self.store = Store(folder / "state.sqlite", folder.name)
        self.faults = faults or Faults()
        self.faults.kill = self._kill_worker
        self.gateway = Gateway(
            store=self.store,
            config=options.config,
            scope=setup.scope,
            approvers=setup.approvers,
            tools=setup.tools,
            max_model_calls=setup.limits.model_calls,
            max_tool_calls=setup.limits.tool_calls,
            faults=self.faults,
            llm=options.llm,
            hooks=setup.hooks,
            model=options.model,
            extra_tools=options.extra_tools,
            library=options.library,
        )
        self.worker: WorkerProcess | None = None
        self.worker_pids: list[int] = []
        self.restart_requested = False
        self.notices: list[dict[str, Any]] = []
        self.last_generation = 0  # the highest number a worker of this run was started with
        self.crashes = 0
        self.failure: str | None = None

    # --- records arriving --------------------------------------------------------------------
    def _save_prompts(self) -> None:
        for name, prompt in self.options.prompts.items():
            self.store.db.execute(
                "INSERT OR IGNORE INTO prompts (module, version, text, status) VALUES (?, ?, ?, 'active')",
                (name, prompt.version, prompt.text),
            )

    def _approve(self, approval: ApprovalInput, scope: Scope | None = None) -> None:
        """Bind the approval to exact source versions: those it names, or else the current ones."""
        scope = scope or self.gateway.scope
        org, matter = scope.org, scope.matter
        sources = []
        for doc_id in approval.source_ids:
            uid = doc_uid(org, matter, doc_id)
            row = self._named_version(uid, approval.source_labels.get(doc_id))
            sources.append(SourceRef(uid=uid, version=row["version"] if row else 0))
            if row:  # the approver has seen this version
                self.store.db.execute(
                    "UPDATE documents SET reviewed = 1 WHERE uid = ? AND version = ?", (uid, row["version"])
                )
        visibility = writegate.visibility_of(self.store, sources, scope.work_class)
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
            visibility=visibility,
            seq=self.store.seq,
        )
        replaced = self._replace_proposals(approval, sources)
        self.store.trace(
            "approval",
            "recorded",
            input={
                "approval_id": approval.approval_id,
                "approver": approval.approver,
                "scope": [[org, matter, visibility]],
            },
            output={
                "action_id": approval.action_id,
                "payload_hash": approval.payload.hash,
                "answers_proposals": replaced,
            },
        )

    def _named_version(self, uid: str, label: str | None) -> Any:
        if label is None:
            return document(self.store, uid)
        return self.store.one("SELECT * FROM documents WHERE uid = ? AND label = ?", uid, label)

    def _replace_proposals(self, approval: ApprovalInput, sources: list[SourceRef]) -> list[str]:
        """An approval answers the waiting proposals of its kind that rest on the same source versions."""
        wanted, answered = {(s.uid, s.version) for s in sources}, []
        for row in self.store.all(
            "SELECT * FROM proposals WHERE valid_to_seq IS NULL AND status = 'proposed' AND type = ?",
            approval.payload.type,
        ):
            built_on = {(s["uid"], s["version"]) for s in json.loads(row["source_versions"])}
            if built_on & wanted and row["payload_hash"] != approval.payload.hash:
                self.store.revise("proposals", row["uid"], status="replaced")
                answered.append(row["uid"])
        return answered

    def _add_document(self, doc: NewDocument) -> Arrival:
        arrival = add_document(self.store, doc, doc.org, doc.matter)
        self.store.trace(
            "graph",
            "document_arrived",
            input={
                "doc_id": doc.doc_id,
                "version": arrival.ref.version,
                "scope": [[doc.org, doc.matter, doc.visibility]],
            },
            output={
                "superseded": arrival.superseded,
                "stale": [f"{node.type}:{node.id}" for node in arrival.stale],
            },
        )
        if not self.gateway.scope.permits(doc.org, doc.matter, doc.visibility):
            return arrival  # the worker is not told that a record it may not read exists
        may = self.gateway.scope.permits
        before = [row for uid in arrival.superseded if (row := document(self.store, uid))]
        replaced = [r["doc_id"] for r in before if may(r["org"], r["matter"], r["visibility"])]
        if arrival.ref.version > 1:
            replaced.append(doc.doc_id)
        here = f"{self.store.turn}:"
        stale = [n.id for n in arrival.stale if n.type == "plan_task" and n.id.startswith(here)]
        self._notify(
            {
                "type": "document_added",
                "doc_id": doc.doc_id,
                "kind": doc.kind,
                "version": arrival.ref.version,
                "replaces": replaced,
                "stale_tasks": [task_id.removeprefix(here) for task_id in stale],
            }
        )
        return arrival

    def _notify(self, notice: dict[str, Any]) -> None:
        self.notices.append(notice)
        self.gateway.notices.append(notice)

    # --- worker ------------------------------------------------------------------------------
    def _kill_worker(self) -> None:
        self._fence()
        if self.worker:
            self.worker.kill()

    def _fence(self) -> None:
        """From here on nothing that any worker started so far still sends is accepted."""
        self.gateway.generation = max(self.gateway.generation, self.last_generation) + 1

    def _launch(self) -> WorkerProcess:
        if self.worker and not self.worker.gone:
            raise WorkerNotStopped("the worker before this one has not ended")
        started = self.store.one("SELECT COUNT(*) AS n FROM trace WHERE kind = 'worker' AND name = 'started'")
        self.last_generation = max(self.last_generation, started["n"] if started else 0)
        self._fence()
        self.last_generation = self.gateway.generation
        while True:
            try:
                self.worker = WorkerProcess(self.options.api_key, self.gateway.generation)
                break
            except WorkerGone:
                self.crashes += 1
                if self.crashes > self.options.config.run.max_worker_restarts:
                    raise
        self.worker_pids.append(self.worker.pid)
        about = {"pid": self.worker.pid, "generation": self.worker.generation}
        self.store.trace("worker", "started", output=about)
        return self.worker

    def _relaunch(self) -> WorkerProcess:
        if self.worker:
            self._kill_worker()
            self.worker.close()
            self.store.trace("worker", "stopped", output={"pid": self.worker.pid})
        return self._launch()

    def _pump(self, start: dict[str, Any], resumed: bool = False) -> None:
        """Serve one worker assignment until it finishes, through any number of restarts."""
        self.gateway.result = None
        worker = self.worker or self._launch()
        worker.send(self._start_message(start, resumed))
        while self.gateway.result is None:
            try:
                message = worker.receive(self.deadline)
                reply = self.gateway.handle(message, worker.generation)
                self.deadline += self.gateway.take_time_lost()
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
        """Called after each worker request, before the worker sees the reply."""

    def _start_message(self, start: dict[str, Any], resumed: bool) -> dict[str, Any]:
        ctx = self.gateway.context()
        run, living = self.options.config.run, self.options.config.workspace
        in_matter = start.get("mode") == "workspace"
        turn = self.store.turn
        # A new or restarted worker remembers nothing, so it gets every notice delivered so far.
        self.gateway.notices.clear()
        return {
            "op": "start",
            "goal": "",
            "mode": "case",
            **start,
            "strategy": self.options.strategy,
            "memory_strategy": self.options.memory,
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
                "coverage_check": self.options.coverage_check,
                "context_chars": living.context_chars if in_matter else run.context_chars,
                "max_retries": living.max_retries if in_matter else self.options.config.llm.max_retries,
                "retry_wait": living.retry_wait if in_matter else 2.0,
                "max_wait": self.options.config.llm.max_wait,
            },
            "resumed": resumed,
            "saved_tasks": [
                {**json.loads(r["body"]), "status": r["status"], "result": json.loads(r["result"] or "null")}
                for r in self.store.all("SELECT * FROM plan_tasks WHERE turn = ? ORDER BY rowid", turn)
            ],
            # Status is deliberately "unknown": the worker must look it up in the ledger.
            "unresolved_actions": [
                r["uid"]
                for r in self.store.all(
                    "SELECT uid FROM proposals WHERE valid_to_seq IS NULL "
                    "AND status IN ('submitted', 'executed') AND turn = ?",
                    turn,
                )
            ]
            if resumed
            else [],
            "history": [
                json.loads(r["body"])
                for r in self.store.all(
                    "SELECT body FROM (SELECT * FROM history WHERE turn = ? ORDER BY n DESC LIMIT ?) "
                    "ORDER BY n",
                    turn,
                    run.history_turns,
                )
            ],
        }

    # --- export ------------------------------------------------------------------------------
    def known_sources(self, ids: list[str], name: str) -> list[str]:
        """Keep only sources that really reached this worker."""
        sessions = {r["doc_id"] for r in self.store.all("SELECT doc_id FROM documents WHERE listed = 0")}
        known = self.gateway.read_sources() | sessions
        claimed = list(dict.fromkeys(ids))
        dropped = [i for i in claimed if i not in known]
        if dropped:
            self.store.trace("audit", name, output={"dropped": dropped}, status="never_read")
        return [i for i in claimed if i in known]

    def usage(self) -> dict[str, Any]:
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
        tools = self.store.one("SELECT COUNT(*) AS n FROM trace WHERE kind = 'tool'")
        return {
            "model_calls": len(counted),
            "replayed_calls": len(calls) - len(counted),
            "tool_calls": int(tools["n"]) if tools else 0,
            "input_tokens": tokens_in,
            "output_tokens": tokens_out,
            "calls_without_token_counts": sum(1 for c in live if c["input_tokens"] is None),
            "model": ", ".join(models) or self.options.model or self.options.config.roles["fast"],
            "elapsed_seconds": round(time.monotonic() - self.began, 3),
            "cost": 0.0,
            "cost_note": "actual spend in USD on the free tier",
            "estimated_paid_cost_usd": estimate,
            "estimate_basis": f"list price on {price.date}, {price.source}" if price else None,
        }
