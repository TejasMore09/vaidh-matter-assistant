"""The worker's side of the line protocol. Safe to use from several threads at once."""

from __future__ import annotations

import json
import os
import queue
import threading
import time
from typing import Any, TextIO


class GatewayError(Exception):
    def __init__(self, error: dict[str, Any]) -> None:
        super().__init__(str(error.get("message", error.get("code"))))
        self.code = str(error.get("code"))
        self.retryable = bool(error.get("retryable"))
        self.data = error


class Client:
    def __init__(self, source: TextIO, sink: TextIO) -> None:
        self._sink = sink
        self._write = threading.Lock()
        self._waiting: dict[int, queue.Queue[dict[str, Any]]] = {}
        self._next = 0
        self._sink.write(json.dumps({"op": "hello", "pid": os.getpid()}) + "\n")
        self._sink.flush()
        self.starts: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self.budget: dict[str, int] = {}
        self._notices: list[dict[str, Any]] = []
        threading.Thread(target=self._read, args=(source,), daemon=True).start()

    def _read(self, source: TextIO) -> None:
        for line in source:
            message = json.loads(line)
            if message.get("op") == "start":
                self.budget = message["budget"]
                self.starts.put(message)
                continue
            self.budget = message.get("budget", self.budget)
            with self._write:
                self._notices += message.get("notices", [])
                waiting = self._waiting.pop(message["id"], None)
            if waiting:
                waiting.put(message)
        self.starts.put(None)

    def request(self, op: str, **fields: Any) -> dict[str, Any]:
        inbox: queue.Queue[dict[str, Any]] = queue.Queue()
        with self._write:
            self._next += 1
            number = self._next
            self._waiting[number] = inbox
            self._sink.write(json.dumps({"id": number, "op": op, **fields}) + "\n")
            self._sink.flush()
        reply = inbox.get()
        if not reply["ok"]:
            raise GatewayError(reply["error"])
        return reply["result"]

    def tool(self, name: str, args: dict[str, str], task_id: str | None = None) -> dict[str, Any]:
        return self.request("tool", name=name, args=args, task_id=task_id)

    def emit(self, kind: str, body: dict[str, Any], task_id: str | None = None) -> None:
        self.request("emit", kind=kind, body=body, task_id=task_id)

    @property
    def has_notices(self) -> bool:
        return bool(self._notices)

    def take_notices(self) -> list[dict[str, Any]]:
        with self._write:
            taken, self._notices = self._notices, []
        return taken


def sleep(seconds: float) -> None:
    time.sleep(seconds)
