"""Runs the model's tool calls through the gateway and keeps what came back."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from typing import Any

from .client import Client, GatewayError
from .schemas import ToolCall

SAFE_TO_REUSE = frozenset({"search_documents", "list_documents", "read_document"})


@dataclass
class Record:
    """One record whose text this worker has been given."""

    doc_id: str
    version: int
    kind: str
    authority: str
    current: bool
    arrived: int
    text: str
    superseded_by: str | None = None


@dataclass
class Done:
    """One executed call with its result or its error."""

    tool: str
    args: dict[str, str]
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    reused: bool = False

    def shown(self) -> dict[str, Any]:
        """Form for a prompt. Record text is left out here because the records are listed once."""
        if self.error:
            detail = {k: v for k, v in self.error.items() if k in {"code", "message", "action_id"}}
            return {"tool": self.tool, "args": self.args, "error": detail}
        result = dict(self.result or {})
        if self.tool == "read_document":
            result.pop("text", None)
        if self.tool == "search_documents":
            result["matches"] = [
                {k: v for k, v in m.items() if k != "excerpt" or not m.get("complete")}
                for m in result.get("matches", [])
            ]
        return {"tool": self.tool, "args": self.args, "result": result}


@dataclass
class Toolbox:
    client: Client
    names: list[str]
    records: dict[str, Record] = field(default_factory=dict)
    # Records we know of by ID only.
    index: dict[str, dict[str, Any]] = field(default_factory=dict)
    _cache: dict[str, Done] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def has(self, name: str) -> bool:
        return name in self.names

    def run(self, call: ToolCall, task_id: str | None = None, reuse: bool = False) -> Done:
        args = {arg.name.strip(): arg.value.strip() for arg in call.args if arg.value.strip()}
        return self.call(call.tool, args, task_id, reuse)

    def call(self, name: str, args: dict[str, str], task_id: str | None = None, reuse: bool = False) -> Done:
        key = json.dumps([name, args], sort_keys=True)
        if reuse and name in SAFE_TO_REUSE:
            with self._lock:
                earlier = self._cache.get(key)
            if earlier:
                return Done(name, args, earlier.result, earlier.error, reused=True)
        if self.client.budget.get("tool_calls_left", 0) <= 0:
            return Done(name, args, error={"code": "budget_exhausted", "message": "no tool calls are left"})
        try:
            done = Done(name, args, result=self.client.tool(name, args, task_id))
        except GatewayError as error:
            done = Done(name, args, error=error.data)
        with self._lock:
            self._cache[key] = done
            self._remember(done)
        return done

    def known(self) -> list[Record]:
        with self._lock:
            return list(self.records.values())

    def forget_searches(self) -> None:
        """After a new record arrives, earlier searches and lists may be incomplete."""
        with self._lock:
            self._cache.clear()

    def replaced(self, doc_ids: list[str], by: str) -> None:
        with self._lock:
            for doc_id in doc_ids:
                if doc_id in self.records:
                    self.records[doc_id].current = False
                    self.records[doc_id].superseded_by = by

    def _remember(self, done: Done) -> None:
        if not done.result:
            return
        if done.tool == "read_document":
            self._keep(done.result, done.result["text"], done.args.get("offset"))
        elif done.tool == "search_documents":
            for match in done.result["matches"]:
                self.index[match["doc_id"]] = match
                if match["complete"]:
                    self._keep(match, match["excerpt"], None)
        elif done.tool == "list_documents":
            for item in done.result["records"]:
                self.index[item["doc_id"]] = item

    def _keep(self, item: dict[str, Any], text: str, offset: str | None) -> None:
        old = self.records.get(item["doc_id"])
        if offset and old and old.version == item["version"]:
            text = old.text + text
        self.records[item["doc_id"]] = Record(
            doc_id=item["doc_id"],
            version=item["version"],
            kind=item["kind"],
            authority=item["authority"],
            current=item["current"],
            arrived=item["arrived"],
            text=text,
            superseded_by=item.get("superseded_by"),
        )
