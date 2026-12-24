"""Turns the model's final answer into a typed result, and checks it against the quoted sources."""

from __future__ import annotations

from typing import Any

from vaidh.core.catalogue import CATALOGUE, coerce, unsupported_parts

from .schemas import Answer, Fact
from .toolbox import Record


def typed(fact: Fact) -> Any:
    """The fact's value in its field's type. Raises ValueError when it does not fit."""
    if fact.field in CATALOGUE:
        return coerce(fact.field, fact.value)
    return fact.value.strip() or None


def to_result(answer: Answer) -> dict[str, Any]:
    facts: dict[str, Any] = {}
    for fact in answer.facts:
        try:
            value = typed(fact)
        except ValueError:
            value = None
        if value is not None or fact.field not in facts:
            facts[fact.field] = value
    sources = [f.source_id for f in answer.facts if f.value.strip() and f.source_id.strip()]
    rejected = list(dict.fromkeys(answer.rejected_evidence_ids))
    evidence = [i for i in dict.fromkeys([*answer.evidence_ids, *sources]) if i not in rejected]
    return {
        "outcome": answer.outcome,
        "facts": facts,
        "answer": answer.answer,
        "evidence_ids": evidence,
        "rejected_evidence_ids": rejected,
        "clarification_questions": answer.clarification_questions,
    }


def _normal(text: str) -> str:
    return " ".join(text.split())


def problem_with(fact: Fact, records: dict[str, Record], memory: dict[str, Any], actions: list[Any]) -> str:
    """Why this fact cannot be published, or an empty string."""
    if not fact.value.strip():
        return ""
    try:
        value = typed(fact)
    except ValueError as error:
        return str(error)
    if value is None or _is_known(fact.field, value, memory, actions):
        return ""
    record = records.get(fact.source_id)
    if record is None:
        return f"{fact.field}: source {fact.source_id!r} was not read"
    if not record.current:
        newer = f" by {record.superseded_by}" if record.superseded_by else ""
        return f"{fact.field}: source {fact.source_id!r} has been replaced{newer}"
    quote = _normal(fact.quote)
    if not quote or quote not in _normal(record.text):
        return f"{fact.field}: the quote is not in {fact.source_id!r}"
    missing = unsupported_parts(value, quote)
    if missing:
        return f"{fact.field}: the quote does not contain {', '.join(missing)}"
    return ""


def _is_known(field: str, value: Any, memory: dict[str, Any], actions: list[Any]) -> bool:
    """True when saved memory or a saved action, which the supervisor already checked, holds it."""
    remembered = memory.get(field)
    if remembered and remembered["status"] == "active" and remembered["value"] == value:
        return True
    return any(value in (action.get("fields") or {}).values() for action in actions)
