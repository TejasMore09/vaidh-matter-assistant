"""Run configuration: model roles, per-model limits and run bounds, read from config/*.toml."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = ROOT / "config" / "default.toml"
RUNS_DIR = Path(os.environ.get("VAIDH_RUNS") or ROOT / "runs").resolve()  # another place for dry runs

LlmMode = Literal["live", "measure", "record", "replay", "fake"]
SENDS = frozenset({"live", "measure", "record"})  # modes that need a key and count against the quota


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


class SearchSettings(Strict):
    """Stages of the library search: rankings (plain, metadata, bm25), rerank and merge."""

    stages: tuple[Literal["plain", "metadata", "bm25", "rerank", "merge"], ...]
    keyword_profile: Literal["plain", "metadata"] = "plain"
    candidates: int = Field(gt=0)
    rerank_top: int = Field(gt=0)
    fusion_k: int = Field(gt=0)
    per_case: int = Field(gt=0)
    excerpt_chars: int = Field(gt=0)


class LocalModel(Strict):
    model: str
    revision: str
    dtype: Literal["float32", "bfloat16"]
    bytes: int


class LocalModelSettings(Strict):
    threads: int = Field(gt=0)
    load_seconds: float
    encode_seconds: float
    rerank_seconds: float
    nli_seconds: float
    rerank_tokens: int
    max_restarts: int
    models: dict[str, LocalModel]


class InquirySettings(Strict):
    """Limits of one legal investigation, the same for every strategy, and how claims are verified."""

    model_calls: int = Field(gt=0)
    tool_calls: int = Field(gt=0)
    seconds: float
    # Whether the local entailment model takes part, and whether its silence counts as disagreement.
    nli: bool
    nli_silence_counts: bool


class WorkflowSettings(Strict):
    """Limits of one observation window, the same for every workflow strategy."""

    model_calls: int = Field(gt=0)
    seconds: float


class Config(Strict):
    roles: dict[str, str]
    limits: dict[str, ModelLimit]
    llm: LlmSettings
    pause: PauseRule = PauseRule()
    run: RunSettings
    workspace: WorkspaceSettings
    search: SearchSettings
    local: LocalModelSettings
    inquiry: InquirySettings
    workflow: WorkflowSettings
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
