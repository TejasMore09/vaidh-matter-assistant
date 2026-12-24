"""Run configuration: model roles, per-model limits and run bounds, read from config/*.toml."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = ROOT / "config" / "default.toml"
RUNS_DIR = ROOT / "runs"

LlmMode = Literal["live", "record", "replay", "fake"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ModelLimit(Strict):
    per_minute: int = Field(gt=0)
    per_day: int = Field(gt=0)


class Price(Strict):
    input: float
    output: float
    source: str
    date: str


class PauseRule(Strict):
    """When the provider's errors cluster, no new call is sent for a while."""

    failures: int = Field(default=3, gt=0)
    of_last: int = Field(default=5, gt=0)
    seconds: float = 60.0


class LlmSettings(Strict):
    thinking_level: Literal["minimal", "low", "medium", "high"]
    max_output_tokens: int
    timeout_seconds: float
    max_retries: int = Field(ge=0)
    max_wait: float


class RunSettings(Strict):
    deadline_seconds: float
    max_worker_restarts: int
    max_parallel_tasks: int
    context_chars: int
    history_turns: int


class WorkspaceSettings(Strict):
    context_chars: int
    request_seconds: float
    max_retries: int = Field(ge=0)
    retry_wait: float


class Config(Strict):
    roles: dict[str, str]
    limits: dict[str, ModelLimit]
    llm: LlmSettings
    pause: PauseRule = PauseRule()
    run: RunSettings
    workspace: WorkspaceSettings
    prices: dict[str, Price] = {}

    def model_for(self, role: str, override: str | None = None) -> str:
        """The model for a role. An override applies to the agent roles only, never to the judge."""
        model = self.roles[role]
        if override and role in {"fast", "strong"}:
            model = override
        if model not in self.limits:
            raise ValueError(f"model {model!r} has no limits in config, so it cannot be used")
        return model


def load_config(path: Path = DEFAULT_CONFIG) -> Config:
    return Config.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))
