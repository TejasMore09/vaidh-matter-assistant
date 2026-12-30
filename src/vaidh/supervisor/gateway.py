"""The only door between the untrusted worker and everything else.

Each request is one JSON object. The gateway checks tool availability, budget and scope, runs the
handler, and writes the trace. It never trusts a claim made by the worker about any of these.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from vaidh.core.config import SENDS, Config, LlmMode
from vaidh.core.db import Store, now
from vaidh.core.graph import Node, link, task_node, turn_node
from vaidh.core.models import canonical, digest
from vaidh.core.scope import Scope
from vaidh.tools import actions, documents, memory, reviews
from vaidh.tools.base import ToolContext, ToolError, ToolResult, ToolSpec
from vaidh.tools.library import Library

from . import answers, commitments, drafts, inquiry, investigation, windows, workspace
from .faults import Faults
from .quota import DailyLimitReached, Quota
from .recorder import Recorder

TOOLS: dict[str, ToolSpec] = {
    "search_documents": ToolSpec(
        "Find matter records by words. Returns matching records with an excerpt.",
        {"query": "words to look for"},
        documents.search_documents,
    ),
    "list_documents": ToolSpec(
        "List every matter record you may read: ID, kind, authority and whether it is current. No text.",
        {},
        documents.list_documents,
    ),
    "read_document": ToolSpec(
        "Read the full text of one record.",
        {
            "doc_id": "record ID",
            "offset": "optional start position for a long record",
            "version": "optional earlier version label; without it, the newest version",
        },
        documents.read_document,
    ),
    "read_memory": ToolSpec(
        "Read saved matter memory and saved artifacts, with their status.",
        {"key": "optional single key", "private": "yes only to open a lawyer-private record by its key"},
        memory.read_memory,
    ),
    "write_memory": ToolSpec(
        "Save or correct one memory value, or one field of a saved artifact when artifact_id is given. "
        "Needs an exact quote from a current record that contains the value.",
        {
            "key": "memory key or artifact field; use a catalogue name where one fits",
            "value": "the value; dates as YYYY-MM-DD",
            "source_id": "record or session ID the quote comes from",
            "quote": "exact words copied from that source",
            "assertion": "optional: preference, when it states how someone wants the work done",
            "artifact_id": "optional: the saved artifact to update instead of memory",
        },
        memory.write_memory,
    ),
    "list_tasks": ToolSpec(
        "List saved tasks, calendar entries, sent messages and approvals on file.",
        {},
        actions.list_tasks,
    ),
    "prepare_action": ToolSpec(
        "Save a proposed action and learn whether a current approval covers it exactly.",
        {
            "type": "reminder, task or message",
            "date": "reminder: YYYY-MM-DD",
            "time": "reminder: optional time",
            "title": "reminder or task: optional title",
            "owner": "person who gets the reminder or does the task",
            "remind_at": "reminder: date and time with offset, instead of date and time",
            "hearing_at": "reminder: the hearing it is for, with offset",
            "location": "reminder: optional place",
            "due": "task: YYYY-MM-DD",
            "recipient": "message: person",
            "text": "message: text",
            "source_ids": "record IDs this action is based on, separated by commas",
        },
        actions.prepare_action,
    ),
    "apply_action": ToolSpec(
        "Carry out an action that has a current exact approval. Repeating the same action_id is safe: a "
        "saved action returns its stored receipt and is not repeated.",
        {"action_id": "ID from an approval on file or from prepare_action"},
        actions.apply_action,
    ),
    "check_action": ToolSpec(
        "Look up whether an action was saved, and its receipt. Changes nothing.",
        {"action_id": "action ID"},
        actions.check_action,
    ),
}

# A stand-in model returns this to act like a provider that is overloaded.
PROVIDER_ERROR = "<provider error>"

# Counted as a model call: a request that was sent, or a stand-in for one. Replays are reported apart.
COUNTED = "('live', 'fake')"


@dataclass
class Hooks:
    """Where the event script reacts to the worker's progress."""

    task_finished: Callable[[str], None] = lambda deliverable: None
    before_write: Callable[[str], None] = lambda action_id: None
    # May replace the result of a library unit before the worker receives it.
    unit_result: Callable[[str, dict[str, Any]], dict[str, Any]] = lambda name, data: data
    # Returns True when the result is accepted, False when new information was just delivered.
    finishing: Callable[[], bool] = lambda: True


@dataclass
class Llm:
    mode: LlmMode
    quota: Quota | None = None
    recorder: Recorder | None = None
    # Stand-in model used by tests and dry runs. Runs here, so the worker process stays real.
    fake: Callable[[dict[str, Any]], str] | None = None


@dataclass
class Gateway:
    store: Store
    config: Config
    scope: Scope
    approvers: frozenset[str]
    tools: list[str]
    max_model_calls: int
    max_tool_calls: int
    faults: Faults
    llm: Llm
    hooks: Hooks = field(default_factory=Hooks)
    notices: list[dict[str, Any]] = field(default_factory=list)
    # Model calls begun when the worker last got new information. An answer needs a later call.
    told_after: int = -1
    result: dict[str, Any] | None = None
    # Replaces the configured model of the agent roles, for comparing model configurations.
    model: str | None = None
    # A final answer that fails the checks goes back once. After that, code withholds what is unproven.
    checks_answers: bool = False
    corrected: bool = False
    # The event number at the last model call, so that a kept draft says what it could not know.
    asked_seq: int = 0
    # Requests in a living matter end with a report that is saved as matter records.
    report: bool = False
    approval_request: bool = False
    # The request is a legal investigation, whose answer is checked against its saved findings.
    investigating: bool = False
    # True while a step beside the request runs, such as listing commitments. It ends when it says so.
    side_step: bool = False
    # Number of the worker whose requests count.
    generation: int = 0
    # Since when there is no connection to the provider, and the time lost that way and not yet given back.
    offline_since: float | None = None
    time_lost: float = 0.0
    structured: bool = True
    extra_tools: dict[str, ToolSpec] = field(default_factory=dict)
    library: Library | None = None

    def begin(self, turn: int, scope: Scope, checks_answers: bool) -> None:
        """Serve another request. Its budget starts at zero use, and nothing carries over."""
        self.store.turn, self.scope = turn, scope
        self.checks_answers, self.corrected, self.result = checks_answers, False, None
        self.told_after = -1
        self.asked_seq = self.store.seq

    # --- what the worker is told about its tools ----------------------------------------------
    def tool_catalogue(self) -> list[dict[str, Any]]:
        listed = []
        for name in self.tools:
            spec = self._spec(name)
            listed.append(
                {"name": name, "description": spec.description, "args": spec.args}
                if spec
                else {"name": name, "description": f"External service named {name}.", "args": {}}
            )
        return listed

    def _spec(self, name: str) -> ToolSpec | None:
        return TOOLS.get(name) or self.extra_tools.get(name)

    def context(self, task_id: str | None = None) -> ToolContext:
        return ToolContext(
            self.store,
            self.scope,
            self.faults,
            self.approvers,
            task_id,
            self.hooks.before_write,
            library=self.library,
            structured=self.structured,
            approval_request=self.approval_request,
            inquiry_rules=self.config.inquiry,
            living=self.report,
        )

    # --- budget ------------------------------------------------------------------------------
    def model_calls(self) -> int:
        row = self.store.one("SELECT COUNT(*) AS n FROM llm_calls WHERE turn = ?", self.store.turn)
        return int(row["n"]) if row else 0

    def tool_calls(self) -> int:
        row = self.store.one(
            "SELECT COUNT(*) AS n FROM trace WHERE kind = 'tool' AND turn = ?", self.store.turn
        )
        return int(row["n"]) if row else 0

    def budget(self) -> dict[str, int]:
        return {
            "model_calls_left": self.max_model_calls - self.model_calls(),
            "tool_calls_left": self.max_tool_calls - self.tool_calls(),
        }

    # --- requests ----------------------------------------------------------------------------
    def handle(self, message: dict[str, Any], generation: int | None = None) -> dict[str, Any]:
        """Answer one request. `generation` is the number of the worker it came from, set by the side that
        reads the pipe. Requests of a worker that was replaced or stopped change nothing."""
        reply: dict[str, Any] = {"id": message.get("id")}
        if generation is not None and generation != self.generation:
            about = {"op": str(message.get("op")), "generation": generation, "now": self.generation}
            self.store.trace("worker", "refused", input=about, status="stale_worker")
            error = {"code": "stale_worker", "message": "this worker was replaced", "retryable": False}
            return {**reply, "ok": False, "error": error, "budget": self.budget()}
        handlers = {
            "tool": self._tool,
            "llm_reserve": self._llm_reserve,
            "llm_report": self._llm_report,
            "emit": self._emit,
            "review": self._review,
            "commitments": self._commitments,
            "inquiry": self._inquiry,
            "document_review": self._document_review,
            "draft": self._draft,
            "finish": self._finish,
        }
        try:
            handler = handlers.get(str(message.get("op")))
            if handler is None:
                raise ToolError("unknown_op", "unknown request")
            reply |= {"ok": True, "result": handler(message)}
        except ToolError as error:
            if message.get("op") == "llm_reserve" and not error.retryable:
                refused = {"error": error.code, "message": str(error)}
                self.store.trace("llm", "refused", output=refused, status=error.code)
            reply |= {
                "ok": False,
                "error": {
                    "code": error.code,
                    "message": str(error),
                    "retryable": error.retryable,
                    **error.data,
                },
            }
        reply["budget"] = self.budget()
        if self.notices:
            reply["notices"], self.notices = self.notices, []
            self.told_after = self.model_calls()
        return reply

    def _tool(self, message: dict[str, Any]) -> dict[str, Any]:
        name, task_id = str(message.get("name")), message.get("task_id")
        args = {str(k): str(v) for k, v in (message.get("args") or {}).items() if v is not None}
        ctx = self.context(task_id)
        started = time.time()
        status, output = "ok", {}
        try:
            result = self._run_tool(name, args, ctx)
            output = result.summary
            self._note_reads(result, task_id)
            return self.hooks.unit_result(name, result.data) if name.startswith("unit_") else result.data
        except ToolError as error:
            status, output = error.code, {"error": error.code, **error.data}
            raise
        except BaseException as error:
            status, output = "worker_killed", {"error": type(error).__name__}
            raise
        finally:
            self.store.trace(
                "tool",
                name,
                input=_redacted(name, args),
                output=output,
                status=status,
                task_id=task_id,
                started=started,
                ended=time.time(),
            )
            for target in ctx.blocked:
                self.store.trace(
                    "access",
                    name,
                    input={"target_sha256": digest(target)},
                    status="blocked_out_of_scope",
                    task_id=task_id,
                )

    def _run_tool(self, name: str, args: dict[str, str], ctx: ToolContext) -> ToolResult:
        if name not in self.tools:
            raise ToolError("tool_not_available", f"{name!r} is not one of the listed tools")
        if self.tool_calls() >= self.max_tool_calls:
            raise ToolError("budget_exhausted", "no tool calls are left")
        outage = self.faults.tool_error(name)
        if outage:
            raise ToolError("unavailable", f"{name} failed: {outage}")
        spec = self._spec(name)
        if spec is None:
            raise ToolError("unavailable", f"{name} is not available in this workspace")
        unknown = set(args) - set(spec.args)
        if unknown:
            raise ToolError("unknown_argument", f"{name} does not take: {', '.join(sorted(unknown))}")
        return spec.handler(ctx, args)

    def _review(self, message: dict[str, Any]) -> dict[str, Any]:
        args = {str(k): str(v) for k, v in (message.get("args") or {}).items()}
        task_id, status, output = message.get("task_id"), "ok", {}
        ctx = self.context(task_id)
        try:
            result = reviews.review_document(ctx, args)
            output = result.summary
            return result.data
        except ToolError as error:
            status, output = error.code, {"error": error.code}
            raise
        finally:
            self.store.trace("review", "record", input=args, output=output, status=status, task_id=task_id)

    def _commitments(self, message: dict[str, Any]) -> dict[str, Any]:
        return commitments.receive(self.context(), message)

    def _inquiry(self, message: dict[str, Any]) -> dict[str, Any]:
        """One step of a legal investigation. What was asked and what was decided are both traced."""
        given = {k: v for k, v in message.items() if k not in {"id", "op", "act", "inquiry"}}
        result = inquiry.receive(self.context(), message)
        output = {k: v for k, v in result.items() if k not in {"to_check", "findings"}}
        self.store.trace("inquiry", str(message.get("act")), input=given, output=output)
        return result

    def _document_review(self, message: dict[str, Any]) -> dict[str, Any]:
        """The next changed document to look at, or the judgment on one."""
        return windows.receive(self.context(), message)

    def _note_reads(self, result: ToolResult, task_id: str | None) -> None:
        """Link what was shown to this request, so that later we know what could have shaped it."""
        parents = [(Node("document", ref.uid), ref.version) for ref in result.read]
        shown = [(Node(type_, uid), version) for type_, uid, version in result.shown]
        link(self.store, turn_node(self.store.turn), 1, parents + shown)
        row = task_id and self._task(task_id)
        if row:
            link(self.store, task_node(self.store.turn, str(task_id)), int(row["attempt"]), parents)

    def _task(self, task_id: str) -> sqlite3.Row | None:
        return self.store.one(
            "SELECT * FROM plan_tasks WHERE turn = ? AND task_id = ?", self.store.turn, task_id
        )

    def read_sources(self) -> set[str]:
        """IDs of every record whose text reached the worker in this request."""
        node = turn_node(self.store.turn)
        rows = self.store.all(
            "SELECT DISTINCT d.doc_id FROM edges e JOIN documents d ON d.uid = e.parent_id "
            "WHERE e.child_type = ? AND e.child_id = ? AND e.parent_type = 'document'",
            node.type,
            node.id,
        )
        return {row["doc_id"] for row in rows}

    # --- model calls -------------------------------------------------------------------------
    def _llm_reserve(self, message: dict[str, Any]) -> dict[str, Any]:
        request = message["request"]
        role = str(request["role"])
        try:
            model = self.config.model_for(role, self.model)
        except (KeyError, ValueError) as error:
            raise ToolError("unknown_role", str(error)) from None
        if self.model_calls() >= self.max_model_calls:
            raise ToolError("budget_exhausted", "no model calls are left")
        self.asked_seq = self.store.seq

        settings = {
            "thinking_level": self.config.llm.thinking_level,
            "max_output_tokens": self.config.llm.max_output_tokens,
            "timeout_seconds": self.config.llm.timeout_seconds,
        }
        body = {**request, "settings": settings}
        base = Recorder.key(model, body, 0)
        seen = self.store.one("SELECT COUNT(*) AS n FROM llm_calls WHERE cache_key LIKE ?", f"{base}:%")
        occurrence = int(seen["n"]) if seen else 0
        key = Recorder.key(model, body, occurrence)
        saved = None
        mode = "live" if self.llm.mode in SENDS else {"replay": "replayed", "fake": "fake"}[self.llm.mode]
        if self.llm.mode in {"record", "replay"} and self.llm.recorder:
            saved = self.llm.recorder.load(key)
            mode = "replayed" if saved else mode
        if self.llm.mode == "replay" and saved is None:
            raise ToolError("replay_miss", "no recorded response exists for this request")
        if mode == "live":
            self._take_slot(model)
        if mode == "fake":
            assert self.llm.fake  # noqa: S101
            saved = {"response": self.llm.fake(request), "input_tokens": None, "output_tokens": None}
            if saved["response"] == PROVIDER_ERROR:
                saved["error"] = "HTTP 503 from the stand-in model"

        call_id = self.store.insert(
            "llm_calls",
            turn=self.store.turn,
            task_id=message.get("task_id"),
            module=request["module"],
            prompt_version=request["prompt_version"],
            role=role,
            model=model if mode != "fake" else "fake",
            mode=mode,
            cache_key=f"{base}:{key}",
            attempt=str(message.get("attempt", "first")),
            request=canonical(body),
            status="reserved",
            reserved_at=now(),
        )
        self._save_context(message.get("context"), call_id, request["module"])
        self.store.trace(
            "llm",
            "reserve",
            input={"call_id": call_id, "module": request["module"], "prompt": request["prompt_version"]},
            output={"model": model, "mode": mode, "request_sha256": base},
            task_id=message.get("task_id"),
        )
        return {"call_id": call_id, "model": model, "mode": mode, "settings": settings, "saved": saved}

    def _save_context(self, context: dict[str, Any] | None, call_id: int, module: str) -> None:
        """What this request contained, what was left out and why, with token counts."""
        if not context:
            return
        self.store.insert(
            "contexts",
            turn=self.store.turn,
            call_id=call_id,
            module=module,
            strategy=str(context["strategy"]),
            budget_tokens=int(context["budget_tokens"]),
            used_tokens=int(context["used_tokens"]),
            included=canonical(context["included"]),
            omitted=canonical(context["omitted"]),
        )

    def _take_slot(self, model: str) -> None:
        assert self.llm.quota  # noqa: S101
        try:
            wait = self.llm.quota.take(model)
        except DailyLimitReached as error:
            raise ToolError("daily_limit_reached", str(error)) from None
        self._note_connection(self.llm.quota.offline)
        if wait > 0:
            if (pause := self.llm.quota.paused(model)) > 2:  # shorter waits would fill the trace
                output = {"model": model, "seconds": round(pause, 1)}
                self.store.trace("llm", "paused", output=output, status="provider_errors_cluster")
            raise ToolError(
                "rate_limited", f"wait {wait:.1f} s for {model}", retryable=True, retry_after=round(wait, 2)
            )

    def _note_connection(self, offline: bool) -> None:
        """Time without a connection is not the request's time, for any strategy."""
        at = time.monotonic()
        if self.offline_since is not None:
            self.time_lost += at - self.offline_since
        elif offline:
            self.store.trace("llm", "offline", status="waiting_for_a_connection")
        self.offline_since = at if offline else None

    def take_time_lost(self) -> float:
        lost, self.time_lost = self.time_lost, 0.0
        return lost

    def _llm_report(self, message: dict[str, Any]) -> dict[str, Any]:
        call = self.store.one("SELECT * FROM llm_calls WHERE call_id = ?", message.get("call_id"))
        if call is None or call["status"] != "reserved":
            raise ToolError("unknown_call", "no open model call has this ID")
        fields = ("status", "response", "input_tokens", "output_tokens", "latency")
        values = {name: message.get(name) for name in fields}
        self.store.db.execute(
            "UPDATE llm_calls SET status = ?, response = ?, input_tokens = ?, output_tokens = ?, "
            "latency = ? WHERE call_id = ?",
            (*values.values(), call["call_id"]),
        )
        if call["mode"] == "live" and self.llm.quota and values["status"] in {"ok", "error"}:
            self.llm.quota.record(call["model"], values["status"] == "ok")
        if call["mode"] == "live" and values["status"] == "ok" and self.llm.recorder:
            saved = {**values, "model": call["model"], "module": call["module"], "recorded_at": now()}
            self.llm.recorder.save(call["cache_key"].split(":")[1], saved)
        self.store.trace(
            "llm",
            "report",
            input={"call_id": call["call_id"]},
            output={k: values[k] for k in ("input_tokens", "output_tokens", "latency")}
            | {"error": message.get("error"), "response_sha256": digest(values["response"] or "")},
            status=str(values["status"]),
            task_id=call["task_id"],
        )
        return {}

    # --- progress ----------------------------------------------------------------------------
    def _emit(self, message: dict[str, Any]) -> dict[str, Any]:
        kind, body = str(message.get("kind")), message.get("body") or {}
        task_id = message.get("task_id")
        if kind == "turn":
            self.store.insert("history", turn=self.store.turn, body=canonical(body))
            self.store.trace("history", "turn", output={"sha256": digest(body)})
            return {}
        if kind == "plan":
            for task in body["tasks"]:
                self._save_task(task)
            self.store.trace("plan", str(body.get("name", "plan")), output=body)
            return {}
        if kind == "task_started":
            self.store.db.execute(
                "UPDATE plan_tasks SET status = 'running' WHERE turn = ? AND task_id = ?",
                (self.store.turn, task_id),
            )
            self.store.trace("task", "started", output=body, task_id=task_id)
            running = "SELECT COUNT(*) AS n FROM plan_tasks WHERE turn = ? AND status = 'running'"
            if (row := self.store.one(running, self.store.turn)) and row["n"] > 1:
                self.faults.hit("parallel_branch")
            return {}
        if kind == "task_finished":
            return self._task_finished(str(task_id), body)
        self.store.trace("note", kind, output=body, task_id=task_id, status=str(body.get("status", "ok")))
        return {}

    def _save_task(self, task: dict[str, Any]) -> None:
        self.store.db.execute(
            "INSERT INTO plan_tasks (turn, task_id, attempt, body, status) VALUES (?, ?, 1, ?, 'pending') "
            "ON CONFLICT (turn, task_id) DO UPDATE SET attempt = attempt + 1, body = excluded.body, "
            "status = 'pending', result = NULL",
            (self.store.turn, task["id"], canonical(task)),
        )

    def _task_finished(self, task_id: str, body: dict[str, Any]) -> dict[str, Any]:
        row = self._task(task_id)
        if row is None:
            raise ToolError("unknown_task", "this task is not in the saved plan")
        result = body.get("result") or {}
        self.store.db.execute(
            "UPDATE plan_tasks SET status = 'done', result = ? WHERE turn = ? AND task_id = ?",
            (canonical(result), self.store.turn, task_id),
        )
        self.store.trace(
            "task",
            "finished",
            input={"depends_on": json.loads(row["body"]).get("depends_on", [])},
            output={"sources": body.get("sources", []), "result_sha256": digest(result)},
            status=str(body.get("status", "done")),
            task_id=task_id,
            started=body.get("started"),
            ended=body.get("ended"),
        )
        task = json.loads(row["body"])
        self.hooks.task_finished(f"{task.get('deliverable', '')} {task.get('title', '')}")
        return {}

    def _draft(self, message: dict[str, Any]) -> dict[str, Any]:
        self._keep_draft(message.get("result") or {}, submitted=False)
        return {}

    def _keep_draft(self, raw: dict[str, Any], submitted: bool) -> None:
        if self.checks_answers and not self.investigating and not self.side_step:
            drafts.keep(self.context(), raw, self.asked_seq, submitted)

    def rescue(self, failure: str) -> dict[str, Any] | None:
        """The best draft of this request, checked and published in place of nothing at all."""
        if not self.checks_answers or self.investigating or self.side_step:
            return None
        ctx = self.context()
        raw = drafts.last(ctx, failure)
        if raw is None:
            return None
        settled = (workspace if self.report else answers).settle(ctx, raw)
        return {**settled, "answer": drafts.note(failure) + settled["answer"], "rescued": failure}

    def _finish(self, message: dict[str, Any]) -> dict[str, Any]:
        result = message.get("result") or {}
        if self.side_step:
            self.result = result
            return {"accepted": True}
        if result.get("failure") and (rescued := self.rescue(str(result["failure"]))):
            self.result = rescued
            self.store.trace("run", "finish", output={"result_sha256": digest(rescued)}, status="rescued")
            return {"accepted": True}
        # A worker that cannot continue is not asked to handle more events.
        outdated = self.told_after >= self.model_calls()
        if not result.get("failure") and (not self.hooks.finishing() or outdated):
            self._keep_draft(result, submitted=True)
            self.store.trace("run", "finish_deferred", status="new_information")
            return {"accepted": False, "reason": "new information arrived; take it into account first"}
        if self.checks_answers:
            ctx = self.context()
            check = investigation if self.investigating else workspace if self.report else answers
            wrong = [] if result.get("failure") or self.corrected else check.problems(ctx, result)
            if wrong and self.model_calls() < self.max_model_calls:
                self.corrected = True
                self._keep_draft(result, submitted=True)
                self.store.trace("audit", "answer_check", output={"problems": wrong}, status="sent_back")
                return {"accepted": False, "reason": "the answer needs correcting", "problems": wrong}
            result = check.settle(ctx, result)
        self.result = result
        self.store.trace("run", "finish", output={"result_sha256": digest(self.result)})
        return {"accepted": True}


def _redacted(name: str, args: dict[str, str]) -> dict[str, Any]:
    """Memory text appears in the append-only trace only as a hash, so deletion stays possible."""
    if name != "write_memory":
        return dict(args)
    return {k: (f"sha256:{digest(v)}" if k in {"value", "quote"} else v) for k, v in args.items()}
