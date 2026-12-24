"""The supervisor's side of the local models: one helper process, started when it is first needed.

The process runs `vaidh.research.host`, which is the only code that imports torch. This side never waits
longer than its time limits. A model that is missing, fails or is too slow raises `ModelProblem`, and the
caller goes on without it and says so.
"""

from __future__ import annotations

import base64
import contextlib
import importlib.util
import json
import os
import queue
import subprocess
import sys
import threading
import time
from typing import Any

from vaidh.core.config import ROOT, LocalModelSettings
from vaidh.supervisor.proctree import StillAlive, Tree

KEY_NAMES = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
NEEDED = ("torch", "transformers", "numpy")


class ModelProblem(Exception):
    """This model cannot be used now. The message is fit to be shown in a result."""


class LocalModels:
    def __init__(self, settings: LocalModelSettings, command: list[str] | None = None) -> None:
        self.settings = settings
        self._command = command
        self._lock = threading.Lock()
        self._tree: Tree | None = None
        self._replies: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._loaded: set[str] = set()
        self._number = 0
        self._lost = 0  # how often the process had to be given up

    # --- the three uses ----------------------------------------------------------------------
    def encode(self, texts: list[str]) -> list[bytes]:
        """One normalised vector for each text, as little-endian float32."""
        found = self._ask("encoder", "encode", {"texts": texts}, self.settings.encode_seconds)
        return [base64.b64decode(vector) for vector in found]

    def rerank(self, query: str, passages: list[str]) -> list[float]:
        args = {"query": query, "passages": passages, "max_length": self.settings.rerank_tokens}
        return self._ask("reranker", "rerank", args, self.settings.rerank_seconds)

    def nli(self, pairs: list[tuple[str, str]]) -> dict[str, Any]:
        """For each (premise, hypothesis) the probabilities for every part of the premise."""
        args = {"pairs": [list(pair) for pair in pairs]}
        return self._ask("nli", "nli", args, self.settings.nli_seconds)

    # --- the process ---------------------------------------------------------------------------
    def _ask(self, model: str, op: str, args: dict[str, Any], seconds: float) -> Any:
        with self._lock:
            if self._tree is None:
                self._start()
            limit = seconds if model in self._loaded else seconds + self.settings.load_seconds
            reply = self._exchange({"op": op, "args": args}, limit, model)
            if not reply["ok"]:
                raise ModelProblem(f"the {model} failed: {reply['error']}")
            self._loaded.add(model)
            return reply["result"]

    def _exchange(self, message: dict[str, Any], seconds: float, name: str) -> dict[str, Any]:
        assert self._tree and self._tree.process.stdin  # noqa: S101
        self._number += 1
        try:
            self._tree.process.stdin.write(json.dumps({"id": self._number, **message}) + "\n")
            self._tree.process.stdin.flush()
        except OSError:
            self._give_up()
            raise ModelProblem(f"the {name} process ended") from None
        end = time.monotonic() + seconds
        while True:
            try:
                reply = self._replies.get(timeout=max(0.0, end - time.monotonic()))
            except queue.Empty:
                self._give_up()
                raise ModelProblem(f"the {name} did not answer within {seconds:.0f} s") from None
            if reply is None:
                self._give_up()
                raise ModelProblem(f"the {name} process ended")
            if reply["id"] == self._number:
                return reply

    def _start(self) -> None:
        if self._lost >= self.settings.max_restarts:
            raise ModelProblem("local models are off: their process was lost too often")
        if self._command is None and (missing := [n for n in NEEDED if importlib.util.find_spec(n) is None]):
            raise ModelProblem(f"local models are not installed ({', '.join(missing)})")
        command = self._command or [sys.executable, "-X", "utf8", "-P", "-m", "vaidh.research.host"]
        env = {k: v for k, v in os.environ.items() if k not in KEY_NAMES}
        env |= {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "CUDA_VISIBLE_DEVICES": ""}
        env |= {"TOKENIZERS_PARALLELISM": "false", "HF_HUB_DISABLE_PROGRESS_BARS": "1"}
        self._replies, self._loaded = queue.Queue(), set()
        self._tree = Tree(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            env=env,
            cwd=ROOT,
        )
        threading.Thread(target=self._read, args=(self._tree, self._replies), daemon=True).start()
        about = {name: model.model_dump() for name, model in self.settings.models.items()}
        first = {"op": "settings", "models": about, "threads": self.settings.threads}
        reply = self._exchange(first, self.settings.load_seconds, "local model")
        if not reply["ok"]:
            self._give_up()
            raise ModelProblem(f"local models could not start: {reply['error']}")

    @staticmethod
    def _read(tree: Tree, replies: queue.Queue[dict[str, Any] | None]) -> None:
        for line in tree.process.stdout or ():
            replies.put(json.loads(line))
        replies.put(None)

    def _give_up(self) -> None:
        self._lost += 1
        self.close()

    def close(self) -> None:
        tree, self._tree = self._tree, None
        if tree is None:
            return
        try:
            tree.kill()
        except StillAlive:
            self._lost = self.settings.max_restarts  # never a second one beside it
        for stream in (tree.process.stdin, tree.process.stdout):
            if stream:
                with contextlib.suppress(OSError):
                    stream.close()
