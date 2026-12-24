"""Did the report cover what was asked, and does its outcome say so?

The parts come from the request itself: each is a piece of its text. Code checks that they are, that
together they reach every sentence that asks for something, and that the outcome fits the parts.
"""

from __future__ import annotations

import re
from typing import Any

from vaidh.core.text import locate, normalise
from vaidh.tools.base import ToolContext

STATUSES = ("answered", "missing", "not_covered")
PARTLY = "partly_answered"
_ASKS = re.compile(
    r"\?|^\s*(?:please|also|and|then|now)?\s*,?\s*(?:show|give|tell|list|prepare|update|draft|check|find|explain|"
    r"compare|review|summari[sz]e|catch|open|send|save|make|write|keep|use|attach|add|remind|ask|look|confirm|"
    r"identify|describe|set|record|note|create|cancel|move|search|read)\b",
    re.I,
)


def parts(raw: dict[str, Any]) -> list[dict[str, str]]:
    found = []
    for item in raw.get("parts") or []:
        if isinstance(item, dict) and str(item.get("part") or "").strip():
            status = item.get("status") if item.get("status") in STATUSES else "not_covered"
            found.append(
                {"part": str(item["part"]), "status": str(status), "note": str(item.get("note") or "")}
            )
    return found


def request_text(ctx: ToolContext) -> str:
    row = ctx.store.one("SELECT text FROM turns WHERE turn = ?", ctx.store.turn)
    return row["text"] if row else ""


def asking(text: str) -> list[tuple[int, int]]:
    """Sentences of the request that ask for something."""
    found = [m.span() for m in re.finditer(r"[^\n.?!]+(?:[.?!]+(?=\s|$)|\.(?=\S)[^\n.?!]*)*[.?!]*", text)]
    return [(a, b) for a, b in found if _ASKS.search(text[a:b])]


def unreached(text: str, named: list[str]) -> list[str]:
    """Asking sentences that no named part touches."""
    spans = [span for part in named if (span := locate(part.lower(), text.lower()))]
    return [text[a:b].strip() for a, b in asking(text) if not any(s < b and e > a for s, e in spans)]


def problems(ctx: ToolContext, raw: dict[str, Any]) -> list[str]:
    text, listed = request_text(ctx), parts(raw)
    if not text or raw.get("outcome") == "failed":
        return []
    found = [
        f"part {p['part'][:60]!r} is not in the words of the request"
        for p in listed
        if normalise(p["part"]).lower() not in normalise(text).lower()
    ]
    found += [
        f"no part covers this sentence of the request: {s!r}"
        for s in unreached(text, [p["part"] for p in listed])
    ]
    found += [
        f"part {p['part'][:60]!r} is not covered: answer it, or say what is missing and mark it missing"
        for p in listed
        if p["status"] == "not_covered"
    ]
    return found


def outcome(ctx: ToolContext, raw: dict[str, Any], result: dict[str, Any]) -> str:
    """The outcome that fits the parts. An answered question is not an abstention, and a report that
    leaves a part open is not a full success. A proposal that waits, and a failure, stay as they are."""
    said, listed = result["outcome"], result["parts"]
    if said in {"failed", "needs_approval"}:
        return said
    answered = [p for p in listed if p["status"] == "answered"]
    if not result["answer"].strip():
        return said
    if not listed:
        # Without parts, only a value withheld from an otherwise verified report is told apart.
        fits = raw.get("outcome") if result["deliverables"] else said
        fits = fits if fits in {"success", "abstained"} else said
    elif len(answered) == len(listed):
        fits = "success"
    else:
        fits = PARTLY if answered else "abstained"
    if fits != raw.get("outcome"):
        ctx.store.trace("audit", "outcome_corrected", input={"said": raw.get("outcome")}, output={"is": fits})
    return str(fits)
