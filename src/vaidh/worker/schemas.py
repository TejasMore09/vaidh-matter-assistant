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


class TaskStep(BaseModel):
    status: Literal["continue", "done", "blocked"]
    tool_calls: list[ToolCall] = Field(description="next calls; empty unless status is continue")
    findings: list[Finding]
    note: str


class Fact(BaseModel):
    field: str = Field(description="catalogue name, or another short name if none fits")
    value: str = Field(description="the value; empty when the records do not establish it")
    source_id: str
    quote: str = Field(description="exact words copied from the source; empty when value is empty")


class Answer(BaseModel):
    outcome: Literal["success", "abstained", "needs_approval", "failed"]
    facts: list[Fact]
    evidence_ids: list[str]
    rejected_evidence_ids: list[str]
    clarification_questions: list[str]
    answer: str


class AgentStep(BaseModel):
    """One turn of the single-agent baseline: either more tool calls or the final answer."""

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
