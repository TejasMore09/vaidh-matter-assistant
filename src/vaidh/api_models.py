"""The shapes of what the API takes and gives. `docs/openapi.json` is generated from them.

Records that are read from the database allow more fields than the ones named here, so that a run saved by
an older or a newer version can still be read. Nothing is dropped, and nothing that is absent is filled in.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from vaidh.sandbox import Break

Edition = Literal["clean_v1", "rag_plain", "rag_metadata"]
Fields = dict[str, JsonValue]


def _open(schema: dict[str, Any]) -> None:
    """More fields are allowed anyway in JSON Schema. Said aloud, it hides the named ones from generators."""
    schema.pop("additionalProperties", None)


class Record(BaseModel):
    model_config = ConfigDict(extra="allow", json_schema_extra=_open)


class Placed(Record):
    """A saved record with its version and the place that decides who may see it."""

    uid: str
    version: int
    org: str
    matter: str
    visibility: str


# --- runs ----------------------------------------------------------------------------------------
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


class TimelineEntry(BaseModel):
    seq: int
    event_id: str
    type: str | None = None
    at: str | None = None
    request_id: str | None = None


class ToolInfo(BaseModel):
    name: str
    description: str
    args: dict[str, str]
    group: Literal["matter", "library", "unit"]
    can_be_switched_off: bool = Field(description="accepted by the sandbox as `disable_tool`")


class KindLimits(BaseModel):
    """What one request of this kind may use. When a limit is reached, the request stops and says so."""

    model_calls: int
    tool_calls: int
    seconds: float


class CallLimits(BaseModel):
    """Limits of one model call. A request has no token limit of its own: it is bounded by these and by its
    number of calls."""

    context_characters: int
    context_tokens: int = Field(description="estimated as four characters per token")
    output_tokens: int


class RunLimits(BaseModel):
    request: KindLimits
    approval: KindLimits
    investigation: KindLimits
    document_review: KindLimits
    each_model_call: CallLimits


# --- requests and approvals ------------------------------------------------------------------------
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


class RequestView(Record):
    turn: int
    request_id: str
    delivery_id: str
    kind: str
    channel: str
    actor_id: str
    matter: str
    visibility: str
    text: str
    attachments: Fields
    at: str | None
    status: str
    outcome: str | None
    answer: str | None
    facts: Fields
    clarification_questions: list[str]
    deliverables: list[Fields]
    evidence_ids: list[str]
    failure: str | None


class SourceName(Record):
    doc_id: str
    label: str


class SourceStatus(SourceName):
    current: bool


ProposalStatus = Literal["proposed", "submitted", "executed", "refused", "stale", "replaced", "cancelled"]


class ProposalAbout(Record):
    """Why a review of new documents proposed it, and what became of it. Empty for other proposals."""

    priority: str | None = None
    depends_on: list[str] = []
    open_fields: list[str] = []
    quote: str | None = None
    reason: str | None = None
    from_window: int | None = None
    replaces: str | None = None
    replaced_by: str | None = None
    cancelled_because: str | None = None


class ProposalView(Placed):
    type: str
    fields: Fields
    payload_hash: str
    status: ProposalStatus
    turn: int
    about: ProposalAbout | None = None
    sources: list[SourceName]


class ProposalLine(Placed):
    type: str
    fields: Fields
    payload_hash: str
    status: ProposalStatus
    turn: int
    owner: str | None
    due: str | None
    about: ProposalAbout
    sources: list[SourceStatus]


class SourceVersion(Record):
    uid: str
    version: int


class ApprovalRecord(Record):
    approval_id: str
    approver: str
    action_id: str
    type: str
    fields: Fields
    payload_hash: str
    source_versions: list[SourceVersion]
    org: str
    matter: str
    visibility: str
    seq: int


class ApprovalView(ApprovalRecord):
    state: Literal["approved", "needs_approval", "carried_out"]
    reason: str


class ApprovalList(BaseModel):
    proposals: list[ProposalView]
    approvals: list[ApprovalView]
    may_approve: bool


# --- the matter ----------------------------------------------------------------------------------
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


class JudgmentText(BaseModel):
    """One judgment of the public library. The offsets of a citation count the Unicode code points of
    `text` in the edition the citation names."""

    document_id: str
    source_version: Edition
    title: str | None
    decided: str | None
    court: str | None
    text: str
    length: int
    source_text_sha256: str | None


class EventInfo(BaseModel):
    seq: int | None
    event_id: str | None
    at: str | None


class Artifact(Placed):
    artifact_id: str
    kind: str
    body: JsonValue
    status: Literal["active", "stale"]


class Quoted(Placed):
    """A statement and the exact place it rests on, if it has one. Offsets count Unicode code points."""

    source_type: Literal["document", "library"] | None
    source: str | None
    source_version: str | None
    span_start: int | None
    span_end: int | None
    quote: str | None
    verified: int
    turn: int


class Item(Quoted):
    artifact_uid: str
    item_id: str
    position: int
    section: str
    label: str
    text: str
    status: Literal["active", "stale", "removed"]


class Claim(Quoted):
    statement: str
    verdict: Literal["supported", "partly", "unsupported", "uncertain"]
    note: str
    status: Literal["active", "stale"]


class Followup(Placed):
    title: str
    owner: str | None
    due: str | None
    owner_quote: str | None = None
    due_quote: str | None = None
    status: Literal["open", "done", "stale"]
    source_uid: str
    source_version: int
    quote: str
    turn: int


class MemoryRecord(Placed):
    key: str
    value: JsonValue
    status: Literal["active", "superseded", "stale", "deleted"]
    assertion: Literal["party_claim", "confirmed", "preference", "lesson"]
    polarity: Literal["supports", "qualifies", "adverse"]
    authority: int
    source_uid: str | None
    source_version: int | None
    quote: str | None


class SavedReceipt(Record):
    action_id: str
    payload_hash: str
    approval_id: str
    type: str
    fields: Fields
    committed_seq: int
    committed_at: str


class Receipt(Record):
    action_id: str
    type: str
    payload_hash: str
    approval_id: str
    actor_id: str
    committed_seq: int
    receipt: SavedReceipt


class Effect(Record):
    """A task, a calendar entry or a message."""

    record_id: str
    body: JsonValue
    org: str
    matter: str
    visibility: str
    origin: Literal["fixture", "action"]
    action_id: str | None
    payload_hash: str | None
    closed_by: str | None


class Review(Record):
    review_id: int
    uid: str
    version: int
    reviewer: str
    material: int
    reason: str
    quote: str
    seq: int


class ResearchRecord(Placed):
    inquiry: int
    type: str
    item: str
    body: Fields
    status: str
    turn: int


class State(BaseModel):
    event: EventInfo
    documents: list[DocumentVersion]
    artifacts: list[Artifact]
    items: list[Item]
    claims: list[Claim]
    followups: list[Followup]
    memory: list[MemoryRecord]
    proposals: list[ProposalView]
    approvals: list[ApprovalRecord]
    receipts: list[Receipt]
    tasks: list[Effect]
    calendar: list[Effect]
    outbox: list[Effect]
    reviews: list[Review]
    requests: list[RequestView]
    research: list[ResearchRecord] = []


class ContextRecord(Record):
    """What one model call was shown, and what was left out and why."""

    context_id: int
    turn: int
    call_id: int | None
    request_id: str
    module: str
    strategy: str
    budget_tokens: int
    used_tokens: int
    included: list[Fields]
    omitted: list[Fields]


class MemoryView(BaseModel):
    memory: list[MemoryRecord]
    claims: list[Claim]
    followups: list[Followup]
    contexts: list[ContextRecord]


class Deleted(BaseModel):
    uid: str
    made_stale: list[str]
    snapshots_cleaned: int
    recorded_responses_removed: int


# --- investigations --------------------------------------------------------------------------------
class InvestigationInfo(BaseModel):
    inquiry: int
    request_id: str | None
    question: str | None
    last_turn: int
    issues: int
    findings: int
    conclusions: int
    reopened: int


class Research(Record):
    """A saved part of an investigation. What the model may leave out is optional."""

    id: str
    status: str


class Issue(Research):
    kind: str | None = None
    question: str
    side_for: str | None = None
    side_against: str | None = None


class CaseFact(Research):
    statement: str
    proven: bool
    standing: str | None = None
    quote: str
    source_id: str
    version: str


class Enquiry(Research):
    issue: str | None = None
    side: str | None = None
    action: str
    query: str | None = None
    why: str | None = None
    round: int | None = None
    result: Fields | None = None


class Evidence(Research):
    issue: str | None = None
    side: str | None = None
    role: str | None = None
    shows: str | None = None
    title: str | None = None
    decided: str | None = None
    document_id: str
    source_version: str
    start: int
    end: int
    quote: str


class FindingSource(BaseModel):
    document_id: str
    title: str | None
    source_version: str
    start: int
    end: int
    quote: str


class Finding(BaseModel):
    claim: str
    status: str
    issue: str | None
    side: str | None
    role: str | None
    statement: str
    sources: list[FindingSource]
    reason: str | None


class Authority(Research):
    name: str | None = None
    citation: str | None = None
    year: str | None = None
    cited_in: str | None = None
    said: str | None = None
    matches: list[Fields] = []


class Challenge(Research):
    target: str
    opposing_reading: str | None = None
    why: str | None = None
    answer: str | None = None
    strength: str | None = None


class ConclusionEffect(Record):
    effect: str | None = None
    why: str | None = None


class Conclusion(Research):
    issue: str | None = None
    statement: str
    strength: str | None = None
    would_change: str | None = None
    claims: list[str] = []
    contrary: list[str] = []
    facts: list[str] = []
    effect: ConclusionEffect | None = None


class Gap(Research):
    issue: str | None = None
    missing: str
    matters: str | None = None


class Stop(Research):
    reason: str | None = None
    note: str | None = None
    rounds: int | None = None


class Investigation(BaseModel):
    inquiry: int
    issues: list[Issue]
    facts: list[CaseFact]
    enquiries: list[Enquiry]
    evidence: list[Evidence]
    findings: list[Finding]
    rejected: list[Finding]
    unavailable_authorities: list[Authority]
    authorities: list[Authority]
    challenges: list[Challenge]
    conclusions: list[Conclusion]
    gaps: list[Gap]
    stops: list[Stop]


class OpenConclusion(Record):
    ref: str
    statement: str
    strength: str | None
    status: str
    would_change: str | None
    gaps: list[str]


class Premise(Record):
    ref: str
    side: Literal["for", "against"]
    text: str


class BearsOn(Record):
    conclusion: str
    statement: str
    tests: list[Premise]
    premises_from: str
    could: list[Literal["strengthen", "weaken", "reverse"]]
    basis: str


class MissingPiece(Record):
    rank: int
    missing: str | None
    matters: str | None
    also_named: list[str]
    gaps: list[str]
    conclusions: int
    bears_on: list[BearsOn]


class MissingEvidence(BaseModel):
    open_conclusions: list[OpenConclusion]
    missing: list[MissingPiece]
    without_a_named_gap: list[str]
    note: str


# --- change and its effects ----------------------------------------------------------------------
class WindowReason(Record):
    rule: str
    material: bool
    why: str
    records: list[str] = []


class WindowDocument(Record):
    doc_id: str
    label: str
    reviewed: bool
    reasons: list[WindowReason]


class Affected(Record):
    ref: str
    how: str
    by: Literal["code", "review"]


class ReviewedProposal(Record):
    action_id: str
    type: str
    fields: Fields
    priority: str | None = None
    depends_on: list[str] = []
    open_fields: list[str] = []
    status: str
    why: str


class DocumentReview(Record):
    doc_id: str
    label: str
    outcome: Literal["new_proposal", "modified_proposal", "cancelled_proposal", "clarification", "no_action"]
    what_changed: str
    quote: str
    reason: str
    question: str
    affected: list[Affected]
    proposals: list[ReviewedProposal]
    corrected: list[str]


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
    documents: list[WindowDocument]
    reviews: list[DocumentReview]


class Changed(Record):
    """A record that a document made stale. `text` is a list of fields for an action, else words."""

    ref: str
    what: str
    text: JsonValue
    rests_on: str | None
    now: str


class Reopened(Changed):
    effect: ConclusionEffect | None = None


class LostApproval(Record):
    ref: str
    what: str
    text: str
    why: str
    used_later: bool


class LeftAlone(Record):
    what: str
    count: int
    why: str
    refs: list[str] = []


class Impact(BaseModel):
    document: str
    version: str
    kind: str
    event: str | None
    seq: int
    replaced: list[str]
    stale: list[Changed]
    reopened_conclusions: list[Reopened]
    approvals_no_longer_valid: list[LostApproval]
    left_alone: list[LeftAlone]


# --- the sandbox -----------------------------------------------------------------------------------
class ServedRequest(Record):
    request_id: str
    kind: str
    turn: int
    status: str | None = None
    outcome: str | None = None
    failure: str | None


class Resent(Record):
    """The same message, delivered a second time. `accepted` is false if it added nothing."""

    request_id: str
    delivery_id: str
    first_turn: int
    accepted: bool
    requests_before: int
    requests_after: int


class NewEffects(Record):
    tasks: int
    calendar: int
    outbox: int
    ledger: int


class BreakResult(Record):
    requests: list[ServedRequest]
    worker_killed: bool | None
    workers_used: int
    tool_calls_refused: int | None
    resent: Resent | None = None
    new_effects: NewEffects
    duplicate_effects: int
    audit_chain_intact: bool


class BreakReport(BaseModel):
    run: str
    copy_of: str
    change: Break
    status: Literal["waiting", "working", "finished"]
    result: BreakResult | None


# --- graph and trace -------------------------------------------------------------------------------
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
    started: Annotated[float | None, Field(description="seconds since 1970")]
    ended: float | None
    input: Any
    output: Any
