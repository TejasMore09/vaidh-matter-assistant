"""What the model must return. Shallow, with every field required, as the API docs advise.

An empty string or list means "nothing here".
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Arg(BaseModel):
    name: str
    value: str


class ToolCall(BaseModel):
    tool: str = Field(description="name of a listed tool")
    args: list[Arg]


class PlanTask(BaseModel):
    id: str = Field(description="short unique ID, such as t1")
    title: str
    deliverable: str = Field(description="snake_case name of what this task produces")
    depends_on: list[str] = Field(description="IDs of tasks whose results this task needs")
    tool_calls: list[ToolCall] = Field(description="first calls this task should make")


class Plan(BaseModel):
    tasks: list[PlanTask]
    stop_condition: str


class Finding(BaseModel):
    statement: str
    source_id: str
    quote: str = Field(description="exact words copied from the source")
    role: Literal["supports", "qualifies", "rejects"]


class Review(BaseModel):
    source_id: str = Field(description="the record reviewed; it must have been read in full")
    material: Literal["yes", "no"] = Field(description="does it matter to an action that is waiting?")
    reason: str
    quote: str = Field(description="exact words from that record which show it")


class TaskStep(BaseModel):
    status: Literal["continue", "done", "blocked"]
    reviews: list[Review] = Field(description="records to review before the tool calls; usually empty")
    tool_calls: list[ToolCall] = Field(description="next calls; empty unless status is continue")
    findings: list[Finding]
    note: str


class Fact(BaseModel):
    field: str = Field(description="catalogue name, or another short name if none fits")
    value: str = Field(description="the value; empty when the records do not establish it")
    source_id: str
    quote: str = Field(description="exact words copied from the source; empty when value is empty")


class Proposal(BaseModel):
    type: Literal["reminder", "task", "message"]
    fields: list[Arg] = Field(description="the arguments prepare_action takes for this type")
    source_ids: list[str] = Field(description="records the action is based on")


class Answer(BaseModel):
    outcome: Literal["success", "abstained", "needs_approval", "failed"]
    facts: list[Fact]
    evidence_ids: list[str]
    rejected_evidence_ids: list[str]
    clarification_questions: list[str]
    reviews: list[Review] = Field(description="records still to review; usually empty")
    proposals: list[Proposal] = Field(
        description="actions to save for approval now, if prepare_action has not saved them already"
    )
    answer: str


class Item(BaseModel):
    """One numbered point of the saved brief."""

    id: str = Field(description="short stable ID; use the ID of a saved item to change that item")
    section: Literal[
        "client_account",
        "other_account",
        "comparison",
        "authorities",
        "missing_evidence",
        "next_steps",
        "open_points",
    ]
    label: Literal["allegation", "submission", "reasoning", "outcome", "fact", "commitment", "gap", "note"]
    text: str
    source_id: str = Field(description="record or judgment the quote comes from; empty for a gap or a note")
    quote: str = Field(description="exact words copied from that source; empty when source_id is empty")


class Followup(BaseModel):
    """Something a person undertook or was asked to do."""

    id: str = Field(description="short stable ID; use a saved ID to change that follow-up")
    title: str
    owner: str = Field(description="who does it; empty when the source leaves it open")
    due: str = Field(description="YYYY-MM-DD; empty when the source sets no date")
    status: Literal["open", "done"]
    source_id: str
    quote: str = Field(description="exact words that state the task, its owner and its date")


class Commitment(BaseModel):
    """One task found in a meeting or message."""

    id: str = Field(description="ID of the saved commitment it changes or repeats; empty when new")
    change: Literal["new", "update", "same"]
    title: str
    quote: str = Field(description="exact words that state the task")
    owner: str = Field(description="a person's name, or: not assigned")
    owner_quote: str = Field(description="exact words that show who does it; empty when not assigned")
    due: str = Field(description="YYYY-MM-DD, or: not agreed")
    due_quote: str = Field(description="exact words that state the date; empty when not agreed")
    status: Literal["open", "done"]


class CommitmentList(BaseModel):
    records: list[Commitment]
    not_commitments: list[str] = Field(description="exact sentences that sound like a task but are none")


class Claim(BaseModel):
    """A claim that was checked against what a source really says."""

    statement: str
    verdict: Literal["supported", "partly", "unsupported", "uncertain"]
    note: str = Field(description="why, including any qualification or contrary material")
    source_id: str
    quote: str = Field(description="exact words of the source that decide the verdict")


class SavedValue(BaseModel):
    key: str = Field(description="catalogue name, or another short snake_case name")
    value: str
    source_id: str
    quote: str
    assertion: Literal["party_claim", "preference", "confirmed"]


class Part(BaseModel):
    """One thing the request asks for."""

    part: str = Field(description="exact words copied from the request")
    status: Literal["answered", "missing", "not_covered"]
    note: str = Field(
        description="answered: where the answer covers it. missing: what is not on record or not available. "
        "not_covered: what still has to be looked up"
    )


class WorkspacePlan(Plan):
    parts: list[str] = Field(
        description="everything the request asks for, one entry each, in exact words copied from the request"
    )


class Report(Answer):
    """The end of a request in a living matter: an answer, plus the work to save."""

    parts: list[Part] = Field(description="every part of the request, and whether this report covers it")
    deliverables: list[str] = Field(
        description="names from the list of deliverables that this report delivers"
    )
    items: list[Item] = Field(description="brief items to add or change; leave out items that stay the same")
    remove_items: list[str] = Field(description="IDs of saved items that are wrong and have no replacement")
    followups: list[Followup]
    claims: list[Claim]
    memories: list[SavedValue]
    apply_actions: list[str] = Field(description="IDs of approved actions still to be carried out")


class ReportStep(BaseModel):
    """One turn of the single agent in a living matter."""

    reviews: list[Review] = Field(description="records to review before the tool calls; usually empty")
    tool_calls: list[ToolCall]
    finished: bool
    final: Report = Field(description="complete only when finished is true")


class Summary(BaseModel):
    summary: str


class Lesson(BaseModel):
    text: str = Field(description="one general working rule")
    trigger: str = Field(description="three to eight words a request has when the rule applies")
    reason: str = Field(description="what in the log this follows from, in general words")


class Lessons(BaseModel):
    lessons: list[Lesson]


class AgentStep(BaseModel):
    """One turn of the single-agent baseline: either more tool calls or the final answer."""

    reviews: list[Review] = Field(description="records to review before the tool calls; usually empty")
    tool_calls: list[ToolCall]
    finished: bool
    final: Answer = Field(description="complete only when finished is true")


class MemoryNote(BaseModel):
    key: str = Field(description="catalogue name, or another short snake_case name if none fits")
    value: str
    quote: str = Field(description="exact words copied from the message")
    assertion: Literal["party_claim", "preference"]


class SessionNotes(BaseModel):
    memories: list[MemoryNote]


class ReviewedAction(BaseModel):
    """An action that a changed document makes necessary. It waits for approval."""

    type: Literal["reminder", "task", "message"]
    title: str
    owner: str = Field(description="a person's name, or: not assigned")
    owner_quote: str = Field(description="exact words that give it to this person; empty when not assigned")
    due: str = Field(description="task: YYYY-MM-DD, or: not agreed")
    hearing_at: str = Field(description="reminder: date and time with offset; empty for other types")
    remind_at: str = Field(description="reminder: date and time with offset, or: not agreed")
    location: str = Field(description="reminder: the place; empty if none is stated")
    recipient: str = Field(description="message: the person; empty for other types")
    text: str = Field(description="message: the text; empty for other types")
    priority: Literal["high", "normal", "low"]
    depends_on: list[str] = Field(description="what has to happen first; usually empty")
    quote: str = Field(description="exact words of the new record on which the action rests")


class AffectedRecord(BaseModel):
    ref: str = Field(description="ref from the list of saved records")
    how: str


class DocumentReview(BaseModel):
    what_changed: str
    quote: str = Field(description="exact words of the new record")
    affected: list[AffectedRecord]
    outcome: Literal["modified_proposal", "cancelled_proposal", "new_proposal", "clarification", "no_action"]
    reason: str
    changes: str = Field(description="ref of the waiting proposal or approval; empty for other outcomes")
    actions: list[ReviewedAction] = Field(description="only for new_proposal and modified_proposal")
    question: str = Field(description="only for clarification")
