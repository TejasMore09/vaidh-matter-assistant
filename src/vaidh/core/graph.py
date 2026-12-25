"""The dependency graph: what was built from which source version, and what a change makes stale.

A child is stale when any parent version it was built from is no longer the parent's current one.
"""

from __future__ import annotations

import re
import sqlite3
from collections import deque
from dataclasses import dataclass, field

from .authority import authority_of
from .db import Store
from .models import NewDocument, SourceRef, digest, doc_uid
from .scope import strictest

_TABLE = {
    "memory": "memory",
    "artifact": "artifacts",
    "item": "items",
    "claim": "claims",
    "proposal": "proposals",
    "followup": "followups",
    "research": "research",
}


@dataclass(frozen=True)
class Node:
    type: str
    id: str


def turn_node(turn: int) -> Node:
    """Stands for everything that reached the model while one request was served."""
    return Node("turn", str(turn))


def task_node(turn: int, task_id: str) -> Node:
    return Node("plan_task", f"{turn}:{task_id}")


def _task_key(node_id: str) -> tuple[int, str]:
    turn, _, task_id = node_id.partition(":")
    return int(turn), task_id


@dataclass
class Arrival:
    """What one new document did to the matter."""

    ref: SourceRef
    superseded: list[str] = field(default_factory=list)
    stale: list[Node] = field(default_factory=list)


def link(store: Store, child: Node, version: int, parents: list[tuple[Node, int]]) -> None:
    for parent, parent_version in parents:
        store.db.execute(
            "INSERT OR IGNORE INTO edges VALUES (?, ?, ?, ?, ?, ?)",
            (child.type, child.id, version, parent.type, parent.id, parent_version),
        )


def document(store: Store, uid: str, version: int | None = None) -> sqlite3.Row | None:
    """One stored version, or the latest version when none is named."""
    if version is not None:
        return store.one("SELECT * FROM documents WHERE uid = ? AND version = ?", uid, version)
    return store.one("SELECT * FROM documents WHERE uid = ? ORDER BY version DESC LIMIT 1", uid)


def current_version(store: Store, node: Node) -> int | None:
    """The version that is valid now. None when the record is superseded, deleted or unknown."""
    if node.type == "document":
        row = document(store, node.id)
        return None if row is None or row["superseded_by"] else int(row["version"])
    if node.type == "passage":
        return 1  # the public library does not change during a run
    if node.type == "plan_task":
        row = store.one("SELECT attempt FROM plan_tasks WHERE turn = ? AND task_id = ?", *_task_key(node.id))
        return int(row["attempt"]) if row else None
    row = store.current(_TABLE[node.type], node.id)
    return int(row["version"]) if row else None


def is_current(store: Store, ref: SourceRef) -> bool:
    return current_version(store, Node("document", ref.uid)) == ref.version


def add_document(store: Store, doc: NewDocument, org: str | None, matter: str | None) -> Arrival:
    """Store a new document version, then mark everything it invalidates as stale."""
    org, matter = doc.org or org, doc.matter or matter
    uid = doc_uid(org or "?", matter or "?", doc.doc_id)
    previous = document(store, uid)
    ref = SourceRef(uid=uid, version=int(previous["version"]) + 1 if previous else 1)
    rank = authority_of(doc.kind)
    with store.transaction():
        store.insert(
            "documents",
            uid=uid,
            version=ref.version,
            doc_id=doc.doc_id,
            label=doc.label or f"v{ref.version}",
            org=org,
            matter=matter,
            visibility=doc.visibility,
            kind=doc.kind,
            authority=rank,
            text=doc.text,
            sha256=digest(doc.text),
            arrived_seq=store.seq,
            listed=0 if doc.kind == "session" else 1,
        )
        arrival = Arrival(ref=ref)
        for target in _superseded_by(store, doc, uid, org, matter, rank):
            store.db.execute("UPDATE documents SET superseded_by = ? WHERE uid = ?", (uid, target))
            arrival.superseded.append(target)
        changed = [Node("document", target) for target in arrival.superseded]
        if previous:
            changed.append(Node("document", uid))
        arrival.stale = invalidate(store, changed)
    return arrival


def _superseded_by(
    store: Store, doc: NewDocument, uid: str, org: str | None, matter: str | None, rank: int
) -> list[str]:
    """Documents in the same matter that this one replaces.

    The text may only name a record of equal or lower authority. Replacing a record can block a
    write but can never allow one, so reading this from the text is safe.
    """
    named = set(doc.supersedes)
    for found in re.finditer(r"\b(?:supersed(?:es?|ing)|replac(?:es?|ing))\b([^.;\n]*)", doc.text, re.I):
        named |= set(re.findall(r"[\w][\w-]*", found.group(1)))
    rows = store.all(
        "SELECT DISTINCT uid, doc_id FROM documents WHERE org IS ? AND matter IS ? AND uid <> ? "
        "AND authority <= ? AND superseded_by IS NULL",
        org,
        matter,
        uid,
        rank,
    )
    return [row["uid"] for row in rows if row["doc_id"] in named]


def invalidate(store: Store, changed: list[Node]) -> list[Node]:
    """Mark every dependant of the changed nodes stale, following the graph to the end."""
    stale: list[Node] = []
    queue = deque(changed)
    while queue:
        parent = queue.popleft()
        valid = current_version(store, parent)
        rows = store.all(
            "SELECT child_type, child_id, child_version, parent_version FROM edges "
            "WHERE parent_type = ? AND parent_id = ?",
            parent.type,
            parent.id,
        )
        for row in rows:
            child = Node(row["child_type"], row["child_id"])
            if row["parent_version"] == valid or child in stale:
                continue
            if _mark_stale(store, child, int(row["child_version"])):
                stale.append(child)
                queue.append(child)
    return stale


def _mark_stale(store: Store, child: Node, version: int) -> bool:
    if child.type == "plan_task":
        done = store.db.execute(
            "UPDATE plan_tasks SET status = 'stale' WHERE turn = ? AND task_id = ? AND attempt = ? "
            "AND status = 'done'",
            (*_task_key(child.id), version),
        )
        return done.rowcount > 0
    if child.type not in _TABLE:
        return False  # approvals are never edited: the write gate checks their sources itself
    row = store.current(_TABLE[child.type], child.id)
    if row is None or row["version"] != version or row["status"] not in {"active", "proposed", "open"}:
        return False
    new_version = store.revise(_TABLE[child.type], child.id, status="stale")
    parents = store.all(
        "SELECT * FROM edges WHERE child_type = ? AND child_id = ? AND child_version = ?",
        child.type,
        child.id,
        version,
    )
    link(
        store,
        child,
        new_version,
        [(Node(p["parent_type"], p["parent_id"]), int(p["parent_version"])) for p in parents],
    )
    return True


# --- who may see what a request made ----------------------------------------------------------------
def turn_visibility(store: Store, floor: str, turn: int | None = None) -> str:
    """The strictest class among everything this request read, and never looser than `floor`."""
    seen, reader = [floor], str(turn or store.turn)
    for edge in store.all("SELECT * FROM edges WHERE child_type = 'turn' AND child_id = ?", reader):
        if edge["parent_type"] == "document":
            row = document(store, edge["parent_id"], edge["parent_version"])
        elif edge["parent_type"] in RECORDS:
            row = store.one(
                f"SELECT visibility FROM {RECORDS[edge['parent_type']]} WHERE uid = ? AND version = ?",  # noqa: S608
                edge["parent_id"],
                edge["parent_version"],
            )
        else:
            row = None
        if row:
            seen.append(row["visibility"])
    return strictest(seen)


RECORDS = {
    "memory": "memory",
    "artifact": "artifacts",
    "item": "items",
    "claim": "claims",
    "followup": "followups",
    "proposal": "proposals",
    "research": "research",
}
