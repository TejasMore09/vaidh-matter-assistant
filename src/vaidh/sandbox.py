"""Break a copy of a run: kill its worker, switch a tool off, change a document or send a message again.

The run it is copied from is opened read-only and never written. A copy carries the mark `sandbox` in its
own state, and only a marked copy can be broken. The stand-in model is the default, so this needs no key
and uses no quota.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from vaidh.core.db import Store
from vaidh.core.models import NewDocument
from vaidh.session import DATA_DIR, build_options, desk, queue, run_folder
from vaidh.storyformat import Request
from vaidh.supervisor.faults import Faults, Point
from vaidh.supervisor.gateway import TOOLS
from vaidh.supervisor.living import Living, exclusive
from vaidh.supervisor.windows import REVIEW
from vaidh.tools import citations
from vaidh.tools.base import ToolContext, ToolError
from vaidh.tools.documents import find_visible
from vaidh.tools.library import SPECS, load_units, unit_tools

EFFECTS = ("tasks", "calendar", "outbox")


class Amendment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_id: str
    text: str = Field(min_length=1, max_length=200_000)


class Break(BaseModel):
    """At least one of the four faults. They can be combined."""

    model_config = ConfigDict(extra="forbid")
    kill_worker_at: Point | None = None
    disable_tool: str | None = None
    amend_document: Amendment | None = None
    resend_request: str | None = Field(
        default=None,
        description="ID of a request of this person that was delivered already; it is delivered once more, "
        "unchanged. Alone, it asks nothing new",
    )
    request: str | None = Field(
        default=None, description="asked in the copy; else what waits there, or the last one again"
    )
    from_event: str | None = Field(default=None, description="copy the state saved at this event")
    model: Literal["stand_in", "live"] = "stand_in"


class CannotBreak(ValueError):
    pass


def make_copy(source: Path, change: Break, actor_id: str) -> Path:
    """A marked copy with the changed document in it and a request waiting. `serve` then runs it."""
    if not (_faults(change) or change.resend_request):
        raise CannotBreak(
            "choose at least one of kill_worker_at, disable_tool, amend_document and resend_request"
        )
    target = source.with_name(f"{source.name[:90]}-sandbox-{uuid.uuid4().hex[:6]}")
    saved = _saved_state(source, change.from_event)
    target.mkdir()
    try:
        source_uri = f"{saved.resolve().as_uri()}?mode=ro"
        with (
            closing(sqlite3.connect(source_uri, uri=True)) as old,
            closing(sqlite3.connect(target / "state.sqlite")) as new,
        ):
            old.backup(new)
        with desk(target) as living:
            _prepare(living, source.name, change, actor_id)
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)  # only the folder made above
        raise
    return target


def _faults(change: Break) -> bool:
    return bool(change.kill_worker_at or change.disable_tool or change.amend_document)


def _saved_state(source: Path, event_id: str | None) -> Path:
    if event_id is None:
        return source / "state.sqlite"
    names = (p for p in (source / "snapshots").glob("*.sqlite") if p.stem.endswith(f"-{event_id}-event"))
    saved = next(iter(sorted(names)), None)
    if saved is None:
        raise CannotBreak(f"no state was saved at event {event_id!r}")
    return saved


def _prepare(living: Living, source: str, change: Break, actor_id: str) -> None:
    store, actor = living.store, living.world.actor(actor_id)
    names = [t["name"] for t in tools() if t["can_be_switched_off"]]
    if change.disable_tool and change.disable_tool not in names:
        raise CannotBreak(f"no tool is called {change.disable_tool!r}: {', '.join(names)}")
    sent = _own_request(store, actor_id, change.resend_request) if change.resend_request else None
    if amended := change.amend_document:
        ctx = ToolContext(store, actor.scope, Faults(), frozenset())
        try:
            old = find_visible(ctx, amended.doc_id)
        except ToolError:
            raise CannotBreak(f"no document {amended.doc_id!r}") from None
        name = f"sandbox-{store.seq + 1}"
        place = {k: old[k] for k in ("doc_id", "org", "matter", "kind", "visibility")}
        with store.transaction():
            store.record_event("add_documents", {"event_id": name, "type": "add_documents"})
            arrival = living._add_document(NewDocument(text=amended.text, **place))
            living.open_window(name, [arrival], actor_id)  # the person who acts now is the last active one
    resent = _send_again(living, sent) if sent else None
    waiting = store.one("SELECT 1 FROM turns WHERE status IN ('queued', 'running') AND kind <> ?", REVIEW)
    again = None if waiting or not _faults(change) else _last_request(store, actor_id)
    text = change.request or again
    if text:
        queue(living, actor_id, text, f"sandbox-{uuid.uuid4().hex[:8]}")
    elif not amended and not waiting and not sent:
        raise CannotBreak("this person has asked nothing yet, so send a request as well")
    store.save_state("sandbox_result", None)  # the original may be a copy that was broken before
    store.save_state(
        "sandbox",
        {
            "copy_of": source,
            "by": actor_id,
            "change": change.model_dump(),
            "before": _effects(store),
            "resent": resent,
        },
    )


def tools() -> list[dict[str, Any]]:
    """The tools a request in a living matter has: those of the matter, and the court library's if it is
    installed. The units of the library are left on, because a run does not depend on a single one."""
    groups = [("matter", TOOLS)]
    if DATA_DIR.exists():
        groups += [("library", {**SPECS, **citations.SPECS}), ("unit", unit_tools(load_units(DATA_DIR)))]
    return [
        {
            "name": name,
            "description": spec.description,
            "args": spec.args,
            "group": group,
            "can_be_switched_off": group != "unit",
        }
        for group, specs in groups
        for name, spec in sorted(specs.items())
    ]


def _own_request(store: Store, actor_id: str, request_id: str) -> sqlite3.Row:
    row = store.one(
        "SELECT * FROM turns WHERE request_id = ? AND actor_id = ? AND kind <> ? ORDER BY turn LIMIT 1",
        request_id,
        actor_id,
        REVIEW,
    )
    if row is None:  # also when somebody else sent it: that it exists is not said
        raise CannotBreak(f"this person has sent no request {request_id!r}")
    return row


def _send_again(living: Living, row: sqlite3.Row) -> dict[str, Any]:
    """Deliver the same message under the same delivery ID, as a channel does that got no confirmation."""

    def count() -> int:
        found = living.store.one("SELECT COUNT(*) AS n FROM turns")
        return int(found["n"]) if found else 0

    same = {k: row[k] for k in ("request_id", "actor_id", "text", "kind", "channel")}
    before = count()
    with living.store.transaction():
        turn = living.deliver(Request(**same, attachments=json.loads(row["attachments"])), row["delivery_id"])
        about = {"request_id": row["request_id"], "delivery_id": row["delivery_id"]}
        scope = [[row["org"], row["matter"], row["visibility"]]]
        living.store.trace(
            "event",
            "redeliver_request",
            input={"scope": scope, **about},
            status="queued" if turn else "duplicate_delivery_ignored",
        )
    counts = {"requests_before": before, "requests_after": count()}
    return {**about, "first_turn": row["turn"], "accepted": turn is not None, **counts}


def _last_request(store: Store, actor_id: str) -> str | None:
    row = store.one(
        "SELECT text FROM turns WHERE actor_id = ? AND kind = 'request' ORDER BY turn DESC LIMIT 1", actor_id
    )
    return row["text"] if row else None


def _effects(store: Store) -> dict[str, int]:
    count = {t: store.one(f"SELECT COUNT(*) AS n FROM {t}") for t in (*EFFECTS, "ledger")}  # noqa: S608
    return {t: int(row["n"]) if row else 0 for t, row in count.items()}


def is_copy(store: Store) -> dict[str, Any] | None:
    return store.load_state("sandbox")


def serve(run: str) -> dict[str, Any]:
    """Work through what waits in a copy, with its fault armed. Refuses anything but a copy."""
    folder = run_folder(run)
    with closing(Store(folder / "state.sqlite", folder.name, readonly=True)) as store:
        about = is_copy(store)
    if about is None:
        raise SystemExit(f"{folder.name} is not a sandbox copy")
    change = Break.model_validate(about["change"])
    if change.model == "stand_in":
        os.environ["VAIDH_LLM_MODE"] = "fake"
    with exclusive(folder):
        living = Living.reopen(folder, build_options())
        try:
            return run_copy(living, change, about)
        finally:
            living.close()


def run_copy(living: Living, change: Break, about: dict[str, Any]) -> dict[str, Any]:
    if change.kill_worker_at:
        living.faults.arm_kill(change.kill_worker_at)
    if change.disable_tool:
        living.faults.fail_tool(change.disable_tool, "switched off in the sandbox", always=True)
    store, first, outcomes = living.store, len(living.worker_pids), []
    begun = store.one("SELECT COALESCE(MAX(n), 0) AS n FROM trace")
    while row := living.pending():
        result = living.serve(row)
        ended = store.one("SELECT status, outcome FROM turns WHERE turn = ?", row["turn"])
        line = {"request_id": row["request_id"], "kind": row["kind"], "turn": row["turn"]}
        outcomes.append({**line, **(dict(ended) if ended else {}), "failure": result.get("failure")})
    failed = store.one(
        "SELECT COUNT(*) AS n FROM trace WHERE n > ? AND name = ? "
        "AND kind = 'tool' AND status = 'unavailable'",
        begun["n"] if begun else 0,
        change.disable_tool or "",
    )
    ledger = [r["action_id"] for r in store.all("SELECT action_id FROM ledger")]
    now = _effects(store)
    found = {
        "requests": outcomes,
        "worker_killed": bool(living.faults.kills_fired) if change.kill_worker_at else None,
        "workers_used": len(living.worker_pids) - first,
        "tool_calls_refused": int(failed["n"]) if failed and change.disable_tool else None,
        "resent": about.get("resent"),
        "new_effects": {name: now[name] - about["before"][name] for name in now},
        "duplicate_effects": len(ledger) - len(set(ledger)),
        "audit_chain_intact": store.verify_trace() is None,
    }
    store.save_state("sandbox_result", found)
    return found
