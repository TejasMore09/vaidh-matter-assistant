"""Decides whether a claim is supported by its passage, from two independent readings.

The local entailment model (NLI) and the language model each read the claim with its source text. This
file turns their readings into one decision. It holds no model and no database, so the same rule runs in
an investigation and on the labelled development set.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from .models import LocalModels, ModelProblem

LlmVerdict = Literal["supported", "partly", "unsupported", "uncertain"]
Opinion = Literal["supports", "contradicts", "none", "not_run"]
CONFIDENT = 0.5


@dataclass(frozen=True)
class Nli:
    opinion: Opinion
    entailment: float = 0.0
    contradiction: float = 0.0
    note: str = ""

    def body(self) -> dict[str, Any]:
        scores = {"entailment": round(self.entailment, 3), "contradiction": round(self.contradiction, 3)}
        return {"opinion": self.opinion, **scores, **({"note": self.note} if self.note else {})}


def nli(models: LocalModels | None, pairs: list[tuple[list[str], str]]) -> list[Nli]:
    """For each claim: its passages as premises, the claim as hypothesis. Long passages are read in
    parts. The best part counts for support; contradiction counts only if no part supports the claim."""
    if models is None:
        return [Nli("not_run", note="local models are not available") for _ in pairs]
    flat = [(premise, claim) for premises, claim in pairs for premise in premises]
    try:
        results = models.nli(flat)["results"] if flat else []
    except ModelProblem as error:
        return [Nli("not_run", note=str(error)) for _ in pairs]
    found, at = [], 0
    for premises, _ in pairs:
        parts = [part for result in results[at : at + len(premises)] for part in result]
        at += len(premises)
        yes = max((p["entailment"] for p in parts), default=0.0)
        no = max((p["contradiction"] for p in parts), default=0.0)
        opinion: Opinion = "supports" if yes >= CONFIDENT else "contradicts" if no >= CONFIDENT else "none"
        found.append(Nli(opinion, yes, no))
    return found


def disagree(llm: LlmVerdict, reading: Nli, silence_counts: bool) -> bool:
    """`silence_counts`: whether an NLI model that sees neither support nor contradiction disagrees with
    a language model that sees support."""
    if reading.opinion == "not_run":
        return False
    if llm == "supported":
        return reading.opinion == "contradicts" or (silence_counts and reading.opinion == "none")
    return llm == "unsupported" and reading.opinion == "supports"


def decide(llm: LlmVerdict, reading: Nli, last: bool, silence_counts: bool) -> str:
    """supported, narrow, rejected, uncertain, or `look_again` for one more reading with wider context."""
    if llm == "uncertain" or disagree(llm, reading, silence_counts):
        return "uncertain" if last else "look_again"
    if llm == "partly":
        return "rejected" if last else "narrow"
    return "supported" if llm == "supported" else "rejected"
