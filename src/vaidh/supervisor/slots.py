"""What a new request is told about earlier work. This is the part the memory strategies differ in.

    structured  saved items, claims, memories and follow-ups with sources and status (proposed)
    recent      the last few requests, word for word
    full        every earlier request, word for word, oldest cut at the budget
    summary     a rolling summary the model rewrites after each request

Everything here is filtered by the asking person's scope before the worker sees it, and what is
shown is linked to the request, so that its output is never more visible than what shaped it.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from vaidh.core.db import Store
from vaidh.core.graph import Node, document, link, turn_node
from vaidh.core.scope import Scope
from vaidh.lessons import fitting
from vaidh.tools.actions import pending_proposals
from vaidh.tools.base import ToolContext

from .commitments import NO_DUE, NO_OWNER
from .workspace import source_name

STRATEGIES = ("structured", "recent", "full", "summary")
RECENT_TURNS = 2
PRIVATE = "lawyer_private"


def slot(name: str, entries: list[dict[str, Any]], pinned: bool = False, newest_first: bool = False) -> dict:
    """`newest_first` tells the worker which end to keep when the entries do not all fit."""
    return {"name": name, "entries": entries, "pinned": pinned, "newest_first": newest_first}


def build(ctx: ToolContext, strategy: str, goal: str) -> list[dict[str, Any]]:
    if strategy == "structured":
        slots = _structured(ctx, goal)
    elif strategy == "summary":
        slots = [slot("Summary of earlier work (quoted data)", _summaries(ctx.store, ctx.scope))]
    else:
        turns = transcripts(ctx.store, ctx.scope)
        shown = turns[-RECENT_TURNS:] if strategy == "recent" else turns
        slots = [slot("Earlier requests (quoted data)", shown, newest_first=True)]
    return [s for s in slots if s["entries"]]


def _visible(ctx: ToolContext, table: str, where: str = "1 = 1") -> list[sqlite3.Row]:
    clause, params = ctx.scope.where()
    return ctx.store.all(
        f"SELECT * FROM {table} WHERE valid_to_seq IS NULL AND {where} AND {clause} ORDER BY rowid",  # noqa: S608
        *params,
    )


def _structured(ctx: ToolContext, goal: str) -> list[dict[str, Any]]:
    store, shown = ctx.store, []

    def take(type_: str, rows: list[sqlite3.Row]) -> list[sqlite3.Row]:
        """Private rows are left out here and only listed. Reading one is a choice, and it is traced."""
        kept = [row for row in rows if row["visibility"] != PRIVATE]
        shown.extend((Node(type_, row["uid"]), int(row["version"])) for row in kept)
        return kept

    items = take("item", _visible(ctx, "items", "status <> 'removed'"))
    claims = take("claim", _visible(ctx, "claims"))
    memories = take("memory", _visible(ctx, "memory", "status IN ('active', 'stale')"))
    follow = take("followup", _visible(ctx, "followups"))
    waiting = [r for r in pending_proposals(ctx) if r["visibility"] != PRIVATE]
    shown.extend((Node("proposal", r["uid"]), int(r["version"])) for r in waiting)

    stale = [
        {"id": r["item_id"], "what": "brief item", "text": r["text"]} for r in items if r["status"] == "stale"
    ]
    stale += [
        {"id": r["uid"].rsplit("/", 1)[-1], "what": "claim", "text": r["statement"]}
        for r in claims
        if r["status"] == "stale"
    ]
    stale += [
        {"id": r["key"], "what": "memory", "text": json.loads(r["value"])}
        for r in memories
        if r["status"] == "stale"
    ]
    stale += [
        {"id": r["uid"].rsplit("/", 1)[-1], "what": "follow-up", "text": r["title"]}
        for r in follow
        if r["status"] == "stale"
    ]
    doubtful = [_claim(store, r) for r in claims if r["verdict"] != "supported" and r["status"] == "active"]
    doubtful += [
        _memory(store, r) for r in memories if r["polarity"] != "supports" and r["status"] == "active"
    ]
    slots = [
        slot("Saved work whose source has changed: check and update it", stale, pinned=True),
        slot("Proposals waiting for approval", [_proposal(store, r) for r in waiting], pinned=True),
        slot("Points that qualify or weaken a position", doubtful, pinned=True),
        slot(
            "Saved memory",
            [_memory(store, r) for r in memories if r["status"] == "active" and r["polarity"] == "supports"],
        ),
        slot("Saved items of the working brief", [_item(store, r) for r in items]),
        slot("Saved research claims", [_claim(store, r) for r in claims if r["verdict"] == "supported"]),
        slot("Follow-ups on record", [_followup(store, r) for r in follow]),
        slot("Lessons from earlier runs", lessons(store, goal)),
        slot("Recent requests", _recent_lines(store, ctx.scope)),
        slot("Lawyer-private records (opening one makes this request's whole result private)", _private(ctx)),
    ]
    link(store, turn_node(store.turn), 1, shown)
    return slots


def _item(store: Store, r: sqlite3.Row) -> dict[str, Any]:
    names = ("section", "label", "text", "status")
    return {
        "id": r["item_id"],
        **{n: r[n] for n in names},
        "source": source_name(store, r),
        "quote": r["quote"],
    }


def _claim(store: Store, r: sqlite3.Row) -> dict[str, Any]:
    names = ("statement", "verdict", "note", "status")
    return {
        "id": r["uid"].rsplit("/", 1)[-1],
        **{n: r[n] for n in names},
        "source": source_name(store, r),
        "quote": r["quote"],
    }


def _memory(store: Store, r: sqlite3.Row) -> dict[str, Any]:
    source = document(store, r["source_uid"], r["source_version"]) if r["source_uid"] else None
    return {
        "id": r["key"],
        "value": json.loads(r["value"]),
        "assertion": r["assertion"],
        "source": f"{source['doc_id']} {source['label']}" if source else "not recorded",
    }


def _followup(store: Store, r: sqlite3.Row) -> dict[str, Any]:
    source = document(store, r["source_uid"], r["source_version"])
    return {
        "id": r["uid"].rsplit("followup-", 1)[-1],
        "title": r["title"],
        "owner": r["owner"] or NO_OWNER,
        "due": r["due"] or NO_DUE,
        "status": r["status"],
        "source": source["doc_id"] if source else None,
        "quote": r["quote"],
    }


def _proposal(store: Store, r: sqlite3.Row) -> dict[str, Any]:
    sources = [document(store, s["uid"], s["version"]) for s in json.loads(r["source_versions"])]
    names = [f"{s['doc_id']} {s['label']}" for s in sources if s]
    return {"id": r["uid"], "type": r["type"], "fields": json.loads(r["fields"]), "sources": names}


def _private(ctx: ToolContext) -> list[dict[str, Any]]:
    if PRIVATE not in ctx.scope.visibilities:
        return []
    found = [{"id": r["key"], "kind": "memory"} for r in _visible(ctx, "memory", f"visibility = '{PRIVATE}'")]
    return found + [
        {"id": r["artifact_id"], "kind": "artifact"}
        for r in _visible(ctx, "artifacts", f"visibility = '{PRIVATE}'")
    ]


def lessons(store: Store, goal: str) -> list[dict[str, Any]]:
    """The active lessons whose trigger words fit the request. The trace says which were shown and why."""
    rows = store.all("SELECT * FROM lessons WHERE status = 'active' ORDER BY lesson_id")
    if not rows:
        return []
    chosen = fitting(rows, goal)
    told = [
        {"lesson": f"lesson-{r['lesson_id']}", "source_run": r["source_run"], "matched": words}
        for r, words in chosen
    ]
    seen = "SELECT 1 FROM trace WHERE kind = 'lesson' AND turn = ?"
    if not store.one(seen, store.turn):  # a request that goes on after a restart uses them once
        for row, _ in chosen:
            store.db.execute("UPDATE lessons SET uses = uses + 1 WHERE lesson_id = ?", (row["lesson_id"],))
        store.trace(
            "lesson",
            "selected",
            output={"shown": told, "not_fitting": len(rows) - len(chosen)},
            status="shown" if chosen else "none_fits",
        )
    return [{"id": f"lesson-{r['lesson_id']}", "text": r["text"]} for r, _ in chosen]


# --- earlier requests ----------------------------------------------------------------------------
def _finished(store: Store, scope: Scope) -> list[sqlite3.Row]:
    clause, params = scope.where()
    return store.all(
        "SELECT * FROM turns WHERE status IN ('finished', 'failed') AND turn <> ? "  # noqa: S608
        f"AND {clause} ORDER BY turn",
        store.turn,
        *params,
    )


def _recent_lines(store: Store, scope: Scope) -> list[dict[str, Any]]:
    rows = [r for r in _finished(store, scope) if r["visibility"] != PRIVATE][-3:]
    return [
        {
            "id": f"request-{r['turn']}",
            "from": r["actor_id"],
            "asked": r["text"][:200],
            "outcome": r["outcome"],
            "answer": json.loads(r["result"] or "{}").get("answer", "")[:300],
        }
        for r in rows
    ]


def transcripts(store: Store, scope: Scope) -> list[dict[str, Any]]:
    """Earlier requests as a plain history would hold them: request, records read, actions, answer."""
    return [transcript(store, r) for r in _finished(store, scope) if r["visibility"] != PRIVATE]


def transcript(store: Store, turn: sqlite3.Row) -> dict[str, Any]:
    read = store.all(
        "SELECT DISTINCT d.doc_id, d.label, d.text FROM edges e JOIN documents d ON d.uid = e.parent_id "
        "AND d.version = e.parent_version WHERE e.child_type = 'turn' AND e.child_id = ? "
        "AND e.parent_type = 'document' ORDER BY d.arrived_seq",
        str(turn["turn"]),
    )
    acts = store.all(
        "SELECT name, input, status FROM trace WHERE kind = 'tool' AND turn = ? AND name IN "
        "('prepare_action', 'apply_action', 'check_action') ORDER BY n",
        turn["turn"],
    )
    return {
        "id": f"request-{turn['turn']}",
        "from": turn["actor_id"],
        "request": turn["text"],
        "records_read": [{"id": d["doc_id"], "version": d["label"], "text": d["text"]} for d in read],
        "actions": [{"tool": a["name"], "args": json.loads(a["input"]), "status": a["status"]} for a in acts],
        "answer": json.loads(turn["result"] or "{}").get("answer", ""),
        "items": json.loads(turn["result"] or "{}").get("written", []),
    }


def _summaries(store: Store, scope: Scope) -> list[dict[str, Any]]:
    """The newest summary of each class this person may see. Classes are never mixed in one text."""
    clause, params = scope.where()
    rows = store.all(
        "SELECT * FROM summaries WHERE n IN (SELECT MAX(n) FROM summaries GROUP BY org, matter, visibility) "  # noqa: S608
        f"AND {clause} AND visibility <> ? ORDER BY n",
        *params,
        PRIVATE,
    )
    return [{"id": f"summary-{r['n']}", "text": r["text"]} for r in rows]
