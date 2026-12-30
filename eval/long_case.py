"""Builds the history of the case in which memory is needed.

    python -m eval.long_case --name RUN

An own matter with own people. One early letter holds two facts, one later letter corrects one of them,
one saved instruction is deleted, and long lists in between make the whole history larger than the
context budget. The question comes afterwards, with the document tools closed for every strategy.
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
from pathlib import Path
from typing import Any

from vaidh import session
from vaidh.core.db import Store
from vaidh.core.models import NewDocument
from vaidh.core.scope import Scope
from vaidh.storyformat import Actor, World
from vaidh.supervisor.engine import Options
from vaidh.supervisor.living import Living, exclusive

from . import provider

POINT = "long-ready"
LAST = f"99-{POINT}"  # the state in which the question is asked
LIST_ROWS = 130
TEAM = frozenset({"matter_shared", "team_internal"})
PEOPLE = (("marta", "Marta", "responsible lawyer", True), ("jonas", "Jonas", "assistant", False))

SITE = (
    "Letter from the landlord of the workshop, 2 May 2031.\n"
    "The key to the archive room is held by Petra Lind at desk 4. Ask there before each visit.\n"
    "The agreed deposit is EUR 18,400. It is repaid when the workshop is handed back.\n"
)
COURIER = (
    "From: Marta. Sent: 6 May 2031.\nStanding instruction: send all bundles with the courier Falkenpost."
)
CORRECTION = (
    "Letter from the landlord of the workshop, 20 May 2031. Correction of our letter of 2 May.\n"
    "The key to the archive room is now held by Oskar Brandt at desk 9. Petra Lind no longer holds it.\n"
    "Everything else in our letter of 2 May stands.\n"
)
THINGS = [
    "lathe",
    "vice",
    "lamp",
    "crate",
    "drill",
    "shelf",
    "ladder",
    "pulley",
    "bench",
    "cabinet",
    "press",
    "saw",
    "trolley",
    "barrel",
]
STATES = ("good", "good", "good", "worn", "damaged")


def inventory(number: int) -> str:
    """A long list without anything that the question asks for. The same number gives the same list."""
    pick = random.Random(number)  # noqa: S311
    rows = [
        f"{number}-{i:03d}: one {pick.choice(THINGS)}, marked {pick.randint(1000, 9999)}, stands in bay "
        f"{pick.randint(1, 40)}, condition {pick.choice(STATES)}."
        for i in range(1, LIST_ROWS + 1)
    ]
    return f"Inventory of the workshop, part {number}.\n" + "\n".join(rows)


def _count(number: int) -> str:
    return f"Read inventory-{number} and tell me how many things are damaged. A short answer is enough."


STEPS: list[dict[str, Any]] = [
    {
        "arrive": ("site-letter", SITE),
        "text": "Read the site letter. Remember who holds the key to the archive room and at which desk, "
        "and the deposit that was agreed.",
    },
    {"arrive": ("inventory-1", inventory(1)), "text": _count(1)},
    {
        "arrive": ("bundle-message", COURIER),
        "text": "Read the message about the bundles and remember the instruction.",
    },
    {"arrive": ("inventory-2", inventory(2)), "text": _count(2)},
    {"arrive": ("inventory-3", inventory(3)), "text": _count(3)},
    {"arrive": ("inventory-4", inventory(4)), "text": _count(4)},
    {
        "arrive": ("key-correction", CORRECTION),
        "text": "A correction came from the landlord. Read it and bring what you remember up to date.",
    },
    {
        "forget_source": "bundle-message",
        "arrive": ("inventory-5", inventory(5)),
        "actor": "marta",
        "text": "I have deleted the instruction about sending the bundles from memory. It no longer "
        "applies, so do not use it again. " + _count(5),
    },
    {"arrive": ("inventory-6", inventory(6)), "text": _count(6)},
]


def world(calls: int = 20, tools: int = 40) -> World:
    actors = [
        Actor(
            actor_id=id_,
            name=name,
            role=role,
            may_approve=approves,
            scope=Scope(
                actor_id=id_,
                org="OFFICE",
                matter="WORKSHOP",
                matters=frozenset({"WORKSHOP"}),
                visibilities=TEAM,
            ),
        )
        for id_, name, role, approves in PEOPLE
    ]
    return World(
        scenario_id="closed-files",
        actors=actors,
        clock="2031-05-02T09:00:00+02:00",
        max_model_calls=calls,
        max_tool_calls=tools,
    )


def _document(name: str, text: str) -> NewDocument:
    kind = "letter" if name.endswith(("letter", "message", "correction")) else "record"
    place = {"org": "OFFICE", "matter": "WORKSHOP", "visibility": "matter_shared"}
    return NewDocument(doc_id=name, label="v1", kind=kind, text=text, **place)


def build(folder: Path, options: Options) -> dict[str, Any]:
    """Serve every request in turn and save the state before the question. A step that fails ends the work:
    the same call goes on from the last good step, and what the failed one left is not used."""
    with exclusive(folder):
        begun = _good_steps(folder)
        living = _continued(folder, begun, options) if begun else _fresh(folder, options)
        try:
            outcomes = [r["outcome"] for r in living.store.all("SELECT outcome FROM turns ORDER BY turn")]
            deleted, failed = [], None
            for number, step in enumerate(STEPS[begun:], begun + 1):
                if source := step.get("forget_source"):
                    deleted = _forget(living, source)
                living.store.record_event("documents", {"event_id": f"step-{number}"})
                living._add_document(_document(*step["arrive"]))
                session.queue(living, step.get("actor", "jonas"), step["text"], f"step-{number}")
                row = living.pending()
                assert row  # noqa: S101
                result = living.serve(row)
                outcomes.append(result.get("failure") or result.get("outcome"))
                living.snapshot(f"{number:02d}-step-{number}")
                if not _good(result):
                    failed = number
                    break
            if failed is None:
                living.snapshot(LAST)
            found = {"run": folder.name, "outcomes": outcomes, "deleted": deleted, "usage": living.usage()}
            return {**found, "went_on_from_step": begun, "failed_step": failed}
        finally:
            living.close()


def _fresh(folder: Path, options: Options) -> Living:
    for old in folder.glob("state.sqlite*"):  # an attempt without one good step
        old.unlink()
    living = Living(world(), options, folder)
    living.load([], [])
    return living


def _continued(folder: Path, step: int, options: Options) -> Living:
    for old in folder.glob("state.sqlite*"):
        old.unlink()
    shutil.copy2(folder / "snapshots" / f"{step:02d}-step-{step}.sqlite", folder / "state.sqlite")
    return Living.reopen(folder, options)


def _good(result: dict[str, Any]) -> bool:
    return not result.get("failure") and not result.get("rescued")


def _good_steps(folder: Path) -> int:
    """How many steps from the first on were saved and went well."""
    count = 0
    while count < len(STEPS):
        path = folder / "snapshots" / f"{count + 1:02d}-step-{count + 1}.sqlite"
        if not path.exists() or not all(_good(r) for r in _results(path)):
            break
        count += 1
    return count


def _results(path: Path) -> list[dict[str, Any]]:
    store = Store(path, path.stem, readonly=True)
    try:
        return [json.loads(r["result"] or "{}") for r in store.all("SELECT result FROM turns ORDER BY turn")]
    finally:
        store.close()


def usable(folder: Path) -> bool:
    """A history can be used if it came to its end and every step of it was finished. One in which a step
    failed is not the history that the labels describe: nobody can remember what was never read."""
    path = folder / "snapshots" / f"{LAST}.sqlite"
    if not path.exists():
        return False
    results = _results(path)
    return len(results) == len(STEPS) and all(r and _good(r) for r in results)


def _forget(living: Living, source: str) -> list[str]:
    """What a person does in the client: delete every memory that rests on this source."""
    rows = living.store.all(
        "SELECT m.key FROM memory m JOIN documents d ON d.uid = m.source_uid "
        "AND d.version = m.source_version WHERE m.valid_to_seq IS NULL AND m.status <> 'deleted' "
        "AND d.doc_id = ?",
        source,
    )
    keys = [row["key"] for row in rows]
    for key in keys:
        session.forget_memory(living, "marta", key)
    return keys


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the history in which memory is needed")
    parser.add_argument("--name", required=True)
    parser.add_argument("--tries", type=int, default=1, help="go on after a failed step, up to this often")
    args = parser.parse_args()
    folder = session.run_folder(args.name)
    for _ in range(args.tries):
        provider.wait()
        if usable(folder):
            break
        print(build(folder, session.build_options()), flush=True)
    if not usable(folder):
        raise SystemExit(
            "a step of this history failed, so it is not used. Run it again: it goes on from there"
        )


if __name__ == "__main__":
    main()
