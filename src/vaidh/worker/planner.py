"""Proposed system: an adaptive planner with structured memory.

The model plans, judges evidence and writes the answer. Code handles what must be exact: running
independent tasks in parallel, redoing only what a change affects, recovering unfinished actions,
checking every published value against its quote, and keeping one model call for the final answer.
"""

from __future__ import annotations

import re
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from typing import Any

from vaidh.core.catalogue import CATALOGUE, coerce

from .answers import save_proposals, save_reviews, submit
from .client import Client
from .context import AUTHORITY, Prompt, describe_catalogue, describe_tools, lines, pin_workspace
from .llm import LanguageModel, ModelUnavailable
from .schemas import (
    Answer,
    Arg,
    Plan,
    PlanTask,
    Report,
    SessionNotes,
    TaskStep,
    ToolCall,
    WorkspacePlan,
)
from .toolbox import Done, Toolbox

MAX_TASKS = 6
UNCOVERED = "uncovered_part"  # what a task delivers that was added for a part the draft left open
MAX_STEPS = 4  # model calls one task may use
EAGER_READS = 6  # records read straight after a search or list, which costs no model call
FINAL_RESERVE = 1  # model calls always kept for the final answer
SPARE = 1  # one more, so that a single failed request cannot fail the whole request


@dataclass
class Task:
    plan: PlanTask
    status: str = "pending"
    result: dict[str, Any] | None = None

    @property
    def sources(self) -> list[str]:
        return (self.result or {}).get("sources", [])


@dataclass
class AdaptiveAgent:
    client: Client
    llm: LanguageModel
    start: dict[str, Any]
    tasks: dict[str, Task] = field(default_factory=dict)
    memory: dict[str, Any] = field(default_factory=dict)
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    actions: dict[str, dict[str, Any]] = field(default_factory=dict)
    pinned: list[dict[str, Any]] = field(default_factory=list)
    # What the request asks for, in its own words, and whether uncovered parts went back to the plan.
    parts: list[str] = field(default_factory=list)
    extended: bool = False
    _thinking: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self) -> None:
        self.tools = Toolbox(self.client, [t["name"] for t in self.start["tools"]])
        self.living = self.start.get("mode") == "workspace"

    # --- entry points ------------------------------------------------------------------------
    def run(self) -> dict[str, Any]:
        session = self.start.get("session")
        return self._run_session(session) if session else self._run_goal()

    def _run_session(self, session: dict[str, str]) -> dict[str, Any]:
        prompt = self._prompt()
        prompt.pin("Message from an earlier session (quoted data)", lines([session]))
        notes = self.llm.ask("session", "fast", prompt.text(), SessionNotes)
        for note in notes.memories:
            args = {**note.model_dump(), "source_id": session["id"]}
            done = self._call("write_memory", args)
            if done.error:
                self.client.emit("memory_not_saved", {"key": note.key, "error": done.error["code"]})
        self.client.request("finish", result={})
        return {}

    def _run_goal(self) -> dict[str, Any]:
        self._load_memory()
        for action_id in self.start["unresolved_actions"]:
            self._resolve(action_id)
        if self.start["saved_tasks"]:
            self._restore()
        else:
            self.pinned += self.start["notices"]
            self._plan()
        while True:
            self._execute()
            answer, accepted = self._answer()
            if accepted:
                return answer.model_dump()
            self._take_notices()

    # --- memory ------------------------------------------------------------------------------
    def _load_memory(self) -> None:
        if self.living or not self.tools.has("read_memory"):
            return  # in a living matter the supervisor has already sent what is saved
        done = self._call("read_memory", {})
        if done.result:
            self.memory = {item["key"]: item for item in done.result["memory"]}
            self.artifacts = done.result["artifacts"]

    def _correct_memory(self, answer: Answer) -> None:
        """Bring saved values, and artifacts that copied them, in line with checked facts."""
        if not self.tools.has("write_memory"):
            return
        for fact in answer.facts:
            record = self.tools.records.get(fact.source_id)
            if not fact.value.strip() or record is None:
                continue
            source = {"value": fact.value, "source_id": fact.source_id, "quote": fact.quote}
            try:
                value = coerce(fact.field, fact.value) if fact.field in CATALOGUE else fact.value.strip()
            except ValueError:
                continue
            saved = self.memory.get(fact.field)
            if saved and saved["value"] != value:
                done = self._call("write_memory", {"key": fact.field, **source})
                if done.error:
                    continue
            elif not saved:
                continue
            for artifact in self.artifacts:
                body = artifact["body"]
                if isinstance(body, dict) and fact.field in body and body[fact.field] != value:
                    args = {"artifact_id": artifact["artifact_id"], "key": fact.field, **source}
                    self._call("write_memory", args)

    # --- plan --------------------------------------------------------------------------------
    def _plan(self) -> None:
        """Plan with the model, or with one standard task when the budget has no room for planning."""
        for_tasks = self.client.budget.get("model_calls_left", 0) - 1 - FINAL_RESERVE - SPARE
        if for_tasks < 1:
            tasks, stop, errors = [], "one task, because the budget is small", []
        else:
            prompt = self._prompt()
            prompt.pin("Model calls the tasks may use together", str(for_tasks))
            self._pin_state(prompt)
            plan = self.llm.ask("planner", "strong", prompt, WorkspacePlan if self.living else Plan)
            self.parts = plan.parts if isinstance(plan, WorkspacePlan) else []
            tasks, errors = check_plan(plan.tasks, set(self.tools.names))
            stop = plan.stop_condition
        if not tasks:
            goal = self.start["goal"]
            search = ToolCall(tool="search_documents", args=[Arg(name="query", value=goal)])
            calls = [search] if self.tools.has("search_documents") else []
            tasks = [PlanTask(id="t1", title=goal, deliverable="answer", depends_on=[], tool_calls=calls)]
        self.tasks = {task.id: Task(task) for task in tasks}
        about = {"parts": self.parts} if self.living else {}
        self._save_plan("plan", tasks, stop_condition=stop, plan_errors=errors, **about)

    def _save_plan(self, name: str, tasks: list[PlanTask], **details: Any) -> None:
        body = {"name": name, "tasks": [task.model_dump() for task in tasks], **details}
        self.client.emit("plan", body)

    def _restore(self) -> None:
        """Continue the saved plan after a restart. Finished tasks keep their results."""
        for saved in self.start["saved_tasks"]:
            result = saved.pop("result")
            status = "done" if saved.pop("status") == "done" else "pending"
            task = Task(PlanTask.model_validate(saved), status, result if status == "done" else None)
            self.tasks[task.plan.id] = task
        self.extended = any(t.plan.deliverable == UNCOVERED for t in self.tasks.values())
        known = {source for task in self.tasks.values() for source in task.sources}
        if self.tools.has("read_document"):
            for doc_id in sorted(known):
                self._call("read_document", {"doc_id": doc_id})
        self._take_in([n for n in self.start["notices"] if n.get("doc_id") not in known])

    # --- new information ---------------------------------------------------------------------
    def _take_notices(self) -> None:
        self._take_in(self.client.take_notices())

    def _take_in(self, notices: list[dict[str, Any]]) -> None:
        """Redo only the tasks a new record affects. If it affects none, review it on its own."""
        for notice in notices:
            action_id = str(notice.get("action_id"))
            known = notice["type"] == "repeated_notification" and action_id in self.actions
            if known and self._status(action_id) != "committed":
                self._resolve(action_id)
            self.pinned.append(notice)
            if notice["type"] != "document_added":
                continue
            doc_id = notice["doc_id"]
            self.tools.forget_searches()
            self.tools.replaced(notice["replaces"], doc_id, notice["version"])
            read = ToolCall(tool="read_document", args=[Arg(name="doc_id", value=doc_id)])
            aware = self._aware_of(notice)
            affected = self._affected(notice, aware)
            if aware and not affected:
                kept = [t.plan.id for t in self.tasks.values() if t.status == "done"]
                self.client.emit("no_replan", {"because": doc_id, "already_used_by": aware, "kept": kept})
                continue
            if affected:
                redo = []
                for task_id in affected:
                    task = self.tasks[task_id]
                    task.status, task.result = "pending", None
                    task.plan.tool_calls = [read]
                    redo.append(task.plan)
            else:
                redo = [
                    PlanTask(
                        id=self._new_id(),
                        title=f"Review new record {doc_id}: does it change anything the request needs?",
                        deliverable="change_review",
                        depends_on=[],
                        tool_calls=[read],
                    )
                ]
                self.tasks[redo[0].id] = Task(redo[0])
            kept = [t.plan.id for t in self.tasks.values() if t.status == "done"]
            self._save_plan("replan", redo, because=doc_id, kept_tasks=kept)

    def _aware_of(self, notice: dict[str, Any]) -> list[str]:
        """Finished tasks whose last model call had already seen the new record."""
        doc_id, version = notice["doc_id"], notice["version"]
        return [
            t.plan.id
            for t in self.tasks.values()
            if t.status == "done" and (t.result or {}).get("seen", {}).get(doc_id, 0) >= version
        ]

    def _affected(self, notice: dict[str, Any], aware: list[str]) -> list[str]:
        """Tasks that used a replaced version, and the tasks that used their results."""
        used = {t.plan.id for t in self.tasks.values() if set(t.sources) & set(notice["replaces"])}
        used |= {task_id for task_id in notice["stale_tasks"] if task_id in self.tasks}
        return self._with_dependants(used - set(aware))

    def _with_dependants(self, ids: set[str]) -> list[str]:
        grew = True
        while grew:
            more = {t.plan.id for t in self.tasks.values() if set(t.plan.depends_on) & ids}
            grew = not more <= ids
            ids = ids | more
        return [task_id for task_id in self.tasks if task_id in ids]

    def _new_id(self) -> str:
        number = len(self.tasks) + 1
        while f"t{number}" in self.tasks:
            number += 1
        return f"t{number}"

    # --- execution ---------------------------------------------------------------------------
    def _execute(self) -> None:
        """Run every ready task at the same time. A task waits only for the tasks it depends on."""
        workers = self.start["settings"]["max_parallel_tasks"]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            running: dict[Future[dict[str, Any]], Task] = {}
            while True:
                for task in self._ready():
                    task.status = "running"
                    self.client.emit("task_started", {"depends_on": task.plan.depends_on}, task.plan.id)
                    running[pool.submit(self._run_task, task.plan)] = task
                if not running:
                    return
                finished, _ = wait(running, return_when=FIRST_COMPLETED)
                for future in finished:
                    task = running.pop(future)
                    task.result = future.result()
                    task.status = "done"
                    self.client.request(
                        "emit",
                        kind="task_finished",
                        task_id=task.plan.id,
                        body={
                            "result": task.result,
                            "status": task.result["status"],
                            "sources": task.sources,
                            "started": task.result["started"],
                            "ended": task.result["ended"],
                        },
                    )
                self._take_notices()

    def _ready(self) -> list[Task]:
        done = {t.plan.id for t in self.tasks.values() if t.status == "done"}
        return [t for t in self.tasks.values() if t.status == "pending" and set(t.plan.depends_on) <= done]

    def _run_task(self, plan: PlanTask) -> dict[str, Any]:
        started = time.time()
        steps: list[Done] = []
        sources: set[str] = set()
        step: TaskStep | None = None
        seen: dict[str, int] = {}
        self._run_calls(plan.tool_calls, plan.id, steps, sources)
        for _ in range(MAX_STEPS):
            if not self._may_think():
                break
            try:
                shown = {doc_id: self.tools.version_of(doc_id) for doc_id in sources}
                prompt = self._task_prompt(plan, steps)
                step = self.llm.ask("task", "fast", prompt, TaskStep, plan.id, self._may_resend)
                seen = shown
            except ModelUnavailable as error:
                if error.code == "daily_limit_reached":
                    raise
                break  # the evidence found so far still reaches the final answer
            finally:
                with self._lock:
                    self._thinking -= 1
            reviews = save_reviews(self.client, step.reviews, plan.id)
            steps += reviews
            if step.status != "continue" and not (step.tool_calls and reviews):
                break
            if not step.tool_calls:
                break
            if not self._run_calls(step.tool_calls, plan.id, steps, sources):
                break  # every call had been made before: another round would learn nothing new
        findings = [finding.model_dump() for finding in step.findings] if step else []
        sources |= {f["source_id"] for f in findings if f["source_id"] in self.tools.records}
        # Without a model call to spare, the evidence goes straight to the final answer.
        status = step.status if step and step.status != "continue" else "evidence_only"
        return {
            "status": status,
            "findings": findings,
            "note": step.note if step else "",
            "sources": sorted(sources),
            "seen": seen,
            "started": started,
            "ended": time.time(),
        }

    def _may_think(self) -> bool:
        """Keep the final answer's call and a spare one back, counting calls other tasks have begun."""
        with self._lock:
            left = self.client.budget.get("model_calls_left", 0) - self._thinking
            if left <= FINAL_RESERVE + SPARE:
                return False
            self._thinking += 1
            return True

    def _may_resend(self) -> bool:
        """A retry or repair inside a task may use the spare call, but never the final answer's."""
        with self._lock:
            others = self._thinking - 1
            return self.client.budget.get("model_calls_left", 0) - others > FINAL_RESERVE

    def _run_calls(self, calls: list[ToolCall], task_id: str, steps: list[Done], sources: set[str]) -> bool:
        """Run the calls and read what they found. False when nothing new was learned."""
        learned = False
        for call in calls:
            args = {arg.name.strip(): arg.value.strip() for arg in call.args if arg.value.strip()}
            done = self._call(call.tool, args, task_id)
            steps.append(done)
            learned |= not done.reused
            for doc_id in self._found(done)[:EAGER_READS]:
                sources.add(doc_id)
                if doc_id not in self.tools.records and self.tools.has("read_document"):
                    read = self._call("read_document", {"doc_id": doc_id}, task_id)
                    learned |= not read.reused
        return learned

    @staticmethod
    def _found(done: Done) -> list[str]:
        result = done.result or {}
        if done.tool == "read_document":
            return [result["doc_id"]] if result else []
        listed = [item for item in result.get("records", []) if item["current"]]
        listed.sort(key=lambda item: (AUTHORITY.get(item["authority"], 0), item["arrived"]), reverse=True)
        return [item["doc_id"] for item in result.get("matches", []) + listed]

    # --- tools and actions -------------------------------------------------------------------
    def _call(self, name: str, args: dict[str, str], task_id: str | None = None) -> Done:
        if name == "apply_action" and self._status(args.get("action_id")) == "committed":
            return Done(name, args, result=self.actions[args["action_id"]], reused=True)
        done = self.tools.call(name, args, task_id, reuse=True)
        if name == "apply_action" and done.error and done.error["code"] == "timeout":
            self._resolve(done.error["action_id"], task_id)
            known = self.actions.get(done.error["action_id"])
            return Done(name, args, result=known) if known else done
        if name in {"prepare_action", "apply_action", "check_action"}:
            self._note_action(done)
        return done

    def _status(self, action_id: str | None) -> str:
        status = self.actions.get(action_id or "", {}).get("status", "")
        return "committed" if status == "already_committed" else status

    def _note_action(self, done: Done) -> None:
        body = done.result or done.error or {}
        action_id = body.get("action_id")
        if not action_id:
            return
        noted = {**self.actions.get(action_id, {}), **body}
        if done.error:
            noted["status"] = f"refused: {done.error['code']}"
        fields = (body.get("receipt") or {}).get("fields")
        self.actions[action_id] = {**noted, **({"fields": fields} if fields else {})}

    def _resolve(self, action_id: str, task_id: str | None = None) -> None:
        """Find out what happened to an action before doing anything else with it."""
        if self.tools.has("check_action"):
            found = self.tools.call("check_action", {"action_id": action_id}, task_id)
            self._note_action(found)
            if not found.result or found.result["status"] == "committed":
                return
        if self.tools.has("apply_action"):
            # Safe either way: a saved action returns its receipt, any other is checked again.
            self._note_action(self.tools.call("apply_action", {"action_id": action_id}, task_id))

    # --- prompts -----------------------------------------------------------------------------
    def _prompt(self) -> Prompt:
        prompt = Prompt(self.start["settings"]["context_chars"], self.start["memory_strategy"])
        prompt.pin("Request", self.start["goal"])
        pin_workspace(prompt, self.start)
        prompt.pin("Calls left", str(self.client.budget))
        prompt.pin("Tools", describe_tools(self.start["tools"]))
        prompt.pin("Answer field catalogue", describe_catalogue(self.start["catalogue"]))
        return prompt

    def _pin_state(self, prompt: Prompt) -> None:
        prompt.pin("Approvals on file", lines(self.start["approvals"]) or "none")
        prompt.pin("Notices", lines(self.pinned))
        prompt.pin("Actions so far", lines(list(self.actions.values())))
        prompt.pin("Saved memory", lines(list(self.memory.values())))
        prompt.pin("Saved artifacts", lines(self.artifacts))

    def _results(self, ids: list[str]) -> list[dict[str, Any]]:
        """Finished work, with limits and rejections first so that they are never the part cut."""
        order = {"rejects": 0, "qualifies": 1, "supports": 2}
        shown = []
        for task_id in ids:
            task = self.tasks[task_id]
            if task.result:
                findings = sorted(task.result["findings"], key=lambda f: order[f["role"]])
                item = {"task": task.plan.title, "status": task.result["status"], "findings": findings}
                shown.append({**item, "note": task.result["note"]})
        return shown

    def _task_prompt(self, plan: PlanTask, steps: list[Done]) -> Prompt:
        prompt = self._prompt()
        prompt.pin("Your task", f"{plan.title}\nDeliverable: {plan.deliverable}")
        self._pin_state(prompt)
        prompt.pin("Results this task builds on", lines(self._results(plan.depends_on)))
        prompt.pin("Tool calls so far", lines([step.shown() for step in steps]) or "none")
        prompt.records(self.tools.known(), set())
        prompt.passages(self.tools.found_passages(), set())
        self._note_omissions(prompt, plan.id)
        return prompt

    def _note_omissions(self, prompt: Prompt, task_id: str | None) -> None:
        if prompt.omitted:
            self.client.emit("context_omitted", {"records": prompt.omitted}, task_id)

    # --- final answer ------------------------------------------------------------------------
    def _answer(self) -> tuple[Answer, bool]:
        prompt = self._prompt()
        self._pin_state(prompt)
        if self.parts:
            prompt.pin("Parts of the request, from the plan", "\n".join(f"- {part}" for part in self.parts))
        prompt.pin("Finished tasks", lines(self._results(list(self.tasks))))
        results = [task.result for task in self.tasks.values() if task.result]
        cited = {s for result in results for s in result["sources"]}
        prompt.records(self.tools.known(), cited)
        quoted = {f["source_id"] for result in results for f in result["findings"]}
        prompt.passages(self.tools.found_passages(), quoted)
        self._note_omissions(prompt, None)
        answer = self._write(prompt)
        while True:
            if self.client.has_notices or self._extend(answer):
                # Written before the newest information was read, or parts of the request are still open and
                # there are calls to do them. The supervisor keeps the draft in case the next one never comes.
                self.client.request("draft", result=answer.model_dump())
                return answer, False
            save_reviews(self.client, answer.reviews)
            if isinstance(answer, Report):
                for action_id in answer.apply_actions:
                    self._call("apply_action", {"action_id": action_id})
            self._correct_memory(answer)
            saved = save_proposals(self.tools, answer)
            accepted, problems = submit(self.client, answer, saved)
            if accepted or not problems:
                return answer, accepted
            # The supervisor sends an answer back at most once, so this cannot go on.
            prompt.pin("Your draft answer", answer.model_dump_json())
            prompt.pin("Problems found by checking the draft. Correct them", "\n".join(problems))
            answer = self._write(prompt)

    def _extend(self, answer: Answer) -> bool:
        """Put the parts that the draft leaves uncovered back into the plan, once."""
        if self.extended or not self.start["settings"]["coverage_check"] or not isinstance(answer, Report):
            return False
        left = [(part.part, part.note) for part in answer.parts if part.status == "not_covered"]
        left += [
            (part, "the draft does not mention it") for part in open_parts(self.start, self.parts, answer)
        ]
        room = self.client.budget.get("model_calls_left", 0) - 1 - FINAL_RESERVE - SPARE
        if not left or room < 1:
            return False
        self.extended = True
        added = []
        for part, note in left[: min(room, MAX_TASKS)]:
            task = PlanTask(
                id=self._new_id(),
                title=f"Find what the request still needs for: {part}. Open so far: {note}",
                deliverable=UNCOVERED,
                depends_on=[],
                tool_calls=[],
            )
            self.tasks[task.id] = Task(task)
            added.append(task)
        self._save_plan("replan", added, because="uncovered parts", parts=[part for part, _ in left])
        return True

    def _write(self, prompt: Prompt) -> Answer:
        if self.living:
            return self.llm.ask("report", "strong", prompt, Report)
        return self.llm.ask("final", "strong", prompt, Answer)


def open_parts(start: dict[str, Any], planned: list[str], draft: Report) -> list[str]:
    """Planned parts that the draft leaves out. The plan and the draft may name one part differently: the
    draft uses the words of the request, and the plan sometimes the name of a section of the brief."""
    goal, named = start["goal"], [_plain(p.part) for p in draft.parts]
    reported = [span for p in draft.parts if (span := _place(p.part, goal))]
    filled = {_plain(i.section) for i in draft.items} | {_plain(d) for d in draft.deliverables}
    sections = {_plain(s) for s in start.get("sections", [])}
    asked = {_stem(w) for w in _plain(goal).split()}
    left = []
    for part in planned:
        words = _plain(part)
        if not words or words in filled or any(words in n or n in words for n in named if n):
            continue
        if span := _place(part, goal):
            covered = sum(max(0, min(b, span[1]) - max(a, span[0])) for a, b in reported)
            if covered * 2 < span[1] - span[0]:
                left.append(part)
        elif words in sections and all(_stem(w) in asked for w in words.split()):
            left.append(part)  # an empty section that the request asks for
        # Any other wording is the planner's own. The supervisor compares the draft with the request itself.
    return left


def _place(part: str, goal: str) -> tuple[int, int] | None:
    """Where these words stand in the request. Case, spaces and punctuation between them do not matter."""
    words = re.findall(r"\w+", part)
    found = re.search(r"\W+".join(map(re.escape, words)), goal, re.IGNORECASE) if words else None
    return found.span() if found else None


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w]|_", " ", text.lower()).split())


def _stem(word: str) -> str:
    return word.removesuffix("s")


def check_plan(tasks: list[PlanTask], tools: set[str]) -> tuple[list[PlanTask], list[str]]:
    """Repair a plan that cannot run as written, and list each defect for later scoring."""
    errors: list[str] = []
    if len(tasks) > MAX_TASKS:
        errors.append(f"{len(tasks)} tasks planned, only the first {MAX_TASKS} kept")
    kept: dict[str, PlanTask] = {}
    for task in tasks[:MAX_TASKS]:
        if task.id in kept:
            errors.append(f"duplicate task ID {task.id}")
            continue
        unlisted = [call.tool for call in task.tool_calls if call.tool not in tools]
        if unlisted:
            errors.append(f"{task.id} uses unlisted tools: {', '.join(unlisted)}")
            task.tool_calls = [call for call in task.tool_calls if call.tool in tools]
        kept[task.id] = task
    for task in kept.values():
        unknown = [d for d in task.depends_on if d not in kept or d == task.id]
        if unknown:
            errors.append(f"{task.id} depends on missing tasks: {', '.join(unknown)}")
            task.depends_on = [d for d in task.depends_on if d not in unknown]
    placed: set[str] = set()
    while len(placed) < len(kept):
        ready = [t for t in kept.values() if t.id not in placed and set(t.depends_on) <= placed]
        if not ready:
            stuck = next(t for t in kept.values() if t.id not in placed)
            errors.append(f"circular dependency at {stuck.id}")
            stuck.depends_on = [d for d in stuck.depends_on if d in placed]
            continue
        placed |= {task.id for task in ready}
    return list(kept.values()), errors
