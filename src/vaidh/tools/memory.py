"""Matter memory and saved artifacts. The model proposes a change; this code decides.

Rules for a write: the quote is in the current source version, the source has enough authority, the
value is really in the quote, and the record is not a duplicate or one that was deleted.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from vaidh.core.authority import COURT, LABELS, SIGNED
from vaidh.core.catalogue import CATALOGUE, coerce, unsupported_parts
from vaidh.core.db import Store
from vaidh.core.graph import Node, document, invalidate, link, turn_visibility
from vaidh.core.models import canonical, digest
from vaidh.core.scope import DEFAULT_VISIBILITY, strictest
from vaidh.core.text import locate

from .base import Args, ToolContext, ToolError, ToolResult, required
from .documents import find_visible

# A saved value with no recorded source was accepted by the firm earlier. Only a signed record or
# a court record may change it.
UNSOURCED_AUTHORITY = SIGNED
MAX_VALUE = 500
PRIVATE = "lawyer_private"


def memory_uid(org: str, matter: str, key: str) -> str:
    return f"{org}/{matter}/{key}"


def load_fixture(store: Store, org: str, matter: str, memory: dict, artifacts: dict | None) -> None:
    for key, value in memory.items():
        store.revise(
            "memory",
            memory_uid(org, matter, key),
            key=key,
            value=canonical(value),
            org=org,
            matter=matter,
            visibility=DEFAULT_VISIBILITY,
            status="active",
            assertion="party_claim",
            authority=UNSOURCED_AUTHORITY,
        )
    for artifact_id, body in (artifacts or {}).items():
        uid = f"{org}/{matter}/{artifact_id}"
        version = store.revise(
            "artifacts",
            uid,
            artifact_id=artifact_id,
            kind="saved",
            body=canonical(body),
            org=org,
            matter=matter,
            visibility=DEFAULT_VISIBILITY,
            status="active",
        )
        _link_artifact(store, uid, version, org, matter, body, [])


def read_memory(ctx: ToolContext, args: Args) -> ToolResult:
    clause, params = ctx.scope.where()
    rows = ctx.store.all(
        "SELECT * FROM memory WHERE valid_to_seq IS NULL AND status IN ('active', 'stale') "  # noqa: S608
        f"AND {clause} ORDER BY uid",
        *params,
    )
    if not ctx.structured:
        note = "this workspace keeps no structured memory; use the earlier requests that are shown"
        return ToolResult({"memory": [], "artifacts": [], "note": note})
    wanted = args.get("key", "").strip()
    artifacts = ctx.store.all(
        f"SELECT * FROM artifacts WHERE valid_to_seq IS NULL AND {clause} ORDER BY uid",  # noqa: S608
        *params,
    )
    if wanted:
        rows = [row for row in rows if row["key"] == wanted]
        artifacts = [a for a in artifacts if a["artifact_id"] == wanted]
    _check_private_choice(ctx, [*rows, *artifacts], wanted, args)
    # Lawyer-private records are named but not shown until someone asks for one by its ID.
    private = [r for r in [*rows, *artifacts] if r["visibility"] == PRIVATE and not wanted]
    rows = [r for r in rows if r not in private]
    artifacts = [a for a in artifacts if a not in private]
    data = {
        **({"private_records": [r["uid"].rsplit("/", 1)[-1] for r in private]} if private else {}),
        "memory": [_describe(ctx.store, row) for row in rows],
        "artifacts": [
            {"artifact_id": a["artifact_id"], "status": a["status"], "body": json.loads(a["body"])}
            for a in artifacts
        ],
    }
    summary = {
        "memory": [{"uid": r["uid"], "version": r["version"], "sha256": digest(r["value"])} for r in rows],
        "artifacts": [{"uid": a["uid"], "version": a["version"], "status": a["status"]} for a in artifacts],
    }
    shown = [("memory", r["uid"], int(r["version"])) for r in rows]
    shown += [("artifact", a["uid"], int(a["version"])) for a in artifacts]
    return ToolResult(data, shown=shown, summary=summary)


def _check_private_choice(ctx: ToolContext, found: list[sqlite3.Row], wanted: str, args: Args) -> None:
    """Reading a private record hides the request's whole result from the team, so it takes two steps."""
    if not wanted or not any(row["visibility"] == PRIVATE for row in found):
        return
    if args.get("private", "").strip().lower() == "yes":
        return
    raise ToolError(
        "private_record",
        "this record is private to the lawyers. If you open it, everything this request produces becomes "
        "private too and the rest of the team cannot use it. Go on without it, unless the request itself "
        "is about this record; then call again with private=yes",
    )


def _describe(store: Store, row: sqlite3.Row) -> dict[str, Any]:
    item = {
        "key": row["key"],
        "value": json.loads(row["value"]),
        "status": row["status"],
        "assertion": row["assertion"],
        "authority": LABELS[row["authority"]] if row["source_uid"] else "saved earlier, source not recorded",
    }
    if row["source_uid"]:
        source = document(store, row["source_uid"], row["source_version"])
        item["source_id"] = source["doc_id"] if source else None
    return item


def write_memory(ctx: ToolContext, args: Args) -> ToolResult:
    if args.get("artifact_id", "").strip():
        return _write_artifact(ctx, args)
    key = required(args, "key").lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}", key):
        raise ToolError("invalid_key", "a key is a short lower-case name such as hearing")
    source, quote = _checked_source(ctx, args)
    value = _checked_value(key, required(args, "value"), quote)
    uid = memory_uid(source["org"], source["matter"], key)
    old = ctx.store.current("memory", uid)
    if old and not ctx.scope.permits(old["org"], old["matter"], old["visibility"]):
        ctx.blocked.append(uid)
        raise ToolError("not_allowed", "this key cannot be written")
    if old and old["status"] == "active" and json.loads(old["value"]) == value:
        return ToolResult({"status": "unchanged", "key": key}, summary={"uid": uid, "status": "unchanged"})
    _check_tombstone(ctx.store, uid, value, source["uid"])
    if old:
        _check_may_replace(ctx, old, source)
        if isinstance(json.loads(old["value"]), int) and str(value).isdigit():
            value = int(value)
    with ctx.store.transaction():
        version = ctx.store.revise(
            "memory",
            uid,
            key=key,
            value=canonical(value),
            org=source["org"],
            matter=source["matter"],
            visibility=strictest(
                [_value_class(ctx, source, key, value, quote), *([old["visibility"]] if old else [])]
            ),
            status="active",
            assertion=_assertion(source, args.get("assertion", "")),
            polarity="supports",
            authority=source["authority"],
            source_uid=source["uid"],
            source_version=source["version"],
            quote=quote,
        )
        link(
            ctx.store,
            Node("memory", uid),
            version,
            [(Node("document", source["uid"]), int(source["version"]))],
        )
        stale = invalidate(ctx.store, [Node("memory", uid)])
        ctx.faults.hit("during_memory_write")
    names = [_artifact_name(ctx.store, node.id) for node in stale if node.type == "artifact"]
    return ToolResult(
        {"status": "saved", "key": key, "made_stale": names},
        summary={
            "uid": uid,
            "version": version,
            "value_sha256": digest(canonical(value)),
            "source": source["doc_id"],
            "made_stale": names,
        },
    )


def _value_class(ctx: ToolContext, source: sqlite3.Row, key: str, value: Any, quote: str) -> str:
    """A value the source itself states is as visible as the source. Any other wording is our own."""
    stated = key in CATALOGUE or locate(str(value), quote) is not None
    ours = turn_visibility(ctx.store, ctx.scope.work_class)
    return source["visibility"] if stated else strictest([source["visibility"], ours])


def _artifact_name(store: Store, uid: str) -> str:
    row = store.current("artifacts", uid)
    return row["artifact_id"] if row else uid


def _checked_source(ctx: ToolContext, args: Args) -> tuple[sqlite3.Row, str]:
    source_id, quote = required(args, "source_id"), required(args, "quote")
    session = ctx.store.one(
        "SELECT * FROM documents WHERE doc_id = ? AND listed = 0 AND org = ? AND matter = ?",
        source_id,
        ctx.scope.org,
        ctx.scope.matter,
    )
    source = session or find_visible(ctx, source_id)
    if source["superseded_by"]:
        raise ToolError("source_not_current", f"{source_id!r} has been replaced by a newer record")
    span = locate(quote, source["text"])
    if span is None:
        raise ToolError("quote_not_found", f"the quote is not in {source_id!r}; copy it exactly")
    return source, source["text"][span[0] : span[1]]


def _checked_value(key: str, raw: str, quote: str) -> Any:
    if len(raw) > MAX_VALUE:
        raise ToolError("value_too_long", f"a value may have at most {MAX_VALUE} characters")
    value: Any = raw.strip()
    if key in CATALOGUE:
        try:
            value = coerce(key, raw)
        except ValueError as error:
            raise ToolError("invalid_value", str(error)) from None
        if value is None:
            raise ToolError("invalid_value", "an unknown value is not saved")
    missing = unsupported_parts(value, quote)
    if missing:
        raise ToolError("value_not_in_quote", f"the quote does not contain: {', '.join(missing)}")
    return value


def _check_may_replace(ctx: ToolContext, old: sqlite3.Row, source: sqlite3.Row) -> None:
    if source["authority"] < old["authority"]:
        ctx.store.trace(
            "memory",
            "conflict",
            input={"uid": old["uid"], "source": source["doc_id"]},
            output={"kept_version": old["version"]},
            status="kept_higher_authority",
            task_id=ctx.task_id,
        )
        raise ToolError(
            "lower_authority",
            "the saved value comes from a stronger source, so it was kept and the conflict was logged",
        )
    if not old["source_uid"] or source["authority"] > old["authority"]:
        return
    previous = document(ctx.store, old["source_uid"], old["source_version"])
    if previous and previous["arrived_seq"] > source["arrived_seq"]:
        raise ToolError("older_source", "the saved value comes from a newer source of equal authority")


def _check_tombstone(store: Store, uid: str, value: Any, source_uid: str) -> None:
    if store.one(
        "SELECT 1 FROM tombstones WHERE uid = ? AND (value_hash = ? OR source_uid = ?)",
        uid,
        digest(canonical(value)),
        source_uid,
    ):
        raise ToolError("deleted_record", "this record was deleted and cannot be saved again")


def _assertion(source: sqlite3.Row, proposed: str) -> str:
    if proposed == "preference" and source["authority"] < COURT:
        return "preference"
    return "confirmed" if source["authority"] >= COURT else "party_claim"


def _write_artifact(ctx: ToolContext, args: Args) -> ToolResult:
    artifact_id, name = args["artifact_id"].strip(), required(args, "key")
    source, quote = _checked_source(ctx, args)
    value = _checked_value(name, required(args, "value"), quote)
    org, matter = source["org"], source["matter"]
    uid = f"{org}/{matter}/{artifact_id}"
    old = ctx.store.current("artifacts", uid)
    if old and not ctx.scope.permits(old["org"], old["matter"], old["visibility"]):
        ctx.blocked.append(uid)
        raise ToolError("not_allowed", "this artifact cannot be written")
    body = json.loads(old["body"]) if old else {}
    if not isinstance(body, dict):
        raise ToolError("not_editable", "this artifact has no named fields")
    copied = name in CATALOGUE or name in _depends_on(body)
    if old and old["kind"] != "derived" and not copied:
        raise ToolError(
            "not_editable",
            "text that a person saved is not rewritten here; only a value copied from a record can be "
            "corrected. Put new findings in your report",
        )
    remembered = ctx.store.current("memory", memory_uid(org, matter, name))
    agrees = bool(
        remembered and remembered["status"] == "active" and json.loads(remembered["value"]) == value
    )
    if remembered and remembered["status"] == "active" and not agrees:
        raise ToolError("conflicts_with_memory", f"correct the saved {name!r} memory first")
    if name in body and not agrees and source["authority"] < UNSOURCED_AUTHORITY:
        raise ToolError("lower_authority", "this source is too weak to change a saved artifact")
    body[name] = value
    with ctx.store.transaction():
        version = ctx.store.revise(
            "artifacts",
            uid,
            artifact_id=artifact_id,
            kind=old["kind"] if old else "derived",
            body=canonical(body),
            org=org,
            matter=matter,
            visibility=strictest(
                [_value_class(ctx, source, name, value, quote), *([old["visibility"]] if old else [])]
            ),
            status="active" if _agrees_with_memory(ctx.store, org, matter, body) else "stale",
        )
        parents = [(Node("document", source["uid"]), int(source["version"]))]
        _link_artifact(ctx.store, uid, version, org, matter, body, parents)
    return ToolResult(
        {"status": "saved", "artifact_id": artifact_id, "field": name},
        summary={"uid": uid, "version": version, "field": name, "source": source["doc_id"]},
    )


def _depends_on(body: Any) -> list[str]:
    names = body.get("depends_on", []) if isinstance(body, dict) else []
    return [name for name in names if isinstance(name, str)] if isinstance(names, list) else []


def _agrees_with_memory(store: Store, org: str, matter: str, body: dict[str, Any]) -> bool:
    """An artifact is repaired once each field it copies from memory equals the current value."""
    for name in _depends_on(body):
        row = store.current("memory", memory_uid(org, matter, name))
        if name in body and row and json.loads(row["value"]) != body[name]:
            return False
    return True


def _link_artifact(
    store: Store, uid: str, version: int, org: str, matter: str, body: Any, parents: list
) -> None:
    for name in _depends_on(body):
        memory = memory_uid(org, matter, name)
        row = store.current("memory", memory)
        if row:
            parents = [*parents, (Node("memory", memory), int(row["version"]))]
    link(store, Node("artifact", uid), version, parents)


def delete_memory(store: Store, uid: str) -> list[Node]:
    """Remove a memory for good. Only trusted code calls this; it is not a tool.

    Every version and every recorded prompt loses the text. A tombstone with hashes stays behind.
    """
    rows = store.all("SELECT * FROM memory WHERE uid = ?", uid)
    if not rows:
        return []
    with store.transaction():
        for row in rows:
            store.insert(
                "tombstones",
                uid=uid,
                value_hash=digest(row["value"]),
                source_uid=row["source_uid"],
                deleted_seq=store.seq,
            )
            for text in (str(json.loads(row["value"])), row["quote"] or ""):
                if len(text) >= 3:
                    _redact(store, text)
        store.db.execute("DELETE FROM memory WHERE uid = ?", (uid,))
        stale = invalidate(store, [Node("memory", uid)])
        store.trace("memory", "delete", input={"uid": uid}, output={"versions": len(rows)}, status="purged")
    return stale


def _redact(store: Store, text: str) -> None:
    escaped = json.dumps(text, ensure_ascii=False)[1:-1]
    for table, column in (
        ("llm_calls", "request"),
        ("llm_calls", "response"),
        ("history", "body"),
        ("plan_tasks", "result"),
        ("turns", "result"),
        ("summaries", "text"),
        ("contexts", "included"),
        ("contexts", "omitted"),
        ("run_state", "body"),
    ):
        for needle in dict.fromkeys((text, escaped, json.dumps(escaped, ensure_ascii=False)[1:-1])):
            store.db.execute(
                f"UPDATE {table} SET {column} = REPLACE({column}, ?, '[deleted]') "  # noqa: S608
                f"WHERE {column} IS NOT NULL",
                (needle,),
            )
