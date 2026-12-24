"""What a tool handler receives and returns. Handlers run in the supervisor, inside the gateway."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from vaidh.core.config import InquirySettings
from vaidh.core.db import Store
from vaidh.core.models import SourceRef
from vaidh.core.scope import Scope
from vaidh.supervisor.faults import Faults

if TYPE_CHECKING:
    from .library import Library


class ToolError(Exception):
    """A refusal or failure the worker is told about."""

    def __init__(self, code: str, message: str, *, retryable: bool = False, **data: Any) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.data = data


@dataclass
class ToolContext:
    store: Store
    scope: Scope
    faults: Faults
    approvers: frozenset[str]
    task_id: str | None = None
    # Runs just before a write is checked, so a late change is seen by the checks.
    before_write: Callable[[str], None] = lambda action_id: None
    library: Library | None = None
    # False when the memory strategy under test keeps no structured memory.
    structured: bool = True
    # True while the request being served is itself an approval by an allowed approver.
    approval_request: bool = False
    # True in a living matter, where one act has one open proposal.
    living: bool = False
    # How claims of a legal investigation are verified.
    inquiry_rules: InquirySettings | None = None
    # Out-of-scope requests that were refused. Kept for the trace, never told to the worker.
    blocked: list[str] = field(default_factory=list)


@dataclass
class ToolResult:
    data: dict[str, Any]
    # Source versions whose text this result contains.
    read: list[SourceRef] = field(default_factory=list)
    # Saved memory, artifacts and follow-ups shown, as (type, uid, version).
    shown: list[tuple[str, str, int]] = field(default_factory=list)
    # What the trace records instead of the data, so it holds IDs and hashes rather than text.
    summary: dict[str, Any] = field(default_factory=dict)


Args = dict[str, str]
Handler = Callable[[ToolContext, Args], ToolResult]


@dataclass(frozen=True)
class ToolSpec:
    description: str
    args: dict[str, str]
    handler: Handler


def required(args: Args, name: str) -> str:
    value = args.get(name, "").strip()
    if not value:
        raise ToolError("missing_argument", f"argument {name!r} is required")
    return value


def split_ids(value: str) -> list[str]:
    return [part.strip() for part in value.replace(";", ",").split(",") if part.strip()]
