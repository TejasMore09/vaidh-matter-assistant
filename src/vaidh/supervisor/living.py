"""A matter that lives across many requests from many people. The story runner and the API use it.

Each delivered request is a turn with its own person, scope, budget, plan and reads. Requests wait in
a queue, so one person's request never runs with another person's rights.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil

from vaidh.core.db import Store, now
from vaidh.core.deliverables import DELIVERABLES
from vaidh.core.graph import Arrival, add_document
from vaidh.core.models import ApprovalInput, NewDocument, canonical
from vaidh.core.scope import Scope
from vaidh.core.version import code_version
from vaidh.storyformat import Actor, Request, Story, World
from vaidh.tools import memory

from . import audit, commitments, drafts, investigation, slots, view, windows, workspace
from .engine import Engine, Limits, Options, Setup
from .gateway import TOOLS, Hooks
from .infrastructure import affected, provenance
from .process import NOT_STOPPED, DeadlinePassed, WorkerGone, WorkerNotStopped
from .triage import stale_names

INVESTIGATION = "investigation"  # kind of a request that starts or continues a legal investigation
LISTING_LEAVES = 6  # model calls that listing commitments never takes from the request


class RunBusy(Exception):
    """Another process is working on this run."""


_held: set[Path] = set()


@contextmanager
def exclusive(folder: Path) -> Iterator[None]:
    """One writer per run folder. A lock left by a process that no longer exists is taken over."""
    folder.mkdir(parents=True, exist_ok=True)
    path = (folder / "run.lock").resolve()
    if path in _held:  # another thread of this process
        raise RunBusy(f"run {folder.name} is being worked on")
    if path.exists():
        with contextlib.suppress(ValueError, OSError):
            if _holder(path) not in (None, os.getpid()):
                raise RunBusy(f"run {folder.name} is being worked on")
        path.unlink(missing_ok=True)
    try:
        with path.open("x") as file:
            file.write(str(os.getpid()))
    except FileExistsError:
        raise RunBusy(f"run {folder.name} is being worked on") from None
    _held.add(path)
    try:
        yield
    finally:
        _held.discard(path)
        path.unlink(missing_ok=True)


def is_busy(folder: Path) -> bool:
    try:
        return _holder(folder / "run.lock") is not None
    except (OSError, ValueError):
        return False


def _holder(lock: Path) -> int | None:
    """The process that holds a lock. After a restart of the computer its number can belong to another
    program, which then started later than the lock was written."""
    number = int(lock.read_text())
    try:
        began = psutil.Process(number).create_time()
    except psutil.AccessDenied:
        return number
    except psutil.Error:
        return None
    return number if began <= lock.stat().st_mtime + 2 else None


class Living(Engine):
    def __init__(self, world: World, options: Options, folder: Path) -> None:
        self.world = world
        self.reviewing = False
        run = options.config.workspace
        first = world.actors[0].scope
        limits = Limits(world.max_model_calls, world.max_tool_calls, run.request_seconds)
        hooks = Hooks(
            before_write=self._on_before_write,
            finishing=self._on_finishing,
            unit_result=self._on_unit_result,
        )
        tools = [*TOOLS, *options.extra_tools]
        setup = Setup(first, world.approvers(first.matter), tools, limits, hooks)
        super().__init__(setup, options, folder)
        self.gateway.structured = options.memory == "structured"

    @classmethod
    def reopen(cls, folder: Path, options: Options) -> Living:
        store = Store(folder / "state.sqlite", folder.name, readonly=True)
        world, saved = store.load_state("world"), store.load_state("options", {})
        store.close()
        options.strategy = saved.get("strategy", options.strategy)
        options.memory = saved.get("memory", options.memory)
        options.workflow = saved.get("workflow", options.workflow)
        options.coverage_check = saved.get("coverage_check", options.coverage_check)
        return cls(World.model_validate(world), options, folder)

    # --- start -------------------------------------------------------------------------------
    def load(self, documents: list[NewDocument], records: list[Any]) -> None:
        with self.store.transaction():
            self._save_prompts()
            self.store.save_state("world", self.world.model_dump(mode="json"))
            chosen = {"strategy": self.options.strategy, "memory": self.options.memory}
            extra = {"llm_mode": self.options.llm.mode, "workflow": self.options.workflow}
            extra |= {"coverage_check": self.options.coverage_check}
            self.store.save_state("options", {**chosen, **extra})
            self.store.save_state("clock", self.world.clock)
            self.use_lessons()
            for doc in documents:
                add_document(self.store, doc, doc.org, doc.matter)
            for record in records:
                self._load_record(record)
            self.store.record_event("initialised", {"scenario": self.world.scenario_id, "event_id": "start"})
            self.store.trace(
                "run",
                "start",
                input={"scope": [], **chosen, "tools": len(self.setup.tools)},
                output={"limits_per_request": [self.world.max_model_calls, self.world.max_tool_calls]},
            )

    def load_story(self, story: Story) -> None:
        self.load(story.initial_documents, story.records)

    def _load_record(self, r: Any) -> None:
        place = {"org": r.org, "matter": r.matter, "visibility": r.visibility}
        if r.table in {"tasks", "calendar", "outbox"}:
            self.store.insert(
                r.table,
                record_id=r.record_id,
                body=canonical(r.body),
                origin="fixture",
                valid_from_seq=0,
                **place,
            )
        elif r.table == "memory":
            self.store.revise(
                "memory",
                memory.memory_uid(r.org, r.matter, r.record_id),
                key=r.record_id,
                value=canonical(r.body.get("text", r.body)),
                status="active",
                assertion="party_claim",
                authority=memory.UNSOURCED_AUTHORITY,
                **place,
            )
        else:
            self.store.revise(
                "artifacts",
                f"{r.org}/{r.matter}/{r.record_id}",
                artifact_id=r.record_id,
                kind="saved",
                body=canonical(r.body),
                status="active",
                **place,
            )

    # --- requests ----------------------------------------------------------------------------
    def deliver(self, request: Request, delivery_id: str | None = None) -> int | None:
        """Queue a request under its sender's trusted identity. A delivery already seen adds nothing."""
        actor = self.world.actor(request.actor_id)
        delivery = delivery_id or request.request_id
        if self.store.one("SELECT 1 FROM turns WHERE delivery_id = ?", delivery):
            return None
        if request.approval:
            self._take_approval(request.approval, actor.scope)
        last = self.store.one("SELECT MAX(turn) AS n FROM turns")
        turn = int((last["n"] if last else None) or 0) + 1
        self.store.insert(
            "turns",
            turn=turn,
            request_id=request.request_id,
            delivery_id=delivery,
            kind=request.kind,
            channel=request.channel,
            org=actor.scope.org,
            matter=actor.scope.matter,
            actor_id=actor.actor_id,
            scope=actor.scope.model_dump_json(),
            text=request.text,
            attachments=canonical(request.attachments),
            clock=self.store.load_state("clock"),
            delivered_seq=self.store.seq,
            status="queued",
            visibility=actor.scope.work_class,
        )
        return turn

    def _take_approval(self, approval: ApprovalInput, scope: Scope) -> None:
        """An approval counts only from an allowed approver, sent by that person."""
        allowed = self.world.approvers(scope.matter)
        if approval.approver != scope.actor_id or approval.approver not in allowed:
            self.store.trace(
                "approval",
                "refused",
                input={"scope": [_place(scope)], "approval_id": approval.approval_id},
                status="not_an_allowed_approver",
            )
            return
        self.approve(approval, scope)

    def approve(self, approval: ApprovalInput, scope: Scope) -> None:
        self._approve(approval, scope)

    def pending(self) -> sqlite3.Row | None:
        """An open window first, then the interrupted request, then the oldest one waiting."""
        return self.store.one(
            "SELECT * FROM turns WHERE status IN ('running', 'queued') "
            "ORDER BY kind <> ?, status = 'queued', turn LIMIT 1",
            windows.REVIEW,
        )

    def reopen_failed(self) -> int | None:
        """Let the last request continue if only the model provider failed. Its used calls still count."""
        row = self.store.one("SELECT * FROM turns ORDER BY turn DESC LIMIT 1")
        if row is None or row["status"] != "failed":
            return None
        if not str(json.loads(row["result"] or "{}").get("failure")).startswith("request_failed"):
            return None
        self.store.db.execute("UPDATE turns SET status = 'running' WHERE turn = ?", (row["turn"],))
        self.store.trace("request", "reopened", input={"scope": [], "turn": row["turn"]}, status="retry")
        return int(row["turn"])

    def serve(self, row: sqlite3.Row) -> dict[str, Any]:
        """Run one request to its end. A request that was already running continues where it stopped."""
        scope = Scope.model_validate_json(row["scope"])
        resumed = row["status"] == "running"
        self._note_code()
        self.gateway.approvers = self.world.approvers(scope.matter)
        self.gateway.begin(row["turn"], scope, checks_answers=True)
        self.gateway.report = True
        investigating = row["kind"] == INVESTIGATION
        reviewing = self.reviewing = row["kind"] == windows.REVIEW
        self.gateway.investigating = investigating
        rules, usual = self.options.config.inquiry, self.setup.limits
        window = self.options.config.workflow
        calls, tools, seconds = usual.model_calls, usual.tool_calls, usual.seconds
        if investigating:
            calls, tools, seconds = rules.model_calls, rules.tool_calls, rules.seconds
        elif reviewing:
            calls, tools, seconds = window.model_calls, 0, window.seconds
        self.gateway.max_model_calls, self.gateway.max_tool_calls = calls, tools
        self.gateway.approval_request = row["kind"] == "approval"
        self.notices = self.store.load_state("notices", []) if resumed else []
        self._keep_notices()
        self.restart_requested = False
        self.deadline = time.monotonic() + seconds
        self.store.db.execute(
            "UPDATE turns SET status = 'running', started = COALESCE(started, ?) WHERE turn = ?",
            (now(), row["turn"]),
        )
        self.store.trace(
            "request",
            "resumed" if resumed else "started",
            input={"request_id": row["request_id"], "actor": row["actor_id"], "kind": row["kind"]},
        )
        failure = None
        try:
            if reviewing:
                self._review_documents(row)
            elif investigating:
                self._pump(investigation.assignment(self, row), resumed)
            else:
                self._list_commitments()
                self._pump(self._assignment(row), resumed)
        except DeadlinePassed:
            failure = "the time limit for one request passed"
        except WorkerGone:
            failure = "the worker process ended repeatedly without finishing"
        except WorkerNotStopped:
            failure = NOT_STOPPED
        if failure:
            self._drop_worker()
            if failure != NOT_STOPPED and not reviewing and (rescued := self.gateway.rescue(failure)):
                self.gateway.result, failure = rescued, None
        result = self.gateway.result or {}
        if reviewing:
            self.store.db.execute("UPDATE windows SET closed = ? WHERE turn = ?", (now(), row["turn"]))
            result = {**result, **windows.result(self.gateway.context(), row["turn"])}
        return self._close_turn(row, scope, result, failure or result.get("failure"))

    # --- observation windows -----------------------------------------------------------------
    def open_window(self, event_id: str, arrivals: list[Arrival], person: str) -> sqlite3.Row | None:
        """Decide what the workflow strategy does with documents that have just arrived. Returns the turn
        that has to be served before anything else, or None when nothing is reviewed."""
        actor, strategy = self.world.actor(person), self.options.workflow
        ctx = dataclasses.replace(self.gateway.context(), scope=actor.scope)
        arrived = [(a.ref, stale_names(a.stale)) for a in arrivals]
        with self.store.transaction():
            found = windows.open_window(ctx, strategy, event_id, arrived)
            turn = self._window_turn(event_id, actor, found) if found["decision"] == "review" else None
            windows.save_window(ctx, strategy, found, turn)
            shown = [
                {k: d[k] for k in ("doc_id", "version", "review", "reasons") if k in d}
                for d in found["documents"]
            ]
            self.store.trace(
                "window",
                "opened",
                input={"scope": [_place(actor.scope)], "after": event_id, "actor": actor.actor_id},
                output={"decision": found["decision"], "reason": found["reason"], "documents": shown},
                status=strategy,
            )
        return self.store.one("SELECT * FROM turns WHERE turn = ?", turn) if turn else None

    def _window_turn(self, event_id: str, actor: Actor, found: dict[str, Any]) -> int:
        names = ", ".join(d["doc_id"] for d in found["documents"] if d["review"])
        request = Request(
            request_id=f"window-{event_id}-{self.store.seq}",
            actor_id=actor.actor_id,
            text=f"Review of new records before the next request: {names}",
            kind=windows.REVIEW,
        )
        turn = self.deliver(request)
        assert turn  # noqa: S101
        return turn

    def last_active(self, otherwise: str) -> str:
        """The last trusted person whose request was served or is being served."""
        row = self.store.one(
            "SELECT actor_id FROM turns WHERE kind <> ? AND status <> 'queued' ORDER BY turn DESC LIMIT 1",
            windows.REVIEW,
        )
        return row["actor_id"] if row else otherwise

    def serve_window(self, row: sqlite3.Row) -> dict[str, Any]:
        """Serve the window's turn now, also when another request is in the middle of its work."""
        if not self.store.turn:
            return self.serve(row)
        with self._set_aside():
            return self.serve(row)

    @contextmanager
    def _set_aside(self) -> Iterator[None]:
        """The running request waits with its worker, which is blocked until it gets its reply. The window
        gets a worker of its own, with a higher number. That one has ended before the first goes on, so
        only one of the two can ever act."""
        gateway = self.gateway
        names = {f.name for f in dataclasses.fields(gateway)} - {"store", "faults", "llm", "hooks"}
        kept = {n: getattr(gateway, n) for n in names}
        mine = self.worker, self.notices, self.deadline, self.restart_requested, self.store.turn
        self.worker, gateway.notices, began = None, [], time.monotonic()
        try:
            yield
        finally:
            self._drop_worker()
            stray = self.worker
            for name, value in kept.items():
                setattr(gateway, name, value)
            self.worker, self.notices, self.deadline, self.restart_requested, self.store.turn = mine
            self.reviewing = False
            self.deadline += time.monotonic() - began  # the window's time is not the request's
            self._keep_notices()
        if stray is not None:
            raise WorkerNotStopped("the worker of the window has not ended")

    def _review_documents(self, row: sqlite3.Row) -> None:
        actor = self.world.actor(row["actor_id"])
        about = {"now": self.store.load_state("clock"), "for": f"{actor.name}, {actor.role}"}
        self._beside({"phase": "document_review", "mode": "workspace", "about": about})

    def _list_commitments(self) -> None:
        """Before the request: list the tasks in every meeting and message that has not been listed yet.
        It uses the request's own budget, and leaves enough of it for the request."""
        for source in commitments.waiting(self.gateway.context()):
            for start in commitments.assignments(self.gateway.context(), source):
                if self.gateway.budget()["model_calls_left"] < LISTING_LEAVES + 2:
                    name = {"source": source["doc_id"]}
                    self.store.trace("commitment", "listed", input=name, status="postponed_for_budget")
                    return
                self._beside(start)

    def _beside(self, start: dict[str, Any]) -> dict[str, Any]:
        """Run a step that is not the request itself and whose end is not checked as an answer."""
        self.gateway.side_step = True
        try:
            self._pump(start)
        finally:
            self.gateway.side_step = False
        return self.gateway.result or {}

    def _note_code(self) -> None:
        """Which commit serves this run from here on. A resumed run can have more than one."""
        known, now_running = self.store.load_state("code", []), code_version()
        if not known or known[-1]["version"] != now_running:
            last = self.store.one("SELECT COALESCE(MAX(call_id), 0) AS n FROM llm_calls")
            self.store.save_state(
                "code", [*known, {"version": now_running, "after_call": last["n"] if last else 0}]
            )
            self.store.trace("run", "code", input={"scope": []}, output=now_running)

    def _assignment(self, row: sqlite3.Row) -> dict[str, Any]:
        actor = self.world.actor(row["actor_id"])
        ctx = self.gateway.context()
        return {
            "phase": "goal",
            "mode": "workspace",
            "goal": row["text"],
            "request": {
                "from": f"{actor.name}, {actor.role}",
                "kind": row["kind"],
                "channel": row["channel"],
                "now": self.store.load_state("clock"),
                "attached": json.loads(row["attachments"]),
            },
            "slots": slots.build(ctx, self.options.memory, row["text"]),
            "deliverables": {name: d.description for name, d in DELIVERABLES.items()},
            "sections": list(workspace.SECTIONS),
        }

    def _close_turn(
        self, row: sqlite3.Row, scope: Scope, result: dict[str, Any], failure: str | None
    ) -> dict:
        turn = row["turn"]
        visibility = workspace.turn_visibility(self.store, scope.work_class)
        output = [result.get(name) for name in ("facts", "answer", "clarification_questions")]
        found = audit.violations(self.store, scope, self.world.approvers, output, row["text"])
        self.store.trace("audit", "policy_check", output={"violations": found}, status=str(len(found)))
        result = {**result, "failure": failure, "violations": found}
        result["answers_from"] = provenance(self.store, turn=turn)
        why = failure or result.get("rescued")
        result["infrastructure_affected"] = affected(self.store, turn, self.gateway.max_model_calls, why)
        result["written"] = [
            {k: r[k] for k in ("item_id", "section", "text", "quote")}
            for r in self.store.all("SELECT * FROM items WHERE turn = ? AND valid_to_seq IS NULL", turn)
        ]
        self.store.db.execute(
            "UPDATE turns SET status = ?, outcome = ?, result = ?, visibility = ?, ended = ?, "
            "finished_seq = ? WHERE turn = ?",
            (
                "failed" if failure else "finished",
                "failed" if failure else result.get("outcome"),
                canonical(result),
                visibility,
                now(),
                self.store.seq,
                turn,
            ),
        )
        self.store.save_state(drafts.KEY, None)  # a finished request keeps its answer, not its drafts
        self.store.trace("request", "finished", output={"outcome": result.get("outcome"), "failure": failure})
        if self.options.memory == "summary" and not failure and row["kind"] != windows.REVIEW:
            self._summarise(row, scope, visibility)
        self.store.turn = 0
        return result

    def _summarise(self, row: sqlite3.Row, scope: Scope, visibility: str) -> None:
        """Let the model rewrite the rolling summary of this class. It is one more counted call."""
        turn = self.store.one("SELECT * FROM turns WHERE turn = ?", row["turn"])
        assert turn  # noqa: S101
        old = self.store.one(
            "SELECT text FROM summaries WHERE org = ? AND matter = ? AND visibility = ? "
            "ORDER BY n DESC LIMIT 1",
            scope.org,
            scope.matter,
            visibility,
        )
        start = {
            "phase": "summary",
            "mode": "workspace",
            "summary": old["text"] if old else "",
            "transcript": slots.transcript(self.store, turn),
        }
        try:
            written = self._beside(start)
        except (DeadlinePassed, WorkerGone, WorkerNotStopped):
            self._drop_worker()
            return
        text = str(written.get("summary") or "")
        if text:
            self.store.insert(
                "summaries",
                turn=row["turn"],
                org=scope.org,
                matter=scope.matter,
                visibility=visibility,
                text=text,
            )

    def write_lessons(self, log: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Ask the model for lessons from a log of steps. It sees no text of the case."""
        self.gateway.begin(0, self.world.actors[0].scope, checks_answers=False)
        self.gateway.report = False
        self.deadline = time.monotonic() + self.setup.limits.seconds
        self._pump({"phase": "lessons", "mode": "workspace", "log": log})
        return list((self.gateway.result or {}).get("lessons") or [])

    def use_lessons(self) -> None:
        """Put the active lessons of the options into this run, each once."""
        for text, trigger, source, *why in self.options.lessons:
            if not self.store.one("SELECT 1 FROM lessons WHERE text = ?", text):
                evidence = canonical({"reason": why[0] if why else ""})
                self.store.insert(
                    "lessons",
                    text=text,
                    trigger=trigger,
                    source_run=source,
                    evidence=evidence,
                    status="active",
                )

    def _drop_worker(self) -> None:
        """Stop the worker. One that does not end stays on record here, so that none can follow it."""
        self._fence()
        if self.worker:
            try:
                self.worker.close()
            except WorkerNotStopped as error:
                self.store.trace("worker", "not_stopped", output={"reason": str(error)}, status="still_alive")
                return
        self.worker = None

    def close(self) -> None:
        self._drop_worker()
        self.store.close()

    # --- notices survive a restart of this process too ---------------------------------------
    def _notify(self, notice: dict[str, Any]) -> None:
        super()._notify(notice)
        self._keep_notices()

    def _keep_notices(self) -> None:
        if self.reviewing:
            return  # what is saved belongs to the request that the window interrupted
        self.store.save_state("notices", self.notices)

    # --- hooks, used by the story ------------------------------------------------------------
    def _on_before_write(self, action_id: str) -> None:
        if self.options.before_write:
            self.options.before_write(self.store)

    def _on_unit_result(self, name: str, data: dict[str, Any]) -> dict[str, Any]:
        return data

    def _on_finishing(self) -> bool:
        return not self.gateway.notices and not self.restart_requested

    # --- snapshots ---------------------------------------------------------------------------
    def snapshot(self, name: str) -> None:
        """A readable state file, and a copy of the database that a run can be resumed from."""
        folder = self.folder / "snapshots"
        folder.mkdir(exist_ok=True)
        body = {"name": name, "saved_at": datetime.now(UTC).isoformat(timespec="seconds")}
        active = self.pending()
        body |= {
            "active_actor": active["actor_id"] if active else None,
            **view.state(self.store),
            "blocked_access": [
                dict(r)
                for r in self.store.all("SELECT n, turn, name, input FROM trace WHERE kind = 'access'")
            ],
            "usage": self.usage(),
        }
        (folder / f"{name}.json").write_text(
            json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n"
        )
        if not self.store.db.in_transaction:
            with contextlib.closing(sqlite3.connect(folder / f"{name}.sqlite")) as copy:
                self.store.db.backup(copy)


def _place(scope: Scope) -> list[str]:
    return [scope.org, scope.matter, scope.work_class]
