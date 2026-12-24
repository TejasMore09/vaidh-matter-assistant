"""Orchestration strategies by name. Later milestones add variants here."""

from __future__ import annotations

from typing import Any, Protocol

from vaidh.worker.client import Client
from vaidh.worker.llm import LanguageModel
from vaidh.worker.planner import AdaptiveAgent
from vaidh.worker.single_agent import SingleAgent


class Agent(Protocol):
    def run(self) -> dict[str, Any]: ...


def build(name: str, client: Client, llm: LanguageModel, start: dict[str, Any]) -> Agent:
    if name == "single":
        return SingleAgent(client, llm, start)
    if name == "adaptive":
        return AdaptiveAgent(client, llm, start)
    raise ValueError(f"unknown strategy {name!r}")
