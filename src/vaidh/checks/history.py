"""`vaidh state RUN --at EVENT`: the matter as it stood right after any event, from the saved versions."""

from __future__ import annotations

import json
from typing import Any

from vaidh.core.db import Store
from vaidh.core.scope import Scope
from vaidh.storyformat import World
from vaidh.supervisor import view


class NotThere(LookupError):
    pass


def number_of(store: Store, event: str | None) -> int:
    """The position of an event in the log, by its ID or its number."""
    if event is None:
        return store.seq
    numbers = view.event_numbers(store)
    if event in numbers:
        return numbers[event]
    if event.isdigit() and int(event) in numbers.values():
        return int(event)
    raise NotThere(f"the run has no event {event!r}. It has: {', '.join(numbers)}")


def scope_of(store: Store, actor: str | None) -> Scope | None:
    if actor is None:
        return None
    known = store.one("SELECT 1 FROM sqlite_master WHERE name = 'run_state'")
    saved = store.load_state("world") if known else None
    if not saved:
        raise NotThere("this run has one person only; leave --actor out")
    world = World.model_validate(saved)
    try:
        return world.actor(actor).scope
    except KeyError:
        raise NotThere(f"no person {actor!r} in this run") from None


def show(store: Store, event: str | None, actor: str | None, whole: bool) -> str:
    seq = number_of(store, event)
    found = view.state(store, scope_of(store, actor), seq)
    if whole:
        return json.dumps(found, ensure_ascii=False, indent=1)
    names = {number: name for name, number in view.event_numbers(store).items()}
    at = found["event"]["at"]
    title = f"After event {names.get(seq, seq)} (number {seq}{f', {at}' if at else ''})"
    lines = [title, f"Seen as {actor}" if actor else "Seen by a reviewer: everything, private records too"]
    for name, rows in _parts(found):
        lines += ["", f"{name} ({len(rows)})", *[f"  {row}" for row in rows]]
    return "\n".join(lines)


def _parts(found: dict[str, Any]) -> list[tuple[str, list[str]]]:
    proposals = [p for p in found["proposals"] if p["status"] in {"proposed", "stale", "submitted"}]
    parts = [
        ("Documents", [_document(d) for d in found["documents"]]),
        (
            "Requests",
            [f"{r['request_id']} {r['actor_id']}: {r['status']}{_end(r)}" for r in found["requests"]],
        ),
        (
            "Conclusions of the research",
            [_research(r) for r in found["research"] if r["type"] == "conclusion"],
        ),
        ("Checked claims", [f"[{c['verdict']}, {c['status']}] {c['statement']}" for c in found["claims"]]),
        ("Agreed tasks", [_followup(f) for f in found["followups"]]),
        ("Memory", [f"[{m['status']}] {m['key']}: {_short(m['value'])}" for m in found["memory"]]),
        ("Open proposals", [f"[{p['status']}] {p['uid']}: {_short(p['fields'])}" for p in proposals]),
        (
            "Approvals",
            [f"{a['action_id']} by {a['approver']}: {_short(a['fields'])}" for a in found["approvals"]],
        ),
        *[(t.capitalize(), [f"{r['record_id']}: {_short(r['body'])}" for r in found[t]]) for t in EFFECTS],
    ]
    return [(name, rows) for name, rows in parts if rows]


EFFECTS = ("tasks", "calendar", "outbox")


def _document(row: dict[str, Any]) -> str:
    now = "" if row["current"] else ", replaced"
    return f"{row['doc_id']} {row['label']} ({row['kind']}, {row['visibility']}{now})"


def _end(row: dict[str, Any]) -> str:
    return f", {row['outcome']}" if row.get("outcome") else ""


def _research(row: dict[str, Any]) -> str:
    body = row["body"] if isinstance(row["body"], dict) else json.loads(row["body"])
    return f"[{row['status']}] {body.get('statement', row['item'])}"


def _followup(row: dict[str, Any]) -> str:
    return f"[{row['status']}] {row['title']}; owner {row['owner'] or 'open'}, date {row['due'] or 'open'}"


def _short(value: Any, most: int = 160) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= most else text[: most - 1] + "…"
