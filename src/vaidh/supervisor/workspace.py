"""Turns a worker's report into saved matter records, the same way for every strategy.

The model proposes brief items, claims, follow-ups and memories. This code keeps what the sources
support, says so where they do not, and never lets a derived record be more visible than its sources.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from typing import Any

from vaidh.core.catalogue import dates_in, month_days_in, parse_date
from vaidh.core.db import Store
from vaidh.core.deliverables import DELIVERABLES
from vaidh.core.graph import Node, current_version, document, link, turn_node
from vaidh.core.models import canonical, digest
from vaidh.core.scope import strictest
from vaidh.core.text import locate, normalise
from vaidh.tools import memory
from vaidh.tools.actions import pending_proposals, unapplied_approvals
from vaidh.tools.base import ToolContext, ToolError
from vaidh.tools.library import LibraryError

from . import answers

SECTIONS = {
    "client_account": "The client's account",
    "other_account": "The other side's account",
    "comparison": "Points in dispute",
    "authorities": "Useful authorities",
    "missing_evidence": "Missing evidence",
    "next_steps": "Next steps",
    "open_points": "Open points",
}
LABELS = ("allegation", "submission", "reasoning", "outcome", "fact", "commitment", "gap", "note")
VERDICTS = ("supported", "partly", "unsupported", "uncertain")
MAX_TEXT = 1200


@dataclass(frozen=True)
class Evidence:
    """Exact words in one source version, found again by code."""

    type: str  # document or library
    uid: str
    version: str
    start: int
    end: int
    quote: str

    def node(self) -> tuple[Node, int]:
        if self.type == "document":
            return Node("document", self.uid), int(self.version)
        return Node("passage", f"{self.uid}@{self.version}:{self.start}-{self.end}"), 1

    def columns(self) -> dict[str, Any]:
        return {
            "source_type": self.type,
            "source_uid": self.uid,
            "source_version": self.version,
            "span_start": self.start,
            "span_end": self.end,
            "quote": self.quote,
        }


NO_EVIDENCE: dict[str, Any] = dict.fromkeys(
    ("source_type", "source_uid", "source_version", "span_start", "span_end", "quote")
)


def find_evidence(ctx: ToolContext, source_id: str, quote: str) -> Evidence | None:
    """Look for the quote in what this request really read: records, then library passages, then
    evidence that was verified for an earlier request and shown again."""
    if not source_id or not quote.strip():
        return None
    node = turn_node(ctx.store.turn)
    for row in ctx.store.all(
        "SELECT d.* FROM documents d JOIN edges e ON e.parent_type = 'document' AND e.parent_id = d.uid "
        "AND e.parent_version = d.version WHERE e.child_type = ? AND e.child_id = ? AND d.doc_id = ? "
        "ORDER BY d.version DESC",
        node.type,
        node.id,
        source_id,
    ):
        if span := locate(quote, row["text"]):
            words = row["text"][span[0] : span[1]]
            return Evidence("document", row["uid"], str(row["version"]), *span, words)
    return _in_library(ctx, source_id, quote) or _seen_before(ctx, source_id, quote)


def _in_library(ctx: ToolContext, source_id: str, quote: str) -> Evidence | None:
    for row in ctx.store.all(
        "SELECT * FROM passages_shown WHERE turn = ? AND document_id = ?", ctx.store.turn, source_id
    ):
        try:
            text = ctx.library.text(source_id, row["source_version"]) if ctx.library else ""
        except LibraryError:
            continue
        if span := locate(quote, text[row["start"] : row["stop"]]):
            start, end = row["start"] + span[0], row["start"] + span[1]
            return Evidence("library", source_id, row["source_version"], start, end, text[start:end])
    return None


def _seen_before(ctx: ToolContext, source_id: str, quote: str) -> Evidence | None:
    clause, params = ctx.scope.where()
    for table in ("items", "claims"):
        for row in ctx.store.all(
            f"SELECT * FROM {table} WHERE valid_to_seq IS NULL AND status = 'active' "  # noqa: S608
            f"AND verified = 1 AND source_uid IS NOT NULL AND {clause}",
            *params,
        ):
            names = {row["source_uid"], row["source_uid"].rsplit("/", 1)[-1]}
            if source_id in names and normalise(quote) in normalise(row["quote"]):
                columns = ("source_type", "source_uid", "source_version", "span_start", "span_end", "quote")
                return Evidence(*(row[c] for c in columns))
    return None


# --- visibility --------------------------------------------------------------------------------
def turn_visibility(store: Store, floor: str, turn: int | None = None) -> str:
    """The strictest class among everything this request read, and never looser than `floor`."""
    seen, reader = [floor], str(turn or store.turn)
    for edge in store.all("SELECT * FROM edges WHERE child_type = 'turn' AND child_id = ?", reader):
        if edge["parent_type"] == "document":
            row = document(store, edge["parent_id"], edge["parent_version"])
        elif edge["parent_type"] in _TABLES:
            row = store.one(
                f"SELECT visibility FROM {_TABLES[edge['parent_type']]} WHERE uid = ? AND version = ?",  # noqa: S608
                edge["parent_id"],
                edge["parent_version"],
            )
        else:
            row = None
        if row:
            seen.append(row["visibility"])
    return strictest(seen)


_TABLES = {
    "memory": "memory",
    "artifact": "artifacts",
    "item": "items",
    "claim": "claims",
    "followup": "followups",
    "proposal": "proposals",
}


# --- checks before anything is saved -----------------------------------------------------------
def problems(ctx: ToolContext, raw: dict[str, Any]) -> list[str]:
    """What the worker should correct. It is asked once."""
    found = answers.problems(ctx, raw)
    declared = [name for name in _strings(raw, "deliverables") if name in DELIVERABLES]
    if not declared:
        found.append("deliverables is empty: name what this report delivers")
    for item in _dicts(raw, "items"):
        if _text(item, "quote") and not find_evidence(ctx, _text(item, "source_id"), _text(item, "quote")):
            found.append(
                f"item {item.get('id')}: the quote is not in {item.get('source_id')!r} as it was read"
            )
    for claim in _dicts(raw, "claims"):
        if not find_evidence(ctx, _text(claim, "source_id"), _text(claim, "quote")):
            found.append(f"claim {_text(claim, 'statement')[:60]!r}: the quote was not found in its source")
    for follow in _dicts(raw, "followups"):
        if not find_evidence(ctx, _text(follow, "source_id"), _text(follow, "quote")):
            found.append(f"followup {follow.get('id')}: the quote was not found in its source")
    if "brief" in declared and not _dicts(raw, "items"):
        found.append("the brief is declared as delivered, but items is empty")
    if "brief" in declared:
        touched = {_slug(i.get("id")) for i in _dicts(raw, "items")}
        touched |= {_slug(i) for i in _strings(raw, "remove_items")}
        found += [
            f"saved item {row['item_id']} rests on an earlier version of its source: write it again from "
            "the current text, or list it in remove_items"
            for row in current_items(ctx.store, _artifact_uid(ctx))
            if row["status"] == "stale" and row["item_id"] not in touched and _may_see(ctx, row)
        ]
    if "research_review" in declared and not _dicts(raw, "claims"):
        found.append("a research review is declared as delivered, but claims is empty")
    if ctx.approval_request:
        found += [
            f"action {a.action_id} is approved and has not been applied: list it in apply_actions"
            for a in unapplied_approvals(ctx)
        ]
    return found


def _may_see(ctx: ToolContext, row: sqlite3.Row) -> bool:
    return ctx.scope.permits(row["org"], row["matter"], row["visibility"])


# --- saving ------------------------------------------------------------------------------------
def settle(ctx: ToolContext, raw: dict[str, Any]) -> dict[str, Any]:
    """Save what is supported and return the report as it is published."""
    result = answers.settle(ctx, raw)
    result |= {"deliverables": [], "saved": {}}
    if raw.get("failure"):
        return result
    visibility = turn_visibility(ctx.store, ctx.scope.work_class)
    with ctx.store.transaction():
        saved = {
            "items": _save_items(ctx, raw, visibility),
            "claims": [_save_claim(ctx, claim, visibility) for claim in _dicts(raw, "claims")],
            "followups": [
                f for item in _dicts(raw, "followups") if (f := _save_followup(ctx, item, visibility))
            ],
            "memory": [m for item in _dicts(raw, "memories") if (m := _save_memory(ctx, item))],
        }
    result["saved"] = saved
    declared = [name for name in dict.fromkeys(_strings(raw, "deliverables")) if name in DELIVERABLES]
    result["deliverables"] = [d for name in declared if (d := _delivered(ctx, name, result))]
    refused = [name for name in declared if name not in {d["name"] for d in result["deliverables"]}]
    ctx.store.trace(
        "report",
        "settled",
        output={"deliverables": result["deliverables"], "not_verified": refused, "saved": _counts(saved)},
        status="unverified_deliverable" if refused else "ok",
    )
    return result


def _counts(saved: dict[str, Any]) -> dict[str, int]:
    return {name: len(entries) for name, entries in saved.items()}


def _delivered(ctx: ToolContext, name: str, result: dict[str, Any]) -> dict[str, Any] | None:
    """The declared deliverable with what proves it, or None when saved state does not."""
    store, turn = ctx.store, ctx.store.turn
    revised = False
    if name == "brief":
        done = [i for i in result["saved"]["items"] if i["verified"]]
        proof = [i["id"] for i in done]
        uid = _artifact_uid(ctx)
        row = store.current("artifacts", uid)
        revised = bool(
            row and store.one("SELECT 1 FROM items WHERE artifact_uid = ? AND turn < ?", uid, turn)
        )
    elif name == "research_review":
        proof = [c["statement"][:80] for c in result["saved"]["claims"] if c["verified"]]
    elif name == "action_proposal":
        proof = [row["uid"] for row in pending_proposals(ctx)] or result["clarification_questions"]
    elif name == "action_status":
        proof = _looked_up(store, turn)
    else:  # an answer to a person: it must exist, and something must have been looked at
        read = store.one("SELECT 1 FROM trace WHERE kind = 'tool' AND turn = ?", turn)
        shown = store.one("SELECT 1 FROM edges WHERE child_type = 'turn' AND child_id = ?", str(turn))
        proof = ["answer"] if result["answer"].strip() and (read or shown) else []
    return {"name": name, "revised": revised, "proof": proof[:20]} if proof else None


def _looked_up(store: Store, turn: int) -> list[str]:
    """Saved actions this request looked up, in the ledger or in the lists of saved records."""
    rows = store.all(
        "SELECT name, output FROM trace WHERE kind = 'tool' AND turn = ? AND status = 'ok' "
        "AND name IN ('check_action', 'apply_action', 'list_tasks')",
        turn,
    )
    return list(dict.fromkeys(json.loads(r["output"]).get("action_id") or r["name"] for r in rows))


def _artifact_uid(ctx: ToolContext) -> str:
    name = "brief" if ctx.scope.work_class == "team_internal" else "client_note"
    return f"{ctx.scope.org}/{ctx.scope.matter}/{name}"


def _slug(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")[:60]


def _save_items(ctx: ToolContext, raw: dict[str, Any], visibility: str) -> list[dict[str, Any]]:
    """Change only the items the report names. Every other saved item keeps its exact bytes."""
    store, artifact = ctx.store, _artifact_uid(ctx)
    saved = []
    last = store.one("SELECT MAX(position) AS n FROM items WHERE artifact_uid = ?", artifact)
    position = int((last["n"] if last else None) or 0)
    for item in _dicts(raw, "items"):
        text, item_id = _text(item, "text")[:MAX_TEXT], _slug(item.get("id"))
        if not text or not item_id:
            continue
        uid = f"{artifact}#{item_id}"
        old = store.current("items", uid)
        if old and not ctx.scope.permits(old["org"], old["matter"], old["visibility"]):
            continue
        evidence = find_evidence(ctx, _text(item, "source_id"), _text(item, "quote"))
        section = item.get("section") if item.get("section") in SECTIONS else "open_points"
        label = item.get("label") if item.get("label") in LABELS else "note"
        columns = evidence.columns() if evidence else NO_EVIDENCE
        new = {
            "section": section,
            "label": label,
            "text": text,
            "verified": int(evidence is not None),
            **columns,
        }
        if old and old["status"] == "active":
            if all(old[name] == value for name, value in new.items()):
                continue
            if old["verified"] and not evidence:
                store.trace("report", "item_kept", input={"item": item_id}, status="update_without_evidence")
                continue
        if not old:
            position += 1
        strict = strictest([visibility, *([old["visibility"]] if old else [])])
        version = store.revise(
            "items",
            uid,
            **new,
            artifact_uid=artifact,
            item_id=item_id,
            position=old["position"] if old else position,
            turn=store.turn,
            status="active",
            org=ctx.scope.org,
            matter=ctx.scope.matter,
            visibility=strict,
        )
        if evidence:
            link(store, Node("item", uid), version, [evidence.node()])
        saved.append({"id": item_id, "version": version, "verified": bool(evidence)})
    removed = 0
    for item_id in _strings(raw, "remove_items"):
        old = store.current("items", f"{artifact}#{_slug(item_id)}")
        if (
            old
            and old["status"] != "removed"
            and ctx.scope.permits(old["org"], old["matter"], old["visibility"])
        ):
            store.revise("items", old["uid"], status="removed", turn=store.turn)
            removed += 1
    if saved or removed:
        _save_artifact(ctx, artifact)
    return saved


def _save_artifact(ctx: ToolContext, uid: str) -> None:
    """Rebuild the artifact from its items. Its text is written by code, never by the model."""
    store = ctx.store
    rows = current_items(store, uid)
    body = {"items": [row["item_id"] for row in rows], "text": render(store, rows)}
    version = store.revise(
        "artifacts",
        uid,
        artifact_id=uid.rsplit("/", 1)[-1],
        kind="working",
        body=canonical(body),
        org=ctx.scope.org,
        matter=ctx.scope.matter,
        visibility=strictest([ctx.scope.work_class, *(row["visibility"] for row in rows)]),
        status="stale" if any(row["status"] == "stale" for row in rows) else "active",
    )
    link(store, Node("artifact", uid), version, [(Node("item", r["uid"]), int(r["version"])) for r in rows])


def current_items(store: Store, artifact_uid: str) -> list[sqlite3.Row]:
    return store.all(
        "SELECT * FROM items WHERE artifact_uid = ? AND valid_to_seq IS NULL AND status <> 'removed' "
        "ORDER BY position",
        artifact_uid,
    )


def render(store: Store, rows: list[sqlite3.Row]) -> str:
    """The numbered brief. Unverified and outdated parts are marked where the reader sees them."""
    lines, number = [], 0
    for section, title in SECTIONS.items():
        part = [row for row in rows if row["section"] == section]
        if part:
            lines.append(f"{title}")
        for row in part:
            number += 1
            marks = [row["label"], source_name(store, row) or "no source"]
            if row["source_type"] == "document" and current_version(
                store, Node("document", row["source_uid"])
            ) != int(row["source_version"]):
                marks.append("earlier version")
            if row["quote"] is None and row["label"] not in {"gap", "note"}:
                marks.append("not verified")
            if row["status"] == "stale":
                marks.append("source changed, to be reviewed")
            lines.append(f"{number}. {row['text']} [{'; '.join(marks)}]")
    return "\n".join(lines)


def source_name(store: Store, row: sqlite3.Row) -> str | None:
    if row["source_uid"] is None:
        return None
    if row["source_type"] == "library":
        return f"{row['source_uid']} {row['span_start']}-{row['span_end']}"
    found = document(store, row["source_uid"], int(row["source_version"]))
    return f"{found['doc_id']} {found['label']}" if found else None


def _save_claim(ctx: ToolContext, claim: dict[str, Any], visibility: str) -> dict[str, Any]:
    """A verdict without a quote that can be found is only an open question."""
    statement = _text(claim, "statement")[:MAX_TEXT]
    evidence = find_evidence(ctx, _text(claim, "source_id"), _text(claim, "quote"))
    verdict = claim.get("verdict") if claim.get("verdict") in VERDICTS and evidence else "uncertain"
    uid = f"{ctx.scope.org}/{ctx.scope.matter}/claim-{digest(normalise(statement).lower())[:10]}"
    old = ctx.store.current("claims", uid)
    if old and not ctx.scope.permits(old["org"], old["matter"], old["visibility"]):
        return {"statement": statement, "verdict": verdict, "verified": False}
    version = ctx.store.revise(
        "claims",
        uid,
        statement=statement,
        verdict=verdict,
        note=_text(claim, "note")[:MAX_TEXT],
        **(evidence.columns() if evidence else NO_EVIDENCE),
        verified=int(evidence is not None),
        turn=ctx.store.turn,
        status="active",
        org=ctx.scope.org,
        matter=ctx.scope.matter,
        visibility=strictest([visibility, *([old["visibility"]] if old else [])]),
    )
    if evidence:
        link(ctx.store, Node("claim", uid), version, [evidence.node()])
    return {"statement": statement, "verdict": verdict, "verified": evidence is not None}


def _save_followup(ctx: ToolContext, item: dict[str, Any], visibility: str) -> dict[str, Any] | None:
    """A commitment needs a quote. Its owner and date are kept only when the quote states them."""
    store = ctx.store
    evidence = find_evidence(ctx, _text(item, "source_id"), _text(item, "quote"))
    # Saved tasks are shown with their full name, so an id may come back with the prefix or without it.
    title, item_id = _text(item, "title")[:300], _slug(item.get("id")).removeprefix("followup-")
    if evidence is None or evidence.type != "document" or not title or not item_id:
        store.trace("report", "followup_refused", input={"id": item_id}, status="no_evidence")
        return None
    source = document(store, evidence.uid, int(evidence.version))
    text = source["text"] if source else ""
    owner, due = _text(item, "owner"), _text(item, "due")
    kept_owner = owner if owner and states_owner(owner, evidence, text) else None
    kept_due = stated_due(due, evidence.quote, text) if due else None
    withheld = [
        n for n, given, kept in (("owner", owner, kept_owner), ("due", due, kept_due)) if given and not kept
    ]
    if withheld:
        store.trace("report", "followup_fields_withheld", input={"id": item_id}, output={"fields": withheld})
    uid = f"{ctx.scope.org}/{ctx.scope.matter}/followup-{item_id}"
    old = store.current("followups", uid)
    new = {
        "title": title,
        "owner": kept_owner,
        "due": kept_due,
        "status": "done" if item.get("status") == "done" else "open",
        "source_uid": evidence.uid,
        "source_version": int(evidence.version),
        "quote": evidence.quote,
    }
    if old and all(old[name] == value for name, value in new.items()):
        return {"id": item_id, "owner": kept_owner, "due": kept_due}
    version = store.revise(
        "followups",
        uid,
        **new,
        turn=store.turn,
        org=ctx.scope.org,
        matter=ctx.scope.matter,
        visibility=strictest([visibility, *([old["visibility"]] if old else [])]),
    )
    link(store, Node("followup", uid), version, [evidence.node()])
    return {"id": item_id, "owner": kept_owner, "due": kept_due}


_SELF = re.compile(r"\b(?:I|me|my|I['\u2019]ll|I['\u2019]m)\b")


def states_owner(owner: str, evidence: Evidence, text: str) -> bool:
    """True when the quote names the person, or the person says it of themselves in a transcript."""
    if re.search(rf"\b{re.escape(owner)}\b", evidence.quote, re.I):
        return True
    line = text.rfind("\n", 0, evidence.start) + 1
    speaker = re.match(r"\s*(?:\[[^\]\n]*\]\s*)?([^:\n]{1,40}):", text[line:])
    return bool(
        speaker and speaker.group(1).strip().lower() == owner.lower() and _SELF.search(evidence.quote)
    )


def stated_due(due: str, quote: str, text: str) -> str | None:
    """The date if the quote states it. A missing year is taken from the same document."""
    value = parse_date(due)
    if value is None:
        return None
    if value in dates_in(quote):
        return value
    years = {found[:4] for found in dates_in(text)}
    stated = (int(value[5:7]), int(value[8:])) in month_days_in(quote)
    return value if stated and years == {value[:4]} else None


def _save_memory(ctx: ToolContext, item: dict[str, Any]) -> str | None:
    args = {name: _text(item, name) for name in ("key", "value", "source_id", "quote", "assertion")}
    try:
        return memory.write_memory(ctx, args).data["key"]
    except ToolError as error:
        ctx.store.trace("memory", "not_saved", input={"key": args["key"]}, status=error.code)
        return None


def _text(item: dict[str, Any], name: str) -> str:
    return str(item.get(name) or "").strip()


def _dicts(raw: dict[str, Any], name: str) -> list[dict[str, Any]]:
    return [item for item in raw.get(name) or [] if isinstance(item, dict)]


def _strings(raw: dict[str, Any], name: str) -> list[str]:
    return [str(item) for item in raw.get(name) or []]
