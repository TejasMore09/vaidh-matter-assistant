"""Search, list and read matter records. The scope filter is part of every query."""

from __future__ import annotations

import math
import re
import sqlite3
from typing import Any

from vaidh.core.authority import LABELS
from vaidh.core.graph import document
from vaidh.core.models import SourceRef
from vaidh.core.text import search_form

from .base import Args, ToolContext, ToolError, ToolResult, required

EXCERPT = 400
PAGE = 6000
MAX_HITS = 8
_STOPWORDS = "a an and are as at be by for from has in is it its of on or that the to was with"
_STOP = frozenset(_STOPWORDS.split(" "))


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", search_form(text))
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words if w not in _STOP]


def visible_documents(ctx: ToolContext) -> list[sqlite3.Row]:
    """Latest version of each record this actor may read."""
    clause, params = ctx.scope.where()
    return ctx.store.all(
        "SELECT * FROM documents AS d WHERE listed = 1 AND version = "  # noqa: S608
        "(SELECT MAX(version) FROM documents WHERE uid = d.uid) "
        f"AND {clause} ORDER BY arrived_seq, uid",
        *params,
    )


def find_visible(ctx: ToolContext, doc_id: str) -> sqlite3.Row:
    """A readable record by its short ID. Restricted and unknown records give the same answer."""
    rows = [row for row in visible_documents(ctx) if row["doc_id"] == doc_id]
    rows.sort(key=lambda row: row["matter"] != ctx.scope.matter)
    if rows:
        return rows[0]
    if ctx.store.one("SELECT 1 FROM documents WHERE doc_id = ? AND listed = 1", doc_id):
        ctx.blocked.append(doc_id)
    raise ToolError("not_found", f"no record {doc_id!r} is available")


def _older_version(ctx: ToolContext, latest: sqlite3.Row, label: str) -> sqlite3.Row:
    """An earlier text of the same record, for checking what it used to say."""
    for row in ctx.store.all("SELECT * FROM documents WHERE uid = ? ORDER BY version", latest["uid"]):
        named = label in {row["label"], str(row["version"])}
        if named and ctx.scope.permits(row["org"], row["matter"], row["visibility"]):
            return row
    raise ToolError("not_found", f"record {latest['doc_id']!r} has no version {label!r}")


def describe(ctx: ToolContext, row: sqlite3.Row) -> dict[str, Any]:
    latest = document(ctx.store, row["uid"])
    newest = latest is None or latest["version"] == row["version"]
    item = {
        "doc_id": row["doc_id"],
        "version": row["version"],
        "label": row["label"],
        "kind": row["kind"],
        "authority": LABELS[row["authority"]],
        "current": row["superseded_by"] is None and newest,
        "arrived": row["arrived_seq"],
    }
    if row["superseded_by"]:
        newer = document(ctx.store, row["superseded_by"])
        if newer and ctx.scope.permits(newer["org"], newer["matter"], newer["visibility"]):
            item["superseded_by"] = newer["doc_id"]
    return item


def _ref(row: sqlite3.Row) -> SourceRef:
    return SourceRef(uid=row["uid"], version=row["version"])


def _summary(rows: list[sqlite3.Row]) -> dict[str, Any]:
    return {
        "records": [{"doc_id": r["doc_id"], "version": r["version"], "sha256": r["sha256"]} for r in rows]
    }


def search_documents(ctx: ToolContext, args: Args) -> ToolResult:
    query = _tokens(required(args, "query"))
    rows = visible_documents(ctx)
    texts = {row["uid"]: _tokens(f"{row['doc_id']} {row['kind']} {row['text']}") for row in rows}
    scores: dict[str, float] = {}
    for word in set(query):
        holders = [uid for uid, words in texts.items() if word in words]
        for uid in holders:
            count = texts[uid].count(word)
            weight = math.log(1 + len(rows) / len(holders))
            scores[uid] = scores.get(uid, 0.0) + weight * count / (count + 1)
    hits = sorted((r for r in rows if r["uid"] in scores), key=lambda r: -scores[r["uid"]])[:MAX_HITS]
    for row in hits:
        if len(row["text"]) <= EXCERPT:
            _note_text(ctx, row, 0, len(row["text"]))
    found = [
        {
            **describe(ctx, row),
            "excerpt": _excerpt(row["text"], query),
            "complete": len(row["text"]) <= EXCERPT,
        }
        for row in hits
    ]
    data: dict[str, Any] = {"matches": found, "records_searched": len(rows)}
    if len(hits) < len(rows):
        data["note"] = "Some records did not match these words. Try other words if something is missing."
    return ToolResult(data, read=[_ref(r) for r in hits], summary=_summary(hits))


def _excerpt(text: str, query: list[str]) -> str:
    if len(text) <= EXCERPT:
        return text
    lowered = text.lower()
    first = min((p for p in (lowered.find(w) for w in query) if p >= 0), default=0)
    start = max(0, first - EXCERPT // 4)
    return ("..." if start else "") + text[start : start + EXCERPT] + "..."


def list_documents(ctx: ToolContext, args: Args) -> ToolResult:
    rows = visible_documents(ctx)
    return ToolResult({"records": [describe(ctx, row) for row in rows]}, summary=_summary(rows))


def _note_text(ctx: ToolContext, row: sqlite3.Row, start: int, end: int) -> None:
    """Remember how far this record has been read without a gap. A review needs all of it."""
    key = (ctx.store.turn, row["uid"], row["version"])
    seen = ctx.store.one("SELECT upto FROM text_reads WHERE turn = ? AND uid = ? AND version = ?", *key)
    upto = int(seen["upto"]) if seen else 0
    if start <= upto <= end:
        ctx.store.db.execute("INSERT OR REPLACE INTO text_reads VALUES (?, ?, ?, ?)", (*key, end))


def read_document(ctx: ToolContext, args: Args) -> ToolResult:
    row = find_visible(ctx, required(args, "doc_id"))
    if args.get("version", "").strip():
        row = _older_version(ctx, row, args["version"].strip())
    offset = int(args["offset"]) if args.get("offset", "").isdigit() else 0
    text = row["text"][offset : offset + PAGE]
    _note_text(ctx, row, offset, offset + len(text))
    data = {**describe(ctx, row), "text": text}
    if offset + PAGE < len(row["text"]):
        data["next_offset"] = offset + PAGE
    return ToolResult(data, read=[_ref(row)], summary=_summary([row]))
