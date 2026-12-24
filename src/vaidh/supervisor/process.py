"""The worker as a real operating-system process, spoken to with one JSON object per line."""

from __future__ import annotations

import contextlib
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any

from dotenv import dotenv_values

from vaidh.core.config import ROOT

from .proctree import StillAlive, Tree

KEY_NAME = "GEMINI_API_KEY"
NOT_STOPPED = "an old worker process could not be stopped, so no new one was started"
STARTS_WITHIN = 60.0  # seconds for the interpreter to start and say hello


class WorkerGone(Exception):
    """The worker process ended without finishing."""


class WorkerNotStopped(Exception):
    """An old worker may still be running. No other worker may start."""


class DeadlinePassed(Exception):
    pass


def load_api_key() -> str | None:
    """Key from .env, or from the environment. Whitespace is stripped. Never log the result."""
    value = dotenv_values(ROOT / ".env").get(KEY_NAME) or os.environ.get(KEY_NAME) or ""
    return value.strip() or None


def _worker_environment(api_key: str | None) -> dict[str, str]:
    """The worker inherits no secrets and no paths of ours: only what Python needs, plus the key."""
    hidden = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL", "VAIDH")
    env = {k: v for k, v in os.environ.items() if not any(word in k.upper() for word in hidden)}
    if api_key:
        env[KEY_NAME] = api_key
    return env


class WorkerProcess:
    """`generation` is this worker's number. It is stamped on this side of the pipe, so a worker cannot
    pass itself off as a newer one."""

    def __init__(self, api_key: str | None, generation: int = 0) -> None:
        self.generation = generation
        self.gone = False
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._tree = Tree(
            # -P keeps the working directory off the import path.
            [sys.executable, "-X", "utf8", "-P", "-m", "vaidh.worker.main"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env=_worker_environment(api_key),
            cwd=tempfile.gettempdir(),
            text=True,
            encoding="utf-8",
        )
        self._process = self._tree.process
        threading.Thread(target=self._read, daemon=True).start()
        self.pid = self._own_pid()

    def _own_pid(self) -> int:
        """The PID of the interpreter that runs the worker. It says so itself, and the system has to
        confirm that it belongs to the process we started, which can be only a launcher."""
        try:
            pid = self.receive(time.monotonic() + STARTS_WITHIN).get("pid")
        except (WorkerGone, DeadlinePassed):
            pid = None
        if pid not in {p.pid for p in self._tree.members()}:
            self.close()
            raise WorkerGone("the worker did not start")
        return int(pid)

    def _read(self) -> None:
        assert self._process.stdout  # noqa: S101
        for line in self._process.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def send(self, message: dict[str, Any]) -> None:
        assert self._process.stdin  # noqa: S101
        try:
            self._process.stdin.write(json.dumps(message, ensure_ascii=True) + "\n")
            self._process.stdin.flush()
        except OSError as error:
            raise WorkerGone from error

    def receive(self, deadline: float) -> dict[str, Any]:
        while True:
            try:
                line = self._lines.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                raise DeadlinePassed from None
            if line is None:
                raise WorkerGone
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue  # stray output from a library is not a request
            if isinstance(message, dict):
                return message

    def kill(self) -> None:
        """End the worker and everything around it at once, with no chance to clean up. Returns only when
        the worker's own process has ended."""
        if self.gone:
            return
        try:
            self._tree.kill()
        except StillAlive as error:
            raise WorkerNotStopped(str(error)) from error
        self.gone = True

    def close(self) -> None:
        self.kill()
        for stream in (self._process.stdin, self._process.stdout):
            if stream:
                with contextlib.suppress(OSError):
                    stream.close()
