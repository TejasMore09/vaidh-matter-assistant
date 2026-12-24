"""Change impact: what one version of a document did to the matter, and what it left alone.

Everything is read from the saved versions and the dependency graph. A record is only listed as stale if
it was marked at the moment the document arrived and rests, directly or through others, on what the
document replaced. Records outside the reader's scope are left out.
"""

from __future__ import annotations

import json
import sqlite3
from collections import deque
from typing import Any

from vaidh.core.db import Store
from vaidh.core.graph import document
from vaidh.core.scope import Scope
from vaidh.supervisor import writegate
from vaidh.supervisor.triage import TABLES, describe
from vaidh.supervisor.view import event_numbers

LIVE = ("active", "open", "proposed", "supported")
EFFECTS = {"tasks": "task", "calendar": "calendar entry", "outbox": "message"}
Row = dict[str, Any]


class NoDocument(LookupError):
    pass


def _tables(store: Store) -> dict[str, str]:
    here = {r["name"] for r in store.all("SELECT name FROM sqlite_master WHERE type = 'table'")}
    return {type_: table for type_, table in TABLES.items() if table in here}


def _permits(scope: Scope | None, row: Any) -> bool:
    return scope is None or scope.permits(row["org"], row["matter"], row["visibility"])


def find_document(store: Store, doc_id: str, version: str | None, scope: Scope | None) -> sqlite3.Row:
    rows = [
        r
        for r in store.all("SELECT * FROM documents WHERE doc_id = ? ORDER BY version", doc_id)
        if _permits(scope, r) and version in {None, str(r["version"]), r["label"]}
    ]
    if not rows:
        raise NoDocument(f"no document {doc_id!r}" + (f" with version {version!r}" if version else ""))
    return rows[-1]


def change_impact(store: Store, doc_id: str, version: str | None = None, scope: Scope | None = None) -> Row:
    row = find_document(store, doc_id, version, scope)
    seq = int(row["arrived_seq"])
    replaced = _replaced(store, row)
    stale = _stale(store, row, replaced)
    shown = [line for line in stale.values() if _permits(scope, line["row"])]
    lost, kept = _approvals(store, row, replaced, scope)
    lines = [_line(store, line, stale, scope) for line in shown]
    names = {number: name for name, number in event_numbers(store).items()}
    return {
        "document": doc_id,
        "version": row["label"],
        "kind": row["kind"],
        "event": names.get(seq),
        "seq": seq,
        "replaced": [f"{r['doc_id']} {r['label']}" for r in replaced if _permits(scope, r)],
        "stale": [line for line in lines if line["what"] != "research conclusion"],
        "reopened_conclusions": [line for line in lines if line["what"] == "research conclusion"],
        "approvals_no_longer_valid": lost,
        "left_alone": [*_untouched(store, row, stale, scope), *kept, *_old_versions(replaced, scope)],
    }


def _replaced(store: Store, row: sqlite3.Row) -> list[sqlite3.Row]:
    """The version before, and other records that this one takes the place of."""
    before = document(store, row["uid"], int(row["version"]) - 1) if row["version"] > 1 else None
    others = store.all(
        "SELECT * FROM documents WHERE superseded_by = ? AND arrived_seq <= ?", row["uid"], row["arrived_seq"]
    )
    first = int(row["version"]) == 1 or before is None
    return [*([before] if before else []), *(others if first else [])]


def _stale(store: Store, row: sqlite3.Row, replaced: list[sqlite3.Row]) -> dict[tuple[str, str], Row]:
    """Walk the graph as the change did, and keep what was marked stale at that moment."""
    seq, found = int(row["arrived_seq"]), {}
    tables = _tables(store)
    queue = deque(("document", r["uid"], int(r["version"]), None) for r in replaced)
    while queue:
        type_, uid, version, _ = parent = queue.popleft()
        edges = store.all(
            "SELECT * FROM edges WHERE parent_type = ? AND parent_id = ? AND parent_version = ?",
            type_,
            uid,
            version,
        )
        for edge in edges:
            child, id_, old = edge["child_type"], edge["child_id"], int(edge["child_version"])
            if (child, id_) in found or child not in tables:
                continue
            after = store.one(
                f"SELECT * FROM {tables[child]} WHERE uid = ? AND version = ? "  # noqa: S608
                "AND status = 'stale' AND valid_from_seq = ?",
                id_,
                old + 1,
                seq,
            )
            if after is not None:
                found[(child, id_)] = {"type": child, "row": after, "parent": parent[:2]}
                queue.append((child, id_, old, None))
    return found


def _line(store: Store, line: Row, stale: dict[tuple[str, str], Row], scope: Scope | None) -> Row:
    told = describe(None, line["type"], line["row"])  # type: ignore[arg-type]
    type_, uid = line["parent"]
    if type_ == "document":
        source = store.one("SELECT * FROM documents WHERE uid = ? LIMIT 1", uid)
        rests = source["doc_id"] if source and _permits(scope, source) else None
    else:
        above = stale[(type_, uid)]["row"]
        rests = describe(None, type_, above)["ref"] if _permits(scope, above) else None  # type: ignore[arg-type]
    now = store.current(TABLES[line["type"]], line["row"]["uid"])
    status = "removed" if now is None else now["status"]
    found = {k: told[k] for k in ("ref", "what", "text")} | {"rests_on": rests}
    found["now"] = "still stale" if status == "stale" else f"renewed, {status}" if status in LIVE else status
    if line["type"] == "research" and now is not None:
        effect = json.loads(now["body"]).get("effect")
        found["effect"] = {k: effect.get(k) for k in ("effect", "why")} if effect else None
    return found


def _approvals(
    store: Store, row: sqlite3.Row, replaced: list[sqlite3.Row], scope: Scope | None
) -> tuple[list[Row], list[Row]]:
    """Approvals given before the document came, and whether they could still be used after it."""
    seq, gone = int(row["arrived_seq"]), {(r["uid"], int(r["version"])) for r in replaced}
    newest: dict[str, writegate.ApprovedAction] = {}
    for raw in store.all("SELECT * FROM approvals WHERE seq < ? ORDER BY seq", seq):
        if raw["org"] == row["org"] and raw["matter"] == row["matter"] and _permits(scope, raw):
            newest[raw["action_id"]] = writegate.ApprovedAction(dict(raw))
    lost, kept = [], []
    for action, approval in newest.items():
        receipt = store.one("SELECT committed_seq FROM ledger WHERE action_id = ?", action)
        about = {"ref": f"approval:{approval.approval_id}", "what": "approval", "text": action}
        if receipt and receipt["committed_seq"] < seq:
            why = "its action was carried out before; a change does not undo what was done"
            kept.append({**about, "why": why, "count": 1})
            continue
        ranks = [d["authority"] for s in approval.sources if (d := document(store, s.uid, s.version))]
        if any((s.uid, s.version) in gone for s in approval.sources):
            why = "a source it names was replaced, so a new approval is needed"
        elif ranks and row["authority"] >= min(ranks):
            why = "a newer record of equal or higher authority came, so it waits for a review of that record"
        else:
            kept.append({**about, "why": "its sources did not change", "count": 1})
            continue
        lost.append({**about, "why": why, "used_later": bool(receipt)})
    return lost, kept


def _untouched(
    store: Store, row: sqlite3.Row, stale: dict[tuple[str, str], Row], scope: Scope | None
) -> list[Row]:
    """Records of the matter that were valid before the change and stayed so, grouped by kind."""
    seq, groups = int(row["arrived_seq"]), {}
    for type_, table in _tables(store).items():
        rows = store.all(
            f"SELECT * FROM {table} WHERE org = ? AND matter = ? AND valid_from_seq < ? "  # noqa: S608
            "AND (valid_to_seq IS NULL OR valid_to_seq >= ?) ORDER BY version",
            row["org"],
            row["matter"],
            seq,
            seq,
        )
        newest = {r["uid"]: r for r in rows}
        for uid, saved in newest.items():
            if saved["status"] in LIVE and (type_, uid) not in stale and _permits(scope, saved):
                told = describe(None, type_, saved)  # type: ignore[arg-type]
                groups.setdefault(told["what"], []).append(told["ref"])
    found = [
        {"what": what, "count": len(refs), "refs": refs, "why": "it does not rest on what was replaced"}
        for what, refs in groups.items()
    ]
    for table, what in EFFECTS.items():
        rows = store.all(
            f"SELECT * FROM {table} WHERE org = ? AND matter = ? AND valid_from_seq < ? "  # noqa: S608
            "AND (valid_to_seq IS NULL OR valid_to_seq >= ?)",
            row["org"],
            row["matter"],
            seq,
            seq,
        )
        refs = [f"{table}:{r['record_id']}" for r in rows if _permits(scope, r)]
        if refs:
            why = "it changes only through an action that a person approves"
            found.append({"what": what, "count": len(refs), "refs": refs, "why": why})
    return found


def _old_versions(replaced: list[sqlite3.Row], scope: Scope | None) -> list[Row]:
    refs = [f"{r['doc_id']} {r['label']}" for r in replaced if _permits(scope, r)]
    why = "the replaced text is kept, so earlier work can still be checked against it"
    return [{"what": "document", "count": len(refs), "refs": refs, "why": why}] if refs else []


def as_text(found: Row) -> str:
    came = f" (event {found['event']})" if found["event"] else ""
    lines = [f"{found['document']} {found['version']}, {found['kind']}{came}"]
    lines.append("Replaced: " + (", ".join(found["replaced"]) or "nothing"))

    def part(title: str, rows: list[str]) -> None:
        lines.extend(["", f"{title} ({len(rows)})", *[f"  {r}" for r in rows or ["none"]]])

    def told(r: Row) -> str:
        effect = f"; {r['effect']['effect']}: {r['effect']['why']}" if r.get("effect") else ""
        text = r["text"] if isinstance(r["text"], str) else json.dumps(r["text"], ensure_ascii=False)
        return (
            f"{r['ref']} [{r['now']}] {text[:150]}  <- {r['rests_on'] or 'a record you may not see'}{effect}"
        )

    part("Became stale", [told(r) for r in found["stale"]])
    part("Conclusions reopened", [told(r) for r in found["reopened_conclusions"]])
    part(
        "Approvals no longer valid", [f"{r['text']}: {r['why']}" for r in found["approvals_no_longer_valid"]]
    )
    alone = [f"{r['count']} x {r['what']}: {r['why']}" for r in found["left_alone"]]
    part("Deliberately left alone", alone)
    return "\n".join(lines)
