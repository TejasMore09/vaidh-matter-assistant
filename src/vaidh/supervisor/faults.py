"""Injected faults: tool outages, write timeouts and real worker kills at a named point."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

Point = Literal[
    "before_proposal_saved",
    "during_proposal",
    "before_write",
    "before_commit",
    "after_commit",
    "after_reply",
    "during_memory_write",
    "during_document_review",
    "parallel_branch",
]
# Points inside one request for a write, then the points of milestone 4.
POINTS: tuple[Point, ...] = (
    "before_proposal_saved",
    "before_write",
    "before_commit",
    "after_commit",
    "after_reply",
)
ALL_POINTS: tuple[Point, ...] = (
    *POINTS,
    "during_proposal",
    "during_memory_write",
    "during_document_review",
    "parallel_branch",
)
WRITE_MODES: dict[str, Point] = {
    "commit_then_timeout_once": "after_commit",
    "fail_before_commit_once": "before_commit",
}


class InjectedTimeout(Exception):
    """The caller gets no result. Whether the effect was saved must be read from the ledger."""


class WorkerKilled(Exception):
    """The worker process was killed at this point. Nobody is waiting for the reply."""


class Faults:
    def __init__(self) -> None:
        self._tools: dict[str, tuple[str, bool]] = {}
        self._timeouts: set[Point] = set()
        self._kills: set[Point] = set()
        self.kill: Callable[[], None] | None = None
        self.kills_fired: list[Point] = []
        self.timeouts_fired: list[Point] = []

    def fail_tool(self, tool: str, error: str, always: bool) -> None:
        self._tools[tool] = (error, always)

    def tool_error(self, tool: str) -> str | None:
        if tool not in self._tools:
            return None
        error, always = self._tools[tool]
        if not always:
            del self._tools[tool]
        return error

    def arm_timeout(self, point: Point) -> None:
        self._timeouts.add(point)

    def arm_kill(self, point: Point) -> None:
        self._kills.add(point)

    def disarm_timeouts(self) -> None:
        self._timeouts.clear()

    def hit(self, point: Point) -> None:
        """Called at each point. Every armed fault fires once, and never again after a relaunch."""
        if point in self._kills:
            self._kills.discard(point)
            self.kills_fired.append(point)
            if self.kill:
                self.kill()
            raise WorkerKilled(point)
        if point in self._timeouts:
            self._timeouts.discard(point)
            self.timeouts_fired.append(point)
            raise InjectedTimeout(point)
