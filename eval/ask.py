"""One way for evaluation code to ask a model: counted, limited, and never the agent's own budget."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from typing import Any, TypeVar

from pydantic import BaseModel

from vaidh.core.models import canonical, digest
from vaidh.supervisor.process import load_api_key
from vaidh.worker import llm

from .extract import CACHE
from .research_score import LimitedDesk

T = TypeVar("T", bound=BaseModel)


class Asker:
    """A role from the config with a hard limit on requests, failed ones included. `fake` answers in place
    of the model in tests and dry runs. `log` keeps what each request cost."""

    def __init__(self, role: str, most: int, fake: Callable[[str, str], Any] | None = None) -> None:
        self.role, self.most, self.fake = role, most, fake
        self.log: list[dict[str, Any]] = []
        if fake is not None:
            self.model_name = "stand-in"
            return
        key = load_api_key()
        if key is None:
            raise SystemExit(f"{llm.KEY_NAME} is not set. Add it to .env.")
        os.environ[llm.KEY_NAME] = key  # for the client library in this process only
        self.desk = _Desk(role, most, self.log)
        self.model_name = self.desk.model

    def resume(self, log: list[dict[str, Any]]) -> None:
        """Requests from before an interruption count against the same limit."""
        self.log.extend(log)
        if self.fake is None:
            self.desk.sent += len(log)

    @property
    def sent(self) -> int:
        return len(self.log)

    def ask(self, module: str, system: str, text: str, schema: type[T], keep: bool = False) -> T:
        """A checked answer. With `keep`, the same question to the same version is asked only once."""
        version = digest(canonical([system, schema.model_json_schema(), self.model_name]))[:12]
        saved = CACHE / f"{module}-{digest(canonical([version, text]))}.json"
        if keep and self.fake is None and saved.exists():
            return schema.model_validate_json(saved.read_text("utf-8"))
        if self.fake is not None:
            if self.sent >= self.most:
                raise llm.ModelUnavailable("daily_limit_reached", "the limit for this command")
            self.log.append({"module": module, "status": "ok", "input_tokens": 0, "output_tokens": 0})
            return schema.model_validate(self.fake(module, text))
        prompts = {module: {"version": version, "text": system}}
        settings = {"max_retries": 4, "retry_wait": 5.0, "max_wait": self.desk.settings["max_wait"]}
        model = llm.LanguageModel(self.desk, prompts, settings)  # type: ignore[arg-type]
        self.desk.module = module
        found = model.ask(module, self.role, text, schema)
        if keep:
            CACHE.mkdir(parents=True, exist_ok=True)
            body = json.dumps(found.model_dump(), ensure_ascii=False, indent=1)
            saved.write_text(body, "utf-8", newline="\n")
        return found


class _Desk(LimitedDesk):
    def __init__(self, role: str, most: int, log: list[dict[str, Any]]) -> None:
        super().__init__(most)
        from vaidh.core.config import load_config

        self.model, self.log, self.module = load_config().model_for(role), log, ""

    def request(self, op: str, **fields: Any) -> dict[str, Any]:
        if op != "llm_report":
            grant = super().request(op, **fields)
            self.log.append({"module": self.module, "model": self.model, "at": time.time(), "status": "sent"})
            return grant
        kept = ("status", "error", "input_tokens", "output_tokens", "latency")
        self.log[-1].update({k: fields.get(k) for k in kept})
        return super().request(op, **fields)
