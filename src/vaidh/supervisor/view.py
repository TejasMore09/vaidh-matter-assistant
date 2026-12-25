"""The saved state of a living matter, now or as it stood after event N, for one person or a reviewer.

Snapshots, the API and the story check all read through here. Nothing in it comes from model prose.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from vaidh.core.config import Config
from vaidh.core.db import Store
from vaidh.core.graph import RECORDS, document, is_current, turn_visibility
from vaidh.core.models import SourceRef
from vaidh.core.scope import Scope, strictest
from vaidh.storyformat import World

from .workspace import source_name

_JSON = {"about", "body", "fields", "source_versions", "value", "receipt"}
_HIDDEN = {"valid_from_seq", "valid_to_seq", "row_id"}


def _plain(row: sqlite3.Row, *leave_out: str) -> dict[str, Any]:
    return {
        k: json.loads(row[k]) if k in _JSON and row[k] else row[k]
        for k in row.keys()  # noqa: SIM118
        if k not in _HIDDEN and k not in leave_out
    }


def _permits(scope: Scope | None, row: Any) -> bool:
    """With no scope, everything: that is the reviewer reading the snapshots."""
    return scope is None or scope.permits(row["org"], row["matter"], row["visibility"])


def _table(store: Store, name: str) -> bool:
    return store.one("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", name) is not None


# --- words of the team beside a record that others may see ----------------------------------------------
# A document, or an action that a client asked for, can be open to the client while what somebody wrote
# about it is not. Such words have the class of the request that wrote them. If that request is not found,
# they are shown to nobody but the reviewer of the run.
def _review_permitted(store: Store, scope: Scope | None, review: sqlite3.Row) -> bool:
    if scope is None:
        return True
    turns = store.all(
        "SELECT DISTINCT t.* FROM turns t JOIN edges e ON e.child_type = 'turn' "
        "AND e.child_id = CAST(t.turn AS TEXT) AND e.parent_type = 'document' AND e.parent_id = ? "
        "AND e.parent_version = ? WHERE t.actor_id = ? AND t.delivered_seq <= ? "
        "AND (t.finished_seq IS NULL OR t.finished_seq >= ?)",
        review["uid"],
        review["version"],
        review["reviewer"],
        review["seq"],
        review["seq"],
    )
    return bool(turns) and all(_turn_permitted(store, scope, t) for t in turns)


def _turn_permitted(store: Store, scope: Scope, turn: sqlite3.Row) -> bool:
    seen = strictest([turn["visibility"], turn_visibility(store, turn["visibility"], turn["turn"])])
    return scope.permits(turn["org"], turn["matter"], seen)


_BY_ITS_REVIEW = ("priority", "depends_on", "open_fields", "quote", "reason", "from_window")


def _about(store: Store, scope: Scope | None, row: sqlite3.Row) -> dict[str, Any] | None:
    """Why a proposal was made and what became of it, as far as this person may read it."""
    about = json.loads(row["about"]) if "about" in row.keys() and row["about"] else None  # noqa: SIM118
    if about is None or scope is None:
        return about
    turn = store.one("SELECT * FROM turns WHERE turn = ?", about.get("from_window"))
    if turn is None or not _turn_permitted(store, scope, turn):
        about = {k: v for k, v in about.items() if k not in _BY_ITS_REVIEW}
    ended = store.all(
        "SELECT * FROM document_reviews WHERE outcome = 'cancelled_proposal' AND reason = ?",
        str(about.get("cancelled_because"))[:800],
    )
    if not ended or not all(_permits(scope, r) for r in ended):
        about = {k: v for k, v in about.items() if k not in {"cancelled_because", "cancelled_on"}}
    for name in ("replaces", "replaced_by"):
        if name in about and not _named(store, scope, f"proposal:{about[name]}"):
            del about[name]
    return about


def _named(store: Store, scope: Scope, ref: str) -> bool:
    """Whether this person may read the record behind `type:uid`. The ID alone can hold its title."""
    type_, _, uid = ref.partition(":")
    if type_ == "plan_task":  # its ID starts with the number of the request
        turn = store.one("SELECT * FROM turns WHERE turn = ?", uid.partition(":")[0])
        return turn is not None and _turn_permitted(store, scope, turn)
    if type_ == "document":
        row = document(store, uid)
    elif type_ in RECORDS and _table(store, RECORDS[type_]):
        row = store.one(
            f"SELECT * FROM {RECORDS[type_]} WHERE uid = ? ORDER BY version DESC LIMIT 1",  # noqa: S608
            uid,
        )
    else:
        return False
    return row is not None and _permits(scope, row)


def proposals(store: Store, scope: Scope | None) -> list[dict[str, Any]]:
    """Every proposal, whatever became of it, with the exact sources that it rests on."""
    found = []
    for row in store.all("SELECT * FROM proposals WHERE valid_to_seq IS NULL ORDER BY valid_from_seq, uid"):
        if not _permits(scope, row):
            continue
        refs = [document(store, s["uid"], s["version"]) for s in json.loads(row["source_versions"])]
        names = [
            {
                "doc_id": r["doc_id"],
                "label": r["label"],
                "current": is_current(store, SourceRef(uid=r["uid"], version=r["version"])),
            }
            for r in refs
            if r and _permits(scope, r)
        ]
        line = _plain(row, "source_versions", "about")
        about = _about(store, scope, row) or {}
        fields = line["fields"]
        due = fields.get("due") or fields.get("due_date") or fields.get("hearing_at")
        found.append(
            {**line, "owner": fields.get("owner") or None, "due": due, "about": about, "sources": names}
        )
    return found


def windows(store: Store, scope: Scope | None) -> list[dict[str, Any]]:
    """Every observation window: what the workflow strategy decided, why, and how each review ended."""
    if not _table(store, "windows"):
        return []
    found = []
    for row in store.all("SELECT * FROM windows ORDER BY window_id"):
        if not _permits(scope, row):
            continue
        looked, seen = json.loads(row["documents"]), []
        for line in looked:
            doc = document(store, line["uid"], line["version"])
            if doc is not None and _permits(scope, doc):
                about = {"doc_id": doc["doc_id"], "label": doc["label"], "reviewed": line["review"]}
                seen.append({**about, "reasons": line.get("reasons", [])})
        if looked and not seen:
            continue
        ended = []
        for saved in store.all(
            "SELECT * FROM document_reviews WHERE turn = ? ORDER BY review_id", row["turn"]
        ):
            doc = document(store, saved["uid"], saved["version"])
            if doc is None or not _permits(scope, saved) or not _permits(scope, doc):
                continue
            names = ("outcome", "what_changed", "quote", "reason", "question")
            line = {"doc_id": doc["doc_id"], "label": doc["label"], **{n: saved[n] for n in names}}
            line |= {n: json.loads(saved[n]) for n in ("affected", "proposals", "corrected")}
            ended.append(line)
        kept = (
            "window_id",
            "event_id",
            "strategy",
            "actor_id",
            "turn",
            "decision",
            "seq",
            "opened",
            "closed",
        )
        # The reason speaks of every document of the window, so it is only shown with all of them.
        reason = row["reason"] if len(seen) == len(looked) else None
        found.append({**{k: row[k] for k in kept}, "reason": reason, "documents": seen, "reviews": ended})
    return found


def limits(world: World, config: Config) -> dict[str, Any]:
    """What one request of each kind may use, as `Living.serve` sets it."""
    usual = {
        "model_calls": world.max_model_calls,
        "tool_calls": world.max_tool_calls,
        "seconds": config.workspace.request_seconds,
    }
    legal, window = config.inquiry, config.workflow
    return {
        "request": usual,
        "approval": usual,
        "investigation": {k: getattr(legal, k) for k in ("model_calls", "tool_calls", "seconds")},
        "document_review": {"model_calls": window.model_calls, "tool_calls": 0, "seconds": window.seconds},
        "each_model_call": {
            "context_characters": config.workspace.context_chars,
            "context_tokens": config.workspace.context_chars // 4,
            "output_tokens": config.llm.max_output_tokens,
        },
    }


def event_numbers(store: Store) -> dict[str, int]:
    """Event ID in the script to its position in the event log."""
    rows = store.all("SELECT seq, body FROM events ORDER BY seq")
    return {str(json.loads(r["body"]).get("event_id") or r["seq"]): int(r["seq"]) for r in rows}


def documents(store: Store, scope: Scope | None, seq: int) -> list[dict[str, Any]]:
    rows = [
        r for r in store.all("SELECT * FROM documents WHERE arrived_seq <= ? ORDER BY arrived_seq, uid", seq)
    ]
    newest = {r["uid"]: max(x["version"] for x in rows if x["uid"] == r["uid"]) for r in rows}
    arrived = {r["uid"] for r in rows}
    return [
        {
            **{
                k: r[k]
                for k in (
                    "doc_id",
                    "version",
                    "label",
                    "matter",
                    "visibility",
                    "kind",
                    "sha256",
                    "arrived_seq",
                )
            },
            "current": r["version"] == newest[r["uid"]] and r["superseded_by"] not in arrived,
        }
        for r in rows
        if _permits(scope, r)
    ]


def _temporal(store: Store, scope: Scope | None, table: str, seq: int) -> list[sqlite3.Row]:
    if not store.one("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", table):
        return []  # a run saved before this table existed can still be read
    return [r for r in store.as_of(table, seq) if _permits(scope, r)]


def _with_source(store: Store, row: sqlite3.Row) -> dict[str, Any]:
    return {**_plain(row, "source_uid"), "source": source_name(store, row)}


def turn_line(row: sqlite3.Row) -> dict[str, Any]:
    result = json.loads(row["result"] or "{}")
    names = (
        "turn",
        "request_id",
        "delivery_id",
        "kind",
        "channel",
        "actor_id",
        "matter",
        "visibility",
        "text",
    )
    return {
        **{k: row[k] for k in names},
        "attachments": json.loads(row["attachments"]),
        "at": row["clock"],
        "status": row["status"],
        "outcome": row["outcome"],
        "answer": result.get("answer"),
        "facts": result.get("facts", {}),
        "clarification_questions": result.get("clarification_questions", []),
        "deliverables": result.get("deliverables", []),
        "evidence_ids": result.get("evidence_ids", []),
        "failure": result.get("failure"),
    }


def turns(store: Store, scope: Scope | None, seq: int | None = None) -> list[dict[str, Any]]:
    rows = store.all("SELECT * FROM turns ORDER BY turn")
    found = []
    for row in rows:
        if not _permits(scope, row) or (seq is not None and row["delivered_seq"] > seq):
            continue
        line = turn_line(row)
        if seq is not None and (row["finished_seq"] is None or row["finished_seq"] > seq):
            line |= {"status": "running", "outcome": None, "answer": None, "facts": {}, "deliverables": []}
        found.append(line)
    return found


def state(store: Store, scope: Scope | None = None, seq: int | None = None) -> dict[str, Any]:
    """Everything a reviewer or a person may inspect. With a scope, only what that person may see."""
    seq = store.seq if seq is None else seq
    event = store.one("SELECT body FROM events WHERE seq = ?", seq)
    body = json.loads(event["body"]) if event else {}
    proposals = []
    for row in _temporal(store, scope, "proposals", seq):
        refs = [document(store, s["uid"], s["version"]) for s in json.loads(row["source_versions"])]
        names = [{"doc_id": r["doc_id"], "label": r["label"]} for r in refs if r and _permits(scope, r)]
        line = _plain(row, "source_versions")
        if "about" in line:
            line["about"] = _about(store, scope, row)
        proposals.append({**line, "sources": names})
    approvals = [
        r for r in store.all("SELECT * FROM approvals WHERE seq <= ? ORDER BY seq", seq) if _permits(scope, r)
    ]
    allowed = {r["approval_id"] for r in approvals}
    receipts = [
        _plain(r)
        for r in store.all("SELECT * FROM ledger WHERE committed_seq <= ? ORDER BY committed_seq", seq)
        if r["approval_id"] in allowed
    ]
    visible = {r["uid"] for r in store.all("SELECT * FROM documents") if _permits(scope, r)}
    return {
        "event": {"seq": seq, "event_id": body.get("event_id"), "at": body.get("logical_time")},
        "documents": documents(store, scope, seq),
        "artifacts": [_plain(r) for r in _temporal(store, scope, "artifacts", seq)],
        "items": [
            _with_source(store, r) for r in _temporal(store, scope, "items", seq) if r["status"] != "removed"
        ],
        "claims": [_with_source(store, r) for r in _temporal(store, scope, "claims", seq)],
        "followups": [_plain(r) for r in _temporal(store, scope, "followups", seq)],
        "memory": [_plain(r) for r in _temporal(store, scope, "memory", seq)],
        "research": [_plain(r) for r in _temporal(store, scope, "research", seq)],
        "proposals": proposals,
        "approvals": [_plain(r) for r in approvals],
        "receipts": receipts,
        **{t: [_plain(r) for r in _temporal(store, scope, t, seq)] for t in ("tasks", "calendar", "outbox")},
        "reviews": [
            _plain(r)
            for r in store.all("SELECT * FROM reviews WHERE seq <= ?", seq)
            if r["uid"] in visible and _review_permitted(store, scope, r)
        ],
        "requests": turns(store, scope, seq),
    }


def graph(store: Store, scope: Scope) -> dict[str, Any]:
    """The dependency graph as this person may see it: nodes, and which version each was built from."""
    tables = {
        "item": "items", "claim": "claims", "memory": "memory", "followup": "followups",
        "proposal": "proposals", "artifact": "artifacts",
    }  # fmt: skip
    nodes: dict[str, dict[str, Any]] = {}
    for row in documents(store, scope, store.seq):
        uid = f"{scope.org}/{row['matter']}/{row['doc_id']}"
        if row["current"] or f"document:{uid}" not in nodes:
            status = "active" if row["current"] else "superseded"
            nodes[f"document:{uid}"] = {
                "type": "document", "label": row["doc_id"], "version": row["version"], "status": status,
            }  # fmt: skip
    for type_, table in tables.items():
        for row in _temporal(store, scope, table, store.seq):
            label = (
                row["text"]
                if type_ == "item"
                else row["statement"]
                if type_ == "claim"
                else row["uid"].rsplit("/", 1)[-1]
            )
            nodes[f"{type_}:{row['uid']}"] = {
                "type": type_, "label": label[:120], "version": row["version"], "status": row["status"],
            }  # fmt: skip
    for row in store.all("SELECT * FROM approvals"):
        if _permits(scope, row):
            nodes[f"approval:{row['approval_id']}"] = {
                "type": "approval", "label": row["approval_id"], "version": 1, "status": "recorded",
            }  # fmt: skip
    edges = []
    for row in store.all("SELECT * FROM edges"):
        child, parent = f"{row['child_type']}:{row['child_id']}", f"{row['parent_type']}:{row['parent_id']}"
        if child not in nodes or row["child_version"] != nodes[child]["version"]:
            continue
        if row["parent_type"] == "passage":  # public court text
            nodes.setdefault(
                parent, {"type": "passage", "label": row["parent_id"], "version": 1, "status": "active"}
            )
        if parent in nodes:
            edges.append({
                "child": child, "parent": parent, "parent_version": row["parent_version"],
                "current": nodes[parent]["version"] == row["parent_version"],
            })  # fmt: skip
    for row in store.all("SELECT * FROM approvals"):
        for ref in json.loads(row["source_versions"]):
            child, parent = f"approval:{row['approval_id']}", f"document:{ref['uid']}"
            if child in nodes and parent in nodes:
                edges.append({
                    "child": child, "parent": parent, "parent_version": ref["version"],
                    "current": nodes[parent]["version"] == ref["version"],
                })  # fmt: skip
    return {"nodes": [{"id": k, **v} for k, v in nodes.items()], "edges": edges}


def trace(store: Store, scope: Scope, after: int = 0, limit: int = 500) -> list[dict[str, Any]]:
    """Trace rows of requests this person may see, and of events and records they may see.

    Refused attempts are left out: that something was refused already says that it exists."""
    running = {
        r["turn"]: turn_visibility(store, r["visibility"], r["turn"])
        for r in store.all("SELECT * FROM turns WHERE status = 'running'")
    }
    rows = store.db.execute(
        "SELECT t.*, u.org AS u_org, u.matter AS u_matter, u.visibility AS u_visibility "
        "FROM trace t LEFT JOIN turns u ON u.turn = t.turn WHERE t.n > ? AND t.kind <> 'access' "
        "ORDER BY t.n",
        (after,),
    )
    found = []
    for row in rows:
        item = {
            k: row[k]
            for k in ("n", "ts", "seq", "turn", "task_id", "kind", "name", "status", "started", "ended")
        }
        item |= {"input": json.loads(row["input"]), "output": json.loads(row["output"])}
        tagged = (item["input"] or {}).get("scope") if isinstance(item["input"], dict) else None
        if tagged is not None:  # an event or an arrival: it says itself whom it concerns
            allowed = all(scope.permits(*entry) for entry in tagged)
        else:
            allowed = row["u_org"] is not None and scope.permits(
                row["u_org"], row["u_matter"], running.get(row["turn"]) or row["u_visibility"]
            )
        if allowed:
            if tagged is not None and isinstance(item["output"], dict):
                item["output"] = _own_names(store, scope, item["output"])
            found.append(item)
        if len(found) == limit:
            break
    return found


def _own_names(store: Store, scope: Scope, output: dict[str, Any]) -> dict[str, Any]:
    """An arrival and an approval name every record they touched. Those of others are left out."""
    kinds = {"superseded": "document:", "answers_proposals": "proposal:", "stale": ""}
    return {
        k: [x for x in v if _named(store, scope, kinds[k] + x)] if k in kinds and isinstance(v, list) else v
        for k, v in output.items()
    }


def contexts(store: Store, scope: Scope) -> list[dict[str, Any]]:
    """What each context of the visible requests included and left out, with the reason and size."""
    rows = store.all(
        "SELECT c.*, u.org, u.matter, u.visibility, u.status, u.request_id FROM contexts c "
        "JOIN turns u ON u.turn = c.turn ORDER BY c.context_id"
    )
    return [
        {
            **{k: r[k] for k in r.keys() if k not in {"org", "status", "included", "omitted"}},  # noqa: SIM118
            "included": json.loads(r["included"]),
            "omitted": json.loads(r["omitted"]),
        }
        for r in rows
        if r["status"] != "running" and _permits(scope, r)
    ]
