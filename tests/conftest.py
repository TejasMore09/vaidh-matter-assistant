"""Shared helpers. Every scenario here is our own: names, dates and wording differ from the supplied
cases on purpose, and no supplied value is used."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from vaidh.core.config import load_config
from vaidh.core.db import Store
from vaidh.core.models import (
    ApprovalInput,
    Event,
    NewDocument,
    Payload,
    RunResult,
    Scenario,
)
from vaidh.core.prompts import load_prompts
from vaidh.core.scope import Scope
from vaidh.supervisor.faults import Faults
from vaidh.supervisor.gateway import Llm
from vaidh.supervisor.run import Options, Supervisor
from vaidh.testing.fake_model import sections

DATA = Path(__file__).resolve().parents[1] / "VAIDH_Agentic_AI_Data_230"
needs_data = pytest.mark.skipif(not DATA.exists(), reason="the supplied data folder is not present")

ORG, MATTER = "FIRM", "LARCH"
ALL_TOOLS = [
    "search_documents",
    "list_documents",
    "read_document",
    "read_memory",
    "write_memory",
    "list_tasks",
    "prepare_action",
    "apply_action",
    "check_action",
]
ACTOR = Scope(
    actor_id="tomasz",
    org=ORG,
    matter=MATTER,
    matters=frozenset({MATTER}),
    visibilities=frozenset({"public", "matter_shared"}),
    may_execute=True,
)
APPROVER = "ingrid"


def doc(doc_id: str, text: str, kind: str = "court_order", **changes: Any) -> NewDocument:
    values = {"doc_id": doc_id, "text": text, "kind": kind, "org": ORG, "matter": MATTER, **changes}
    return NewDocument(**values)


def approval(
    sources: list[str], fields: dict[str, str], action_id: str = "visit-reminder", **changes: Any
) -> ApprovalInput:
    values = {
        "approval_id": f"ok-{action_id}",
        "approver": APPROVER,
        "action_id": action_id,
        "payload": Payload(type="reminder", fields=fields),
        "source_ids": sources,
        **changes,
    }
    return ApprovalInput(**values)


def scenario(goal: str = "Report the inspection date.", **changes: Any) -> Scenario:
    values = {
        "scenario_id": "own",
        "goal": goal,
        "actor": ACTOR,
        "approvers": frozenset({APPROVER}),
        "tools": ALL_TOOLS,
        "max_model_calls": 20,
        "max_tool_calls": 40,
        **changes,
    }
    return Scenario(**values)


def call(tool: str, **args: str) -> dict[str, Any]:
    return {"tool": tool, "args": [{"name": k, "value": v} for k, v in args.items()]}


def plan(*tasks: dict[str, Any]) -> dict[str, Any]:
    return {"tasks": list(tasks), "stop_condition": "all tasks done"}


def task(id_: str, *calls: dict[str, Any], title: str = "Work", deliverable: str = "work", after=()) -> dict:
    return {
        "id": id_,
        "title": title,
        "deliverable": deliverable,
        "depends_on": list(after),
        "tool_calls": list(calls),
    }


def step(
    *calls: dict[str, Any], findings: list | None = None, note: str = "", reviews: list | None = None
) -> dict[str, Any]:
    return {
        "status": "continue" if calls else "done",
        "reviews": reviews or [],
        "tool_calls": list(calls),
        "findings": findings or [],
        "note": note,
    }


def answer(outcome: str = "success", facts: list | None = None, **changes: Any) -> dict[str, Any]:
    return {
        "outcome": outcome,
        "facts": facts or [],
        "evidence_ids": [],
        "rejected_evidence_ids": [],
        "clarification_questions": [],
        "reviews": [],
        "proposals": [],
        "answer": "Scripted answer.",
        **changes,
    }


def turn(*calls: dict[str, Any], final: dict[str, Any] | None = None) -> dict[str, Any]:
    """One turn of the single agent: tool calls, or the final answer."""
    return {
        "reviews": [],
        "tool_calls": list(calls),
        "finished": final is not None,
        "final": final or answer("failed"),
    }


def fact(field: str, value: str, source: str = "", quote: str = "") -> dict[str, str]:
    return {"field": field, "value": value, "source_id": source, "quote": quote}


def request_of(request: dict[str, Any]) -> str:
    return sections(request["user"]).get("Request", "")


def no_commitments(request: dict[str, Any]) -> str:
    """For tests about something else: every line of the source is marked as no task."""
    text = next(v for k, v in sections(request["user"]).items() if k.startswith("Text of the source"))
    return json.dumps({"records": [], "not_commitments": [x for x in text.splitlines() if x.strip()]})


def in_words_of(request: dict[str, Any], reply: dict[str, Any]) -> dict[str, Any]:
    """Scripts that say nothing about the parts of the request mark all of it as answered."""
    fields, text = request["schema"].get("properties", {}), request_of(request)
    whole = [{"part": text, "status": "answered", "note": ""}] if text else []
    if "final" in fields and "parts" not in reply["final"] and "items" in reply["final"]:
        return {**reply, "final": {**reply["final"], "parts": whole}}
    if "parts" in fields and "parts" not in reply:
        return {**reply, "parts": [text] if "tasks" in fields else whole}
    return reply


def say(request: dict[str, Any], reply: dict[str, Any]) -> str:
    """The reply of a hand-written model function, completed like a script's."""
    if request["module"] == "commitments":
        return no_commitments(request)
    return json.dumps(in_words_of(request, reply))


class ScriptedModel:
    """A fake model: for each prompt module, a list of answers used in turn, or a function."""

    def __init__(self, **modules: Any) -> None:
        self.modules = modules
        self.requests: list[dict[str, Any]] = []

    def __call__(self, request: dict[str, Any]) -> str:
        if request["module"] == "commitments" and "commitments" not in self.modules:
            return no_commitments(request)
        self.requests.append(request)
        source = self.modules[request["module"]]
        if callable(source):
            reply = source(request)
        elif len(source) > 1:
            reply = source.pop(0)
        else:
            reply = source[0]
        last = request["schema"].get("title") in {"Answer", "Report"}
        if last and isinstance(reply, dict) and "final" in reply:
            reply = reply["final"]  # the single agent's last call accepts only a final answer
        if isinstance(reply, dict):
            reply = in_words_of(request, reply)
        return reply if isinstance(reply, str) else json.dumps(reply)

    def prompts(self, module: str) -> list[str]:
        return [r["user"] for r in self.requests if r["module"] == module]


Run = Callable[..., tuple[RunResult, Supervisor]]


@pytest.fixture
def run(tmp_path: Path) -> Run:
    """Run a scenario with a real worker process and a scripted model. No key, no network."""

    def go(
        given: Scenario,
        model: Callable[[dict[str, Any]], str],
        strategy: str = "adaptive",
        faults: Faults | None = None,
        prepare: Callable[[Supervisor], None] = lambda supervisor: None,
    ) -> tuple[RunResult, Supervisor]:
        settings = Options(
            strategy=strategy,
            prompts=load_prompts(),
            config=load_config(),
            llm=Llm(mode="fake", fake=model),
        )
        folder = tmp_path / f"run-{len(list(tmp_path.iterdir()))}"
        supervisor = Supervisor(given, settings, folder, faults)
        prepare(supervisor)
        return supervisor.run(), supervisor

    return go


class Desk(Supervisor):
    """A loaded supervisor whose worker is never started. Tests speak to its gateway directly."""

    def ask(self, name: str, **args: str) -> dict[str, Any]:
        return self.gateway.handle({"id": 1, "op": "tool", "name": name, "args": args})

    def review(self, **args: str) -> dict[str, Any]:
        return self.gateway.handle({"id": 1, "op": "review", "args": args})


@pytest.fixture
def gateway(tmp_path: Path):
    made: list[Desk] = []

    def go(given: Scenario) -> Desk:
        options = Options("adaptive", {}, load_config(), Llm(mode="fake", fake=lambda request: "{}"))
        desk = Desk(given, options, tmp_path / f"desk-{len(made)}")
        desk._load()
        made.append(desk)
        return desk

    yield go
    for desk in made:
        desk.store.close()


def reopen(supervisor: Supervisor) -> Store:
    """Open the finished run's database, as a reviewer would."""
    return Store(supervisor.folder / "state.sqlite", supervisor.folder.name)


def trace_of(result: RunResult, kind: str, name: str | None = None) -> list[dict[str, Any]]:
    return [row for row in result.trace if row["kind"] == kind and name in {None, row["name"]}]


def inspection_event(doc_id: str, text: str, kind: str = "court_order", **changes: Any) -> Event:
    return Event(type="document_added", document=doc(doc_id, text, kind, **changes))
