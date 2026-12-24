"""Starts a legal investigation in a living matter, and publishes its result.

An investigation is a request of its own kind. Its person, scope, budget and trace work like those of any
other request. What it finds is kept by `inquiry.py`, so a later request can take it up again.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import TYPE_CHECKING, Any

from vaidh.core.graph import Node, link, turn_node
from vaidh.tools.base import ToolContext
from vaidh.tools.citations import title_of
from vaidh.tools.documents import visible_documents
from vaidh.tools.library import LibraryError, _remember

from . import inquiry

if TYPE_CHECKING:
    from .living import Living

# A sentence ends at a stop before a capital letter, but not inside `A v. B`, `Mr. X` or `No. 5`.
SENTENCE = re.compile(r"(?<!\bv\.)(?<!\bvs\.)(?<!\b[A-Z]\.)(?<!\b(?:Mr|Dr|No)\.)(?<=[.!?])\s+(?=[A-Z\"'(\[])")


def assignment(living: Living, row: sqlite3.Row) -> dict[str, Any]:
    """What the worker gets: the question, the client records this person may read, and the leads."""
    ctx = living.gateway.context()
    given = json.loads(row["attachments"])
    if claims := given.get("claims_to_check"):
        _take_claims(ctx, int(row["turn"]), claims)
    records = [d for d in visible_documents(ctx) if d["matter"] == ctx.scope.matter]
    link(ctx.store, turn_node(row["turn"]), 1, [(Node("document", d["uid"]), d["version"]) for d in records])
    return {
        "phase": "investigation",
        "mode": "workspace",
        "investigation": living.options.investigation,
        "inquiry": int(given.get("inquiry") or row["turn"]),
        "question": row["text"],
        "records": [
            {
                "source_id": d["doc_id"],
                "version": d["label"],
                "standing": inquiry.standing(d),
                "text": d["text"],
            }
            for d in records
        ],
        "seeds": _seeds(ctx, given.get("seed_document_ids") or []),
        "offered": _offered(ctx, given.get("offered_passage")),
        "check_only": bool(given.get("claims_to_check")),
    }


def _take_claims(ctx: ToolContext, number: int, claims: list[dict[str, Any]]) -> None:
    """Claims that somebody already wrote, each with the place it cites. They are only verified."""
    if inquiry.current(ctx, number, "issue"):
        return
    issue = {"question": "Do the cited passages support these claims?", "kind": "legal"}
    inquiry.receive(ctx, {"act": "issues", "inquiry": number, "issues": [issue]})
    for claim in claims:
        passage = _offered(ctx, claim["place"])
        if passage is None:
            raise ValueError("a claim cites a passage that is not in the library")
        piece = {
            "issue": "I1",
            "side": "for",
            "role": "court_reasoning",
            "shows": "",
            "quote": passage["text"],
        }
        found = inquiry.receive(
            ctx, {"act": "evidence", "inquiry": number, "evidence": [{**piece, "place": claim["place"]}]}
        )
        used = list(found["saved"]) or [_same_place(ctx, number, claim["place"])]
        draft = {"issue": "I1", "side": "for", "role": "court_reasoning", "evidence": used}
        draft["statement"] = claim["statement"]
        inquiry.receive(ctx, {"act": "claims", "inquiry": number, "claims": [draft]})


def _same_place(ctx: ToolContext, number: int, place: dict[str, Any]) -> str:
    for row in inquiry.current(ctx, number, "evidence"):
        body = inquiry.body_of(row)
        if (body["document_id"], body["start"], body["end"]) == (
            place["document_id"],
            place["start"],
            place["end"],
        ):
            return str(row["item"])
    return ""


def _seeds(ctx: ToolContext, ids: list[str]) -> list[dict[str, Any]]:
    found = []
    for document_id in ids:
        row = title_of(ctx.library, document_id) if ctx.library else None
        if row:
            found.append({"document_id": document_id, "title": row["title"], "decided": row["decided"]})
    return found


def _offered(ctx: ToolContext, place: dict[str, Any] | None) -> dict[str, Any] | None:
    if not place or ctx.library is None:
        return None
    try:
        passage = ctx.library.passage(
            place["document_id"], place["source_version"], int(place["start"]), int(place["end"])
        )
    except LibraryError:
        return None
    _remember(ctx, [passage])
    return passage


# --- the published result ------------------------------------------------------------------------------
def problems(ctx: ToolContext, result: dict[str, Any]) -> list[str]:
    """The conclusions were checked when they were saved, and sent back once if something was wrong."""
    return []


def settle(ctx: ToolContext, result: dict[str, Any]) -> dict[str, Any]:
    """The result as released: the answer without statements that no verified finding carries, and
    everything else from the saved rows."""
    if result.get("failure"):
        return result
    number = _inquiry_of(ctx)
    found = inquiry.findings(ctx, number)
    good = {f["claim"] for f in found if f["status"] == "supported"}
    answer, withheld = _carried(ctx, number, str(result.get("answer") or ""), good)
    released = view(ctx, number)
    outcome = "success" if good else "abstained"
    if not good:
        answer = "No finding could be verified in the supplied library. " + answer
    keep = {k: result.get(k) or [] for k in ("next_enquiries", "not_authorised", "search_notes")}
    return {
        "outcome": outcome,
        "answer": answer.strip(),
        "withheld": withheld,
        **keep,
        "investigation": released,
    }


def _inquiry_of(ctx: ToolContext) -> int:
    row = ctx.store.one(
        "SELECT inquiry FROM research WHERE turn = ? ORDER BY rowid DESC LIMIT 1", ctx.store.turn
    )
    return int(row["inquiry"]) if row else ctx.store.turn


def _carried(ctx: ToolContext, number: int, answer: str, good: set[str]) -> tuple[str, list[str]]:
    kept, withheld = [], []
    for sentence in SENTENCE.split(answer):
        named = set(re.findall(r"\bC\d+\b", sentence))
        unknown = inquiry.unknown_cases(ctx, number, sentence)
        if (named and not named & good) or unknown:
            withheld.append(sentence)
        else:
            for wrong in named - good:
                sentence = re.sub(rf"(?:,\s*)?\b{wrong}\b", "", sentence)
            kept.append(sentence)
    return " ".join(kept), withheld


def listing(ctx: ToolContext) -> list[dict[str, Any]]:
    """The investigations of this matter that the person may read."""
    found = []
    rows = ctx.store.all("SELECT inquiry, MAX(turn) AS last FROM research GROUP BY inquiry ORDER BY inquiry")
    for row in rows:
        mine = inquiry.current(ctx, row["inquiry"])
        if not mine:
            continue
        asked = ctx.store.one("SELECT request_id, text FROM turns WHERE turn = ?", row["inquiry"])
        kinds = [(r["type"], r["status"]) for r in mine]
        found.append(
            {
                "inquiry": row["inquiry"],
                "request_id": asked["request_id"] if asked else None,
                "question": asked["text"] if asked else None,
                "last_turn": row["last"],
                "issues": sum(kind == "issue" for kind, _ in kinds),
                "findings": kinds.count(("finding", "supported")),
                "conclusions": sum(kind == "conclusion" for kind, _ in kinds),
                "reopened": kinds.count(("conclusion", "stale")),
            }
        )
    return found


def view(ctx: ToolContext, number: int) -> dict[str, Any]:
    """The whole investigation as saved: what the API and the result show."""
    found = inquiry.findings(ctx, number)

    def rows(type_: str) -> list[dict[str, Any]]:
        return inquiry.shown(ctx, number, type_)

    return {
        "inquiry": number,
        "issues": rows("issue"),
        "facts": rows("fact"),
        "enquiries": rows("enquiry"),
        "evidence": rows("evidence"),
        "findings": [f for f in found if f["status"] == "supported"],
        "rejected": [f for f in found if f["status"] in {"rejected", "uncertain"}],
        "unavailable_authorities": [a for a in rows("authority") if a["status"] == "unavailable"],
        "authorities": rows("authority"),
        "challenges": rows("challenge"),
        "conclusions": rows("conclusion"),
        "gaps": rows("gap"),
        "stops": rows("stop"),
    }
