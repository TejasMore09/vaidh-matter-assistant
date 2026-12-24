"""The HTTP API over the same service layer and the same scope checks as the agent.

There is no login. The `X-Actor-Id` header names a person of the run's trusted scenario data, and that
person's scope filters every response. A record outside it looks exactly like one that does not exist.
Work that needs the model runs in its own process (`vaidh story run`, `vaidh serve-waiting`), so
closing the API never interrupts a run, and only one process works on a run at a time.
"""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Response
from fastapi import Request as HttpRequest
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from vaidh import sandbox
from vaidh.core.config import ROOT, RUNS_DIR
from vaidh.core.db import Store
from vaidh.core.scope import Scope
from vaidh.insight import impact, missing
from vaidh.session import approve_proposal, branch_name, desk, forget_memory, new_folder, queue
from vaidh.storyformat import Actor, World
from vaidh.supervisor import investigation, view
from vaidh.supervisor.faults import Faults
from vaidh.supervisor.living import RunBusy, is_busy
from vaidh.tools.actions import approval_status, visible_approvals
from vaidh.tools.base import ToolContext

POLL_SECONDS = 0.4
RUN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,120}")


class Model(BaseModel):
    model_config = ConfigDict(extra="allow")


class RunInfo(BaseModel):
    run: str
    scenario: str
    strategy: str
    memory: str
    llm_mode: str
    busy: bool
    clock: str | None
    seq: int
    last_event: str | None
    waiting_requests: int
    sandbox_of: str | None = None


class PersonInfo(BaseModel):
    actor_id: str
    name: str
    role: str
    matter: str
    may_approve: bool
    may_execute: bool


class StartRun(BaseModel):
    strategy: Literal["adaptive", "single", "pipeline"] = "adaptive"
    memory: Literal["structured", "recent", "full", "summary"] = "structured"
    until: str | None = None


class ResumeRun(BaseModel):
    from_event: str | None = None
    until: str | None = None


class Started(BaseModel):
    run: str
    status: Literal["started"] = "started"


class AskBody(BaseModel):
    text: str
    request_id: str | None = None


class Queued(BaseModel):
    run: str
    request_id: str
    turn: int
    status: Literal["queued"] = "queued"


class ApproveBody(BaseModel):
    action_id: str
    payload_hash: str
    carry_out: bool = False


class Approved(BaseModel):
    approval_id: str
    action_id: str
    request_id: str | None = None


class RequestView(Model):
    turn: int
    request_id: str
    delivery_id: str
    kind: str
    channel: str
    actor_id: str
    matter: str
    visibility: str
    text: str
    attachments: dict[str, Any]
    at: str | None
    status: str
    outcome: str | None
    answer: str | None
    facts: dict[str, Any]
    clarification_questions: list[str]
    deliverables: list[dict[str, Any]]
    evidence_ids: list[str]
    failure: str | None


class DocumentVersion(BaseModel):
    doc_id: str
    version: int
    label: str
    matter: str
    visibility: str
    kind: str
    sha256: str
    arrived_seq: int
    current: bool


class DocumentText(DocumentVersion):
    text: str


class ProposalView(Model):
    uid: str
    version: int
    type: str
    fields: dict[str, Any]
    payload_hash: str
    status: str
    sources: list[dict[str, str]]


class ApprovalView(Model):
    approval_id: str
    approver: str
    action_id: str
    type: str
    fields: dict[str, Any]
    payload_hash: str
    state: Literal["approved", "needs_approval", "carried_out"]
    reason: str


class ApprovalList(BaseModel):
    proposals: list[ProposalView]
    approvals: list[ApprovalView]
    may_approve: bool


class EventInfo(BaseModel):
    seq: int | None
    event_id: str | None
    at: str | None


class State(BaseModel):
    event: EventInfo
    documents: list[DocumentVersion]
    artifacts: list[dict[str, Any]]
    items: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    followups: list[dict[str, Any]]
    memory: list[dict[str, Any]]
    proposals: list[ProposalView]
    approvals: list[dict[str, Any]]
    receipts: list[dict[str, Any]]
    tasks: list[dict[str, Any]]
    calendar: list[dict[str, Any]]
    outbox: list[dict[str, Any]]
    reviews: list[dict[str, Any]]
    requests: list[RequestView]
    research: list[dict[str, Any]] = []


class MemoryView(BaseModel):
    memory: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    followups: list[dict[str, Any]]
    contexts: list[dict[str, Any]]


class Deleted(BaseModel):
    uid: str
    made_stale: list[str]
    snapshots_cleaned: int
    recorded_responses_removed: int


class InvestigationInfo(BaseModel):
    inquiry: int
    request_id: str | None
    question: str | None
    last_turn: int
    issues: int
    findings: int
    conclusions: int
    reopened: int


class Finding(BaseModel):
    claim: str
    status: str
    issue: str | None
    side: str | None
    role: str | None
    statement: str
    sources: list[dict[str, Any]]
    reason: str | None


class Investigation(BaseModel):
    inquiry: int
    issues: list[dict[str, Any]]
    facts: list[dict[str, Any]]
    enquiries: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    findings: list[Finding]
    rejected: list[Finding]
    unavailable_authorities: list[dict[str, Any]]
    authorities: list[dict[str, Any]]
    challenges: list[dict[str, Any]]
    conclusions: list[dict[str, Any]]
    gaps: list[dict[str, Any]]
    stops: list[dict[str, Any]]


class WindowView(BaseModel):
    window_id: int
    event_id: str
    strategy: str
    actor_id: str
    turn: int | None
    decision: Literal["wait", "review", "no_review"]
    reason: str | None
    seq: int
    opened: str
    closed: str | None
    documents: list[dict[str, Any]]
    reviews: list[dict[str, Any]]


class ProposalLine(Model):
    uid: str
    version: int
    type: str
    status: str
    fields: dict[str, Any]
    payload_hash: str
    owner: str | None
    due: str | None
    about: dict[str, Any]
    sources: list[dict[str, Any]]


class Impact(BaseModel):
    document: str
    version: str
    kind: str
    event: str | None
    seq: int
    replaced: list[str]
    stale: list[dict[str, Any]]
    reopened_conclusions: list[dict[str, Any]]
    approvals_no_longer_valid: list[dict[str, Any]]
    left_alone: list[dict[str, Any]]


class MissingEvidence(BaseModel):
    open_conclusions: list[dict[str, Any]]
    missing: list[dict[str, Any]]
    without_a_named_gap: list[str]
    note: str


class BreakReport(BaseModel):
    run: str
    copy_of: str
    change: dict[str, Any]
    status: Literal["waiting", "working", "finished"]
    result: dict[str, Any] | None


class Node(BaseModel):
    id: str
    type: str
    label: str
    version: int
    status: str


class Edge(BaseModel):
    child: str
    parent: str
    parent_version: int
    current: bool


class Graph(BaseModel):
    nodes: list[Node]
    edges: list[Edge]


class TraceRow(BaseModel):
    n: int
    ts: str
    seq: int
    turn: int
    task_id: str | None
    kind: str
    name: str
    status: str
    started: float | None
    ended: float | None
    input: Any
    output: Any


class TimelineEntry(BaseModel):
    seq: int
    event_id: str
    type: str | None = None
    at: str | None = None
    request_id: str | None = None


class Session:
    """One read of one run as one person. The database is opened read-only."""

    def __init__(self, store: Store, world: World, actor: Actor) -> None:
        self.store, self.world, self.actor = store, world, actor
        self.scope: Scope = actor.scope


router = APIRouter()


def folder_of(run: str, http: HttpRequest) -> Path:
    folder = http.app.state.runs / run
    if not RUN_NAME.fullmatch(run) or not (folder / "state.sqlite").exists():
        raise HTTPException(404, "no such run")
    return folder


def opened(folder: Annotated[Path, Depends(folder_of)]) -> Iterator[tuple[Store, World]]:
    store = Store(folder / "state.sqlite", folder.name, readonly=True)
    try:
        yield store, _world(store)
    finally:
        store.close()


def _world(store: Store) -> World:
    saved = store.load_state("world") if _has_state(store) else None
    if saved is None:
        raise HTTPException(404, "no such run")
    return World.model_validate(saved)


def person(world: World, actor_id: str | None) -> Actor:
    if not actor_id:
        raise HTTPException(400, "send the X-Actor-Id header")
    try:
        return world.actor(actor_id)
    except KeyError:
        raise HTTPException(403, "this person is not part of the run") from None


Folder = Annotated[Path, Depends(folder_of)]
Opened = Annotated[tuple[Store, World], Depends(opened)]


def session(found: Opened, x_actor_id: Annotated[str | None, Header()] = None) -> Session:
    return Session(*found, person(found[1], x_actor_id))


As = Annotated[Session, Depends(session)]


# --- runs --------------------------------------------------------------------------------
@router.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/api/runs", response_model=list[RunInfo])
def list_runs(http: HttpRequest) -> list[RunInfo]:
    found = []
    for path in sorted(
        http.app.state.runs.glob("*/state.sqlite"), key=lambda p: p.stat().st_mtime, reverse=True
    ):
        store = Store(path, path.parent.name, readonly=True)
        try:
            if _has_state(store) and store.load_state("world"):
                found.append(_info(path.parent, store))
        finally:
            store.close()
    return found


@router.post("/api/runs", response_model=Started, status_code=202)
def start_run(body: StartRun, http: HttpRequest) -> Started:
    folder = new_folder(body.strategy, "story")
    command = ["story", "run", "--strategy", body.strategy, "--memory", body.memory]
    http.app.state.launch([*command, "--name", folder.name, *_until(body.until)], folder.name)
    return Started(run=folder.name)


@router.get("/api/runs/{run}", response_model=RunInfo)
def run_info(folder: Folder, found: Opened) -> RunInfo:
    return _info(folder, found[0])


@router.post("/api/runs/{run}/resume", response_model=Started, status_code=202)
def resume_run(run: str, body: ResumeRun, folder: Folder, found: Opened, http: HttpRequest) -> Started:
    """Continue a stopped story run, or start a copy of it from the state saved at an event."""
    _refuse_if_busy(folder)
    if body.from_event and body.from_event not in view.event_numbers(found[0]):
        raise HTTPException(404, "the run has no such event")
    source, name = run, run
    if body.from_event:
        source, name = f"{run}@{body.from_event}", branch_name(run, body.from_event)
    http.app.state.launch(["story", "run", "--resume", source, "--name", name, *_until(body.until)], name)
    return Started(run=name)


@router.get("/api/runs/{run}/actors", response_model=list[PersonInfo])
def actors(found: Opened) -> list[PersonInfo]:
    """The people of the run: a trusted test context, not a login."""
    return [
        PersonInfo(
            actor_id=a.actor_id,
            name=a.name,
            role=a.role,
            matter=a.scope.matter,
            may_approve=a.may_approve,
            may_execute=a.scope.may_execute,
        )
        for a in found[1].actors
    ]


@router.get("/api/runs/{run}/events", response_model=list[TimelineEntry])
def events(me: As) -> list[TimelineEntry]:
    """Every event number, for the time control. Details only where the person may see them."""
    shown = {
        row["seq"]: row["input"]
        for row in view.trace(me.store, me.scope, limit=100_000)
        if row["kind"] == "event" and isinstance(row["input"], dict) and "event_id" in row["input"]
    }
    entries = []
    for event_id, seq in view.event_numbers(me.store).items():
        seen = shown.get(seq, {})
        details = {"type": seen.get("type"), "at": seen.get("logical_time")}
        entries.append(
            TimelineEntry(seq=seq, event_id=event_id, request_id=seen.get("request_id"), **details)
        )
    return entries


# --- requests ----------------------------------------------------------------------------
@router.get("/api/runs/{run}/requests", response_model=list[RequestView])
def requests(me: As) -> list[dict[str, Any]]:
    return view.turns(me.store, me.scope)


@router.get("/api/runs/{run}/requests/{request_id}", response_model=RequestView)
def request(request_id: str, me: As) -> dict[str, Any]:
    for line in view.turns(me.store, me.scope):
        if line["request_id"] == request_id:
            return line
    raise HTTPException(404, "no such request")


@router.post("/api/runs/{run}/requests", response_model=Queued, status_code=202)
def ask(run: str, body: AskBody, me: As, folder: Folder, http: HttpRequest) -> Queued:
    """Send one request as this person. Follow it with the stream or the request endpoint."""
    if not body.text.strip():
        raise HTTPException(422, "the request has no text")
    name = body.request_id or f"ask-{uuid.uuid4().hex[:8]}"
    turn = _queue(folder, me.actor.actor_id, body.text, name, "request")
    http.app.state.launch(["serve-waiting", run], run)
    return Queued(run=run, request_id=name, turn=turn)


# --- approvals ---------------------------------------------------------------------------
@router.get("/api/runs/{run}/approvals", response_model=ApprovalList)
def approvals(me: As) -> dict[str, Any]:
    found = view.state(me.store, me.scope)
    approvers = me.world.approvers(me.scope.matter)
    ctx = ToolContext(me.store, me.scope, Faults(), approvers)
    status = {a.approval_id: approval_status(ctx, a) for a in visible_approvals(ctx)}
    done = {r["action_id"] for r in found["receipts"]}
    listed = []
    for row in found["approvals"]:
        state, reason = status[row["approval_id"]]
        if row["action_id"] in done:
            state, reason = "carried_out", "the ledger has the receipt"
        listed.append({**row, "state": state, "reason": reason})
    waiting = [p for p in found["proposals"] if p["status"] == "proposed"]
    return {"proposals": waiting, "approvals": listed, "may_approve": me.actor.actor_id in approvers}


@router.post("/api/runs/{run}/approvals", response_model=Approved, status_code=201)
def approve(
    run: str, body: ApproveBody, me: As, folder: Folder, http: HttpRequest, response: Response
) -> Approved:
    """Approve exactly the proposal that was shown: its hash must still match. With `carry_out`,
    the approver's own request to carry it out is queued as well."""
    name = None
    try:
        with desk(folder) as living:
            approval_id = approve_proposal(living, me.actor.actor_id, body.action_id, body.payload_hash)
            if body.carry_out:
                name = f"approve-{approval_id}"
                text = f"Approved: carry out action {body.action_id} exactly as approved."
                queue(living, me.actor.actor_id, text, name, "approval")
    except RunBusy as error:
        raise HTTPException(409, str(error)) from None
    except KeyError:
        raise HTTPException(404, "no such proposal") from None
    except PermissionError as error:
        raise HTTPException(403, str(error)) from None
    except ValueError as error:
        raise HTTPException(409, str(error)) from None
    if name:
        response.status_code = 202
        http.app.state.launch(["serve-waiting", run], run)
    return Approved(approval_id=approval_id, action_id=body.action_id, request_id=name)


# --- the matter --------------------------------------------------------------------------
@router.get("/api/runs/{run}/state", response_model=State)
def state(
    me: As, event: Annotated[str | None, Query(description="event ID or number; now if left out")] = None
) -> dict[str, Any]:
    """The saved state as it stood right after an event. A record deleted later stays deleted."""
    return view.state(me.store, me.scope, _seq(me.store, event))


@router.get("/api/runs/{run}/documents", response_model=list[DocumentVersion])
def documents(me: As) -> list[dict[str, Any]]:
    return view.documents(me.store, me.scope, me.store.seq)


@router.get("/api/runs/{run}/documents/{doc_id}", response_model=DocumentText)
def document_text(doc_id: str, me: As, version: str | None = None) -> dict[str, Any]:
    """Exact text of one version, by number or label. The newest one if left out."""
    for line in reversed(view.documents(me.store, me.scope, me.store.seq)):
        if line["doc_id"] == doc_id and version in {None, str(line["version"]), line["label"]}:
            row = me.store.one(
                "SELECT text FROM documents WHERE doc_id = ? AND matter = ? AND org = ? AND version = ?",
                doc_id,
                line["matter"],
                me.scope.org,
                line["version"],
            )
            return {**line, "text": row["text"] if row else ""}
    raise HTTPException(404, "no such document")


@router.get("/api/runs/{run}/memory", response_model=MemoryView)
def memory(me: As) -> dict[str, Any]:
    """Saved memory, claims and follow-ups, and what each request's context included or left out."""
    found = view.state(me.store, me.scope)
    return {
        **{name: found[name] for name in ("memory", "claims", "followups")},
        "contexts": view.contexts(me.store, me.scope),
    }


@router.delete("/api/runs/{run}/memory/{key}", response_model=Deleted)
def delete_memory(key: str, me: As, folder: Folder) -> dict[str, Any]:
    """Delete one memory for good: every version, snapshot copy and recorded prompt loses the text.
    What was built from it is marked stale. Only a person who may approve actions can do this."""
    try:
        with desk(folder) as living:
            return forget_memory(living, me.actor.actor_id, key)
    except RunBusy as error:
        raise HTTPException(409, str(error)) from None
    except KeyError:
        raise HTTPException(404, "no such memory") from None
    except PermissionError as error:
        raise HTTPException(403, str(error)) from None


@router.get("/api/runs/{run}/investigations", response_model=list[InvestigationInfo])
def investigations(me: As) -> list[dict[str, Any]]:
    """The legal investigations of the matter, each with how many conclusions a change has reopened."""
    if not me.store.one("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'research'"):
        return []  # saved before investigations existed
    return investigation.listing(_reading(me))


@router.get("/api/runs/{run}/investigations/{inquiry}", response_model=Investigation)
def one_investigation(inquiry: int, me: As) -> dict[str, Any]:
    """Issues with both positions, enquiries with their reasons, evidence, findings with quotes and
    offsets, rejected claims, challenges, conclusions, authorities that are not available, and gaps."""
    ctx = _reading(me)
    if not any(row["inquiry"] == inquiry for row in investigations(me)):
        raise HTTPException(404, "no such investigation")
    return investigation.view(ctx, inquiry)


def _reading(me: Session) -> ToolContext:
    return ToolContext(me.store, me.scope, Faults(), frozenset())


@router.get("/api/runs/{run}/windows", response_model=list[WindowView])
def windows(me: As) -> list[dict[str, Any]]:
    """The observation windows after document changes: what the workflow strategy decided and why, and how
    the review of each document ended."""
    return view.windows(me.store, me.scope)


@router.get("/api/runs/{run}/proposals", response_model=list[ProposalLine])
def proposals(me: As, status: str | None = None) -> list[dict[str, Any]]:
    """Every proposal with its owner, due date and sources, also those replaced, cancelled or carried out.
    An owner or a date that nobody named is null."""
    return [p for p in view.proposals(me.store, me.scope) if status in {None, p["status"]}]


@router.get("/api/runs/{run}/documents/{doc_id}/impact", response_model=Impact)
def document_impact(doc_id: str, me: As, version: str | None = None) -> dict[str, Any]:
    """What one version of a document did: what became stale, which conclusions reopened, which approvals
    stopped being valid, and what was left alone and why. Read from the saved records; no model is used."""
    try:
        return impact.change_impact(me.store, doc_id, version, me.scope)
    except impact.NoDocument:
        raise HTTPException(404, "no such document") from None


@router.get("/api/runs/{run}/missing-evidence", response_model=MissingEvidence)
def missing_evidence(me: As, inquiry: int | None = None) -> dict[str, Any]:
    """For each open conclusion: the missing evidence, the premise it would test, and whether it could
    strengthen, weaken or reverse the conclusion. Ranked by how many conclusions depend on it."""
    return missing.missing_evidence(me.store, me.scope, inquiry)


# --- the sandbox -------------------------------------------------------------------------
@router.post("/api/runs/{run}/break", response_model=Started, status_code=202)
def break_it(body: sandbox.Break, me: As, folder: Folder, http: HttpRequest) -> Started:
    """Break a copy: kill the worker at a point, switch a tool off, or change a document. The run in the
    address is only read. The answer names the copy; read what happened from its `break` endpoint."""
    if body.from_event and body.from_event not in view.event_numbers(me.store):
        raise HTTPException(404, "the run has no such event")
    _refuse_if_busy(folder)
    try:
        copy = sandbox.make_copy(folder, body, me.actor.actor_id)
    except sandbox.CannotBreak as error:
        raise HTTPException(422, str(error)) from None
    http.app.state.launch(["sandbox-serve", copy.name], copy.name)
    return Started(run=copy.name)


@router.get("/api/runs/{run}/break", response_model=BreakReport)
def break_report(me: As, folder: Folder) -> BreakReport:
    """What was broken in this copy, and what came of it."""
    about = sandbox.is_copy(me.store)
    if about is None or about["by"] != me.actor.actor_id:
        raise HTTPException(404, "this run is not a sandbox copy of yours")
    result = me.store.load_state("sandbox_result")
    status = "finished" if result else "working" if is_busy(folder) else "waiting"
    return BreakReport(
        run=folder.name, copy_of=about["copy_of"], change=about["change"], status=status, result=result
    )


@router.get("/api/runs/{run}/graph", response_model=Graph)
def graph(me: As) -> dict[str, Any]:
    return view.graph(me.store, me.scope)


@router.get("/api/runs/{run}/trace", response_model=list[TraceRow])
def trace(me: As, after: int = 0, limit: Annotated[int, Query(ge=1, le=2000)] = 500) -> list[dict[str, Any]]:
    return view.trace(me.store, me.scope, after, limit)


@router.get("/api/runs/{run}/stream", response_class=StreamingResponse)
async def stream(
    folder: Folder,
    actor: Annotated[str | None, Query(description="same as the header; EventSource sends none")] = None,
    x_actor_id: Annotated[str | None, Header()] = None,
    last_event_id: Annotated[str | None, Header()] = None,
    after: int = 0,
    follow: bool = True,
) -> StreamingResponse:
    """Server-sent events: `trace` for each new trace row, `run` when the run starts or stops
    working. With `follow=false` the stream ends once everything saved so far was sent."""
    store = Store(folder / "state.sqlite", folder.name, readonly=True)
    try:
        scope = person(_world(store), x_actor_id or actor).scope
    except HTTPException:
        store.close()
        raise
    start_at = int(last_event_id) if last_event_id and last_event_id.isdigit() else after
    body = _stream(folder, store, scope, start_at, follow)
    return StreamingResponse(body, media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


def create_app(runs: Path = RUNS_DIR, web: Path = ROOT / "web" / "out", launch: Any = None) -> FastAPI:
    app = FastAPI(title="VAIDH matter API", version="1", summary="A living legal matter, seen as one person")
    app.state.runs, app.state.launch = runs, launch or _launch
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["*"],
    )
    app.include_router(router)
    if web.is_dir():
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    return app


def _queue(folder: Path, actor_id: str, text: str, name: str, kind: str) -> int:
    try:
        with desk(folder) as living:
            turn = queue(living, actor_id, text, name, kind)
    except RunBusy as error:
        raise HTTPException(409, str(error)) from None
    if turn is None:
        raise HTTPException(409, "a request with this ID was already delivered")
    return turn


def _launch(arguments: list[str], run: str) -> None:
    """Start the command line in its own process. Its output goes to a log beside the run."""
    logs = RUNS_DIR / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    with (logs / f"{run}.log").open("ab") as log:
        subprocess.Popen(
            [sys.executable, "-m", "vaidh.cli", *arguments],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
        )


def _until(event_id: str | None) -> list[str]:
    if event_id and not RUN_NAME.fullmatch(event_id):
        raise HTTPException(422, "no such event")
    return ["--until", event_id] if event_id else []


def _refuse_if_busy(folder: Path) -> None:
    if is_busy(folder):
        raise HTTPException(409, f"run {folder.name} is being worked on")


def _has_state(store: Store) -> bool:
    return store.one("SELECT 1 FROM sqlite_master WHERE name = 'run_state'") is not None


def _info(folder: Path, store: Store) -> RunInfo:
    saved, numbers = store.load_state("options", {}), view.event_numbers(store)
    waiting = store.one("SELECT COUNT(*) AS n FROM turns WHERE status IN ('queued', 'running')")
    return RunInfo(
        run=folder.name,
        scenario=store.load_state("world")["scenario_id"],
        strategy=saved.get("strategy", ""),
        memory=saved.get("memory", ""),
        llm_mode=saved.get("llm_mode", ""),
        busy=is_busy(folder),
        clock=store.load_state("clock"),
        seq=store.seq,
        last_event=max(numbers, key=lambda name: numbers[name]) if numbers else None,
        waiting_requests=int(waiting["n"]) if waiting else 0,
        sandbox_of=(sandbox.is_copy(store) or {}).get("copy_of"),
    )


def _seq(store: Store, event: str | None) -> int | None:
    if event is None:
        return None
    numbers = view.event_numbers(store)
    if event in numbers:
        return numbers[event]
    if event.isdigit() and int(event) in numbers.values():
        return int(event)
    raise HTTPException(404, "the run has no such event")


async def _stream(folder: Path, store: Store, scope: Scope, after: int, follow: bool) -> AsyncIterator[str]:
    busy: bool | None = None
    quiet = 0.0
    try:
        while True:
            last = store.one("SELECT COALESCE(MAX(n), 0) AS n FROM trace")
            newest = int(last["n"]) if last else 0
            while after < newest:
                page = view.trace(store, scope, after, 200)
                for row in page:
                    yield _event("trace", row, row["n"])
                shown = page[-1]["n"] if page else 0
                after = shown if len(page) == 200 else max(newest, shown)
            now_busy = is_busy(folder)
            if now_busy != busy:
                busy, quiet = now_busy, 0.0
                yield _event("run", {"busy": busy, "last": newest}, None)
            if not follow:
                return
            await asyncio.sleep(POLL_SECONDS)
            quiet += POLL_SECONDS
            if quiet >= 15:
                quiet = 0.0
                yield ": still here\n\n"
    finally:
        store.close()


def _event(name: str, data: dict[str, Any], id_: int | None) -> str:
    head = f"id: {id_}\n" if id_ is not None else ""
    return f"{head}event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
