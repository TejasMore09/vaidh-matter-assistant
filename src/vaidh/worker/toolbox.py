"""Runs the model's tool calls through the gateway and keeps what came back."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from typing import Any

from .client import Client, GatewayError
from .schemas import ToolCall

SAFE_TO_REUSE = frozenset(
    {"search_documents", "list_documents", "read_document", "search_library", "open_passage"}
)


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
    label: str = ""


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
        if self.tool == "search_library":
            result["passages"] = [
                {k: v for k, v in p.items() if k in {"document_id", "title", "start", "end", "score"}}
                for p in result.get("passages", [])
            ]
        if self.tool == "open_passage":
            result.pop("text", None)
        return {"tool": self.tool, "args": self.args, "result": result}


@dataclass
class Toolbox:
    client: Client
    names: list[str]
    records: dict[str, Record] = field(default_factory=dict)
    # Records we know of by ID only.
    index: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Library passages by position, each kept once.
    passages: dict[tuple[str, str, int, int], dict[str, Any]] = field(default_factory=dict)
    _cache: dict[str, Done] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def has(self, name: str) -> bool:
        return name in self.names

    def run(self, call: ToolCall, task_id: str | None = None, reuse: bool = False) -> Done:
        args = {arg.name.strip(): arg.value.strip() for arg in call.args if arg.value.strip()}
        return self.call(call.tool, args, task_id, reuse)

    def call(self, name: str, args: dict[str, str], task_id: str | None = None, reuse: bool = False) -> Done:
        key = json.dumps([name, args], sort_keys=True)
        # News that no one has looked at yet may have changed what an earlier call returned.
        safe = name in SAFE_TO_REUSE or name.startswith("unit_")
        if reuse and safe and not self.client.has_notices:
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

    def found_passages(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self.passages.values())

    def known(self) -> list[Record]:
        with self._lock:
            return list(self.records.values())

    def forget_searches(self) -> None:
        """After a new record arrives, earlier searches and lists may be incomplete."""
        with self._lock:
            self._cache.clear()

    def version_of(self, doc_id: str) -> int:
        with self._lock:
            return self.records[doc_id].version if doc_id in self.records else 0

    def replaced(self, doc_ids: list[str], by: str, version: int) -> None:
        with self._lock:
            for doc_id in doc_ids:
                newest = doc_id == by and doc_id in self.records and self.records[doc_id].version >= version
                if doc_id in self.records and not newest:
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
        elif done.tool == "search_library":
            for passage in done.result["passages"]:
                self._keep_passage(passage)
        elif done.tool == "open_passage":
            self._keep_passage(done.result)

    def _keep_passage(self, p: dict[str, Any]) -> None:
        self.passages[(p["document_id"], p["source_version"], p["start"], p["end"])] = p

    def _keep(self, item: dict[str, Any], text: str, offset: str | None) -> None:
        name = item["doc_id"]
        old = self.records.get(name)
        if old and old.version > item["version"]:
            name = f"{name} ({item['label']})"  # an earlier version, kept beside the newest one
            old = self.records.get(name)
        if offset and old and old.version == item["version"]:
            text = old.text + text
        self.records[name] = Record(
            doc_id=item["doc_id"],
            version=item["version"],
            kind=item["kind"],
            authority=item["authority"],
            current=item["current"],
            arrived=item["arrived"],
            text=text,
            superseded_by=item.get("superseded_by"),
            label=item.get("label", ""),
        )
