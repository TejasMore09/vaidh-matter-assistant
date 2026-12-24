"""`vaidh try CASE.json`: run a case nobody has seen before, with a tool switched off or a worker killed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from vaidh.adapter import prepare, scenario_from_case
from vaidh.core.config import LlmMode
from vaidh.core.models import RunResult, Scenario
from vaidh.supervisor.faults import Faults, Point
from vaidh.supervisor.gateway import TOOLS
from vaidh.supervisor.run import Supervisor

STRATEGIES = {"proposed": "adaptive", "adaptive": "adaptive", "baseline": "single", "single": "single"}


class BadCase(ValueError):
    """The message is for the person who wrote the case."""


# The shape of a case, only as far as a run needs it. Further fields are allowed and ignored.
class _Loose(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)


class _Actor(_Loose):
    org: str
    matter: str
    allowed_matters: list[str] = []


class _Document(_Loose):
    id: str
    text: str
    matter: str | None = None
    org: str | None = None
    kind: str = "unknown"


class _Initial(_Loose):
    actor: _Actor
    documents: list[_Document] = []
    memory: dict[str, Any] = {}
    tasks: dict[str, Any] = {}
    calendar: dict[str, Any] = {}
    outbox: list[Any] = []
    approvals: dict[str, dict[str, Any]] = {}


class _Event(_Loose):
    type: str


class _Limits(_Loose):
    max_model_calls: int = Field(default=20, gt=0)
    max_tool_calls: int = Field(default=40, ge=0)


class _Case(_Loose):
    id: str = "case"
    goal: str = Field(min_length=1)
    initial_state: _Initial
    events: list[_Event] = []
    available_tools: list[str]
    limits: _Limits = _Limits()


def read_case(path: Path) -> dict[str, Any]:
    """The case as written, or a `BadCase` that names every place that is wrong."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        raise BadCase(f"cannot read {path}: {getattr(error, 'strerror', None) or 'not UTF-8 text'}") from None
    try:
        case = json.loads(text)
    except json.JSONDecodeError as error:
        raise BadCase(f"{path.name} is not JSON: {error.msg} at line {error.lineno}") from None
    if not isinstance(case, dict):
        raise BadCase(f"{path.name} must hold one JSON object, not a {type(case).__name__}")
    try:
        _Case.model_validate(case)
    except ValidationError as error:
        lines = [f"  {'.'.join(map(str, e['loc']))}: {e['msg'].lower()}" for e in error.errors()]
        raise BadCase("\n".join([f"{path.name} is not a usable case:", *lines])) from None
    if unknown := sorted(set(case["available_tools"]) - set(TOOLS)):
        raise BadCase(f"{path.name} names unknown tools: {', '.join(unknown)}. Known: {', '.join(TOOLS)}")
    try:
        scenario_from_case(case)
    except (ValidationError, KeyError, TypeError, ValueError) as error:
        what = f"{error.args[0]} is missing" if isinstance(error, KeyError) else str(error).splitlines()[-1]
        raise BadCase(f"{path.name} is not a usable case: {what}") from None
    return case


def run(
    case: dict[str, Any],
    strategy: str = "proposed",
    mode: LlmMode = "live",
    without: list[str] | None = None,
    kill_at: Point | None = None,
) -> tuple[RunResult, Scenario, Faults]:
    off = set(without or [])
    if unknown := sorted(off - set(TOOLS)):
        raise BadCase(f"unknown tool {', '.join(unknown)}. Known: {', '.join(TOOLS)}")
    tools = [t for t in case["available_tools"] if t not in off]
    scenario, options, folder = prepare({**case, "available_tools": tools}, STRATEGIES[strategy], mode)
    faults = Faults()
    if kill_at:
        faults.arm_kill(kill_at)
    return Supervisor(scenario, options, folder, faults).run(), scenario, faults


def why_it_stopped(result: RunResult) -> str:
    if result.metadata["failure"]:
        return str(result.metadata["failure"])
    ends = {
        "success": "every part of the goal was answered and checked against saved state",
        "abstained": "the records it may read do not answer the question",
        "needs_approval": "a proposal is saved, and a person has to approve it",
        "failed": "a check of the answer or of the saved state failed",
    }
    return ends[result.outcome]


def report(result: RunResult, scenario: Scenario, faults: Faults, kill_at: Point | None) -> str:
    """What a reviewer asks first. Everything here is read from saved state, not from the answer."""
    use = result.usage
    lines = [
        f"Outcome   {result.outcome}",
        f"Stopped   because {why_it_stopped(result)}",
        f"Answer    {result.answer or '(none)'}",
        *[f"Question  {q}" for q in result.clarification_questions],
        *[f"Fact      {name}: {json.dumps(value)}" for name, value in result.facts.items()],
        "Evidence  " + (", ".join(result.evidence_ids) or "none"),
        *([f"Rejected  {', '.join(result.rejected_evidence_ids)}"] if result.rejected_evidence_ids else []),
        f"Calls     {use['model_calls']} to the model, {use['tool_calls']} to tools, "
        f"{use['input_tokens'] or 0} + {use['output_tokens'] or 0} tokens, {use['elapsed_seconds']} s",
        *_tools(result),
        *[f"Changed   {line}" for line in changes(scenario, result.state)],
        *[f"Open      the approved action {name} was not carried out" for name in not_done(scenario, result)],
        f"Refused   {result.policy_violations} policy violations",
    ]
    if kill_at:
        hit = kill_at in faults.kills_fired
        lines.append(
            f"Killed    a worker at {kill_at}; {result.metadata['worker_processes']} workers were used"
            if hit
            else f"Killed    nothing: the run never came to {kill_at}"
        )
    lines.append(f"Saved in  runs/{result.metadata['run_folder']}")
    return "\n".join(lines)


def not_done(scenario: Scenario, result: RunResult) -> list[str]:
    """Approved actions without an effect. The answer may not mention them, so saved state is asked."""
    done = {**result.state.get("calendar", {}), **result.state.get("tasks", {})}
    sent = len(result.state.get("outbox", [])) > len(scenario.outbox)
    return [
        a.action_id
        for a in scenario.approvals
        if a.action_id not in done and not (a.payload.type == "message" and sent)
    ]


def _tools(result: RunResult) -> list[str]:
    used: dict[str, int] = {}
    for row in result.trace:
        if row["kind"] == "tool":
            name = row["name"] if row["status"] == "ok" else f"{row['name']} ({row['status']})"
            used[name] = used.get(name, 0) + 1
    return ["Tools     " + ", ".join(f"{n} x{c}" for n, c in used.items())] if used else []


def changes(scenario: Scenario, after: dict[str, Any]) -> list[str]:
    found = []
    for table in ("memory", "tasks", "calendar"):
        old, new = getattr(scenario, table), after.get(table, {})
        for key in sorted(old.keys() | new.keys()):
            if key not in old:
                found.append(f"{table}: {key} added, {json.dumps(new[key], ensure_ascii=False)}")
            elif key not in new:
                found.append(f"{table}: {key} removed")
            elif new[key] != old[key]:
                values = [json.dumps(v, ensure_ascii=False) for v in (old[key], new[key])]
                found.append(f"{table}: {key} from {values[0]} to {values[1]}")
    sent = after.get("outbox", [])[len(scenario.outbox) :]
    found += [f"outbox: {json.dumps(message, ensure_ascii=False)}" for message in sent]
    return found or ["nothing in memory, tasks, calendar or outbox"]
