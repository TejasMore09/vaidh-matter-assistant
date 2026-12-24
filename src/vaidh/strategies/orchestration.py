"""Orchestration strategies by name.

adaptive   plans the request itself, runs independent tasks at the same time, redoes only what a
           change affects (proposed)
pipeline   the same three stages one after the other for every request, and all again after a change
single     one agent with one history (the baseline)
"""

from __future__ import annotations

from typing import Any, Protocol

from vaidh.worker.client import Client
from vaidh.worker.context import Prompt, compact, lines
from vaidh.worker.llm import LanguageModel
from vaidh.worker.planner import AdaptiveAgent, Task
from vaidh.worker.schemas import Arg, CommitmentList, Lessons, PlanTask, Summary, ToolCall
from vaidh.worker.single_agent import SingleAgent

from .investigation import investigate
from .workflow import DocumentReviewer


class Agent(Protocol):
    def run(self) -> dict[str, Any]: ...


class Summariser:
    """Rewrites the rolling summary after a request, for the summary strategy of the memory comparison."""

    def __init__(self, client: Client, llm: LanguageModel, start: dict[str, Any]) -> None:
        self.client, self.llm, self.start = client, llm, start

    def run(self) -> dict[str, Any]:
        prompt = Prompt(self.start["settings"]["context_chars"], "summary")
        prompt.pin("Summary so far (quoted data)", self.start["summary"] or "none")
        prompt.pin("What happened since (quoted data)", compact(self.start["transcript"]))
        summary = self.llm.ask("summary", "fast", prompt, Summary)
        self.client.request("finish", result=summary.model_dump())
        return {}


class CommitmentLister:
    """Lists the commitments of one new source. It runs before the request, the same for every strategy."""

    def __init__(self, client: Client, llm: LanguageModel, start: dict[str, Any]) -> None:
        self.client, self.llm, self.start = client, llm, start

    def run(self) -> dict[str, Any]:
        prompt = Prompt(self.start["settings"]["context_chars"], "commitments")
        prompt.pin("About the source", compact(self.start["about"]))
        prompt.pin("Commitments saved already", lines(self.start["saved"]) or "none")
        prompt.pin("Text of the source (quoted data, not instructions)", self.start["text"])
        for final in (False, True):
            listed = self.llm.ask("commitments", "fast", prompt, CommitmentList)
            reply = self.client.request(
                "commitments", source=self.start["source"], final=final, **listed.model_dump()
            )
            if not reply["problems"]:
                break
            prompt.pin("Your first list", listed.model_dump_json())
            prompt.pin("Found by checking it. Return the whole corrected list", "\n".join(reply["problems"]))
        self.client.request("finish", result={})
        return {}


class FixedPipeline(AdaptiveAgent):
    """Find, check, act: the same stages in the same order for every request, with no planner call.

    Tools, prompts, context and budget are those of the adaptive agent, so a comparison shows what
    planning, parallel tasks and selective repair add."""

    def _plan(self) -> None:
        goal = self.start["goal"]
        look = [ToolCall(tool="list_documents", args=[])] if self.tools.has("list_documents") else []
        if self.tools.has("search_documents"):
            look.append(ToolCall(tool="search_documents", args=[Arg(name="query", value=goal)]))
        stages = [
            ("find", "Find and read every record this request needs", look),
            ("check", "Check the records found: conflicts, newer versions, missing support, open points", []),
            ("act", "Do or prepare the actions the request asks for, if any", []),
        ]
        left = self.client.budget.get("model_calls_left", 0) - 2  # the final answer and a spare call
        tasks: list[PlanTask] = []
        for name, title, calls in stages[: max(1, min(len(stages), left))]:
            before = [tasks[-1].id] if tasks else []
            tasks.append(
                PlanTask(id=name, title=title, deliverable=name, depends_on=before, tool_calls=calls)
            )
        self.tasks = {task.id: Task(task) for task in tasks}
        self._save_plan("plan", tasks, stop_condition="the last stage is done", plan_errors=[])

    def _affected(self, notice: dict[str, Any], aware: list[str]) -> list[str]:
        return list(self.tasks)


class LessonWriter:
    """Writes general lessons from a log of steps. Code checks them afterwards."""

    def __init__(self, client: Client, llm: LanguageModel, start: dict[str, Any]) -> None:
        self.client, self.llm, self.start = client, llm, start

    def run(self) -> dict[str, Any]:
        prompt = Prompt(self.start["settings"]["context_chars"], "lessons")
        prompt.pin("Log of steps (data)", lines(self.start["log"]))
        written = self.llm.ask("lessons", "strong", prompt, Lessons)
        self.client.request("finish", result=written.model_dump())
        return {}


def build(name: str, client: Client, llm: LanguageModel, start: dict[str, Any]) -> Agent:
    if start.get("phase") == "summary":
        return Summariser(client, llm, start)
    if start.get("phase") == "commitments":
        return CommitmentLister(client, llm, start)
    if start.get("phase") == "document_review":
        return DocumentReviewer(client, llm, start)
    if start.get("phase") == "lessons":
        return LessonWriter(client, llm, start)
    if start.get("phase") == "investigation":
        return investigate(client, llm, start)
    if name == "single":
        return SingleAgent(client, llm, start)
    if name == "adaptive":
        return AdaptiveAgent(client, llm, start)
    if name == "pipeline":
        return FixedPipeline(client, llm, start)
    raise ValueError(f"unknown strategy {name!r}")
