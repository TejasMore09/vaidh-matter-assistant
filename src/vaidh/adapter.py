"""The common benchmark contract: one case file in, one JSON object out.

Conversion is by shape only. Nothing here knows any particular case.
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, get_args

from vaidh.core.config import RUNS_DIR, SENDS, LlmMode, load_config
from vaidh.core.connection import online
from vaidh.core.guard import block_scoring_files
from vaidh.core.models import ApprovalInput, Event, NewDocument, RunResult, Scenario
from vaidh.core.prompts import benchmark_set, load_prompts
from vaidh.core.scope import DEFAULT_VISIBILITY, Scope
from vaidh.supervisor.gateway import Llm
from vaidh.supervisor.process import KEY_NAME, load_api_key
from vaidh.supervisor.quota import Quota
from vaidh.supervisor.recorder import Recorder
from vaidh.supervisor.run import Options, Supervisor, log
from vaidh.tools.actions import make_payload
from vaidh.tools.base import ToolError

# A case that lists no approvers states only that an approval exists. The fixture itself is trusted.
FIXTURE_APPROVER = "case_fixture"
_APPROVAL_FIELDS = {"source_id", "source_ids", "approved", "action_id", "approver", "type"}


def scenario_from_case(case: dict[str, Any]) -> Scenario:
    initial = case.get("initial_state", {})
    actor = initial["actor"]
    matters = actor.get("allowed_matters") or [actor["matter"]]
    visibilities = actor.get("allowed_visibility") or ["public", DEFAULT_VISIBILITY]
    scope = Scope(
        actor_id=str(actor.get("actor_id") or actor.get("id") or "case_actor"),
        org=actor["org"],
        matter=actor["matter"],
        matters=frozenset(matters),
        visibilities=frozenset(visibilities),
        # The case format has no roles. The actor may execute what is approved, unless it says not.
        may_execute=bool(actor.get("may_execute", True)),
    )
    named = frozenset(str(a) for a in initial.get("approvers", []))
    approvals = [
        approval
        for approval_id, raw in initial.get("approvals", {}).items()
        if (approval := _approval(approval_id, raw, named)) is not None
    ]
    limits = case.get("limits", {})
    return Scenario(
        scenario_id=str(case.get("id", "case")),
        goal=case["goal"],
        actor=scope,
        documents=[_document(raw) for raw in initial.get("documents", [])],
        memory=initial.get("memory", {}),
        tasks=initial.get("tasks", {}),
        calendar=initial.get("calendar", {}),
        outbox=initial.get("outbox", []),
        artifacts=initial.get("artifacts"),
        approvals=approvals,
        approvers=named or frozenset({FIXTURE_APPROVER}),
        events=[_event(raw) for raw in case.get("events", [])],
        tools=case.get("available_tools", []),
        max_model_calls=int(limits.get("max_model_calls", 20)),
        max_tool_calls=int(limits.get("max_tool_calls", 40)),
    )


def _document(raw: dict[str, Any]) -> NewDocument:
    supersedes = raw.get("supersedes") or []
    return NewDocument(
        doc_id=str(raw["id"]),
        text=raw["text"],
        org=raw.get("org"),
        matter=raw.get("matter"),
        kind=raw.get("kind", "unknown"),
        visibility=raw.get("visibility", DEFAULT_VISIBILITY),
        supersedes=[supersedes] if isinstance(supersedes, str) else supersedes,
    )


def _approval(approval_id: str, raw: dict[str, Any], named: frozenset[str]) -> ApprovalInput | None:
    """Everything that is not a label is the approved payload. Its shape tells the action type."""
    if raw.get("approved") is not True:
        return None
    fields = {k: str(v) for k, v in raw.items() if k not in _APPROVAL_FIELDS and v is not None}
    if "type" in raw:
        type_ = raw["type"]
    elif fields.keys() & {"owner", "due"}:
        type_ = "task"
    elif fields.keys() & {"recipient", "to", "message", "text", "body"}:
        type_ = "message"
    else:
        type_ = "reminder"
    sources = raw.get("source_ids") or ([raw["source_id"]] if raw.get("source_id") else [])
    try:
        payload = make_payload(type_, fields)
    except ToolError as error:
        log(f"approval {approval_id} is not usable and was left out: {error}")
        return None
    return ApprovalInput(
        approval_id=approval_id,
        approver=str(raw.get("approver", "unnamed")) if named else FIXTURE_APPROVER,
        action_id=str(raw.get("action_id") or f"act-{approval_id}"),
        payload=payload,
        source_ids=[str(s) for s in sources],
    )


def _event(raw: dict[str, Any]) -> Event:
    type_ = raw.get("type")
    if type_ == "document_added":
        return Event(type=type_, document=_document(raw["document"]), delivery_id=raw.get("delivery_id"))
    if type_ == "after_task_completed":
        return Event(type=type_, task=raw["task"], then=_event(raw["then"]) if raw.get("then") else None)
    if type_ in {"session", "tool_failure", "write_failure", "restart", "repeat_event"}:
        names = ("text", "tool", "mode", "action_id", "delivery_id")
        return Event(type=type_, **{name: raw[name] for name in names if raw.get(name) is not None})
    return Event(type="unsupported", text=str(type_))


def prepare(case: dict[str, Any], strategy: str, mode: LlmMode) -> tuple[Scenario, Options, Path]:
    config = load_config()
    llm = Llm(mode=mode)
    api_key = None
    if mode == "fake":
        from vaidh.testing.fake_model import respond

        llm.fake = respond
    else:
        llm.recorder = Recorder(RUNS_DIR / "llm_cache")
    if mode in SENDS:
        llm.quota = Quota(RUNS_DIR / "llm_limits.sqlite", config.limits, pause=config.pause, online=online)
        api_key = load_api_key()
        if api_key is None:
            raise SystemExit(f"{KEY_NAME} is not set. Add it to .env, or set VAIDH_LLM_MODE=fake.")
    scenario = scenario_from_case(case)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    folder = RUNS_DIR / f"{stamp}-{strategy}-{scenario.scenario_id}-{uuid.uuid4().hex[:6]}"
    options = Options(strategy=strategy, prompts=load_prompts(), config=config, llm=llm, api_key=api_key)
    options.prompt_set = benchmark_set()
    return scenario, options, folder


def run_case(case: dict[str, Any], strategy: str, mode: LlmMode) -> RunResult:
    return Supervisor(*prepare(case, strategy, mode)).run()


def main(strategy: str) -> None:
    """Adapter entry point. Modes, set by VAIDH_LLM_MODE:

    live    send every request (default) and record the responses
    measure like live, for results that are reported: a reused answer is an error, not a saving
    record  reuse a recorded response when the request is identical, otherwise send it
    replay  use recorded responses only
    fake    a rule-based stand-in model, for dry runs without a key
    """
    block_scoring_files()
    if len(sys.argv) < 2:
        raise SystemExit(f"usage: {Path(sys.argv[0]).name} CASE.json")
    case = json.loads(Path(sys.argv[-1]).read_text(encoding="utf-8"))
    mode = os.environ.get("VAIDH_LLM_MODE", "live")
    if mode not in get_args(LlmMode):
        raise SystemExit(f"unknown VAIDH_LLM_MODE {mode!r}")
    result = run_case(case, strategy, mode)  # type: ignore[arg-type]
    log(f"{result.metadata['run_folder']}: {result.outcome}")
    if result.metadata["failure"]:
        log(f"reason: {result.metadata['failure']}")
    print(json.dumps(result.model_dump(), ensure_ascii=True))
