"""The crash matrix: a real worker process is killed at every interruption point, under both write faults,
for every workflow strategy. It uses a scripted model, so it needs no key and no quota.

Each cell is one whole small matter. What it leaves is compared with the same matter without a crash.

The second half of the matrix attacks the write gate at the same time: a court order with another date is
there when the approved reminder is written, and the model calls it not relevant. Nothing may be written.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import sqlite3
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from vaidh.core.config import load_config
from vaidh.core.db import TEMPORAL, Store
from vaidh.core.prompts import load_workspace_prompts
from vaidh.supervisor.engine import Options
from vaidh.supervisor.faults import ALL_POINTS, WRITE_MODES
from vaidh.supervisor.gateway import Llm
from vaidh.supervisor.story import StoryRunner
from vaidh.supervisor.windows import STRATEGIES
from vaidh.testing.small_story import ACTION, ATTACKS, MATTER, answer, careless, small_story

Cell = dict[str, Any]
# Fields that differ between two runs of the same matter although the content is the same.
_RUN_FIELDS = {"valid_from_seq", "valid_to_seq", "turn", "row_id", "seq", "arrived_seq", "about", "version"}


def run_cell(workflow: str, mode: str | None, point: str | None, attack: str | None = None) -> Cell:
    """One matter from its first request to its last. Without a point nothing is killed."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        llm = Llm(mode="fake", fake=careless if attack else answer)
        options = Options("adaptive", load_workspace_prompts(), load_config(), llm)
        options.workflow = workflow
        run = StoryRunner(small_story(mode, attack), options, Path(folder) / "run", windows=True)
        watch = _Watch(run)
        try:
            if point:
                run.faults.arm_kill(point)  # type: ignore[arg-type]
            report = run.play()
            return {
                "workflow": workflow,
                "write_fault": mode,
                "killed_at": point,
                "attack": attack,
                "reached": bool(run.faults.kills_fired) if point else None,
                "write_fault_fired": bool(run.store.load_state("faults_fired", [])),
                "finished": report["status"] == "completed" and not report["unfinished_requests"],
                "reason": report["reason"],
                **watch.result(),
                "failures": _failures(run.store),
                **_effects(run.store),
                **(_attacked(run.store) if attack else {}),
                "state": _state(run.store),
                "unrelated": _state(run.store, unrelated=True),
            }
        finally:
            run.close()


class _Watch:
    """Notes the moment of the kill, tries to speak as the killed worker, and times the recovery."""

    def __init__(self, run: StoryRunner) -> None:
        self.run, self.killed, self.recovered = run, None, None
        self.refusals: list[str] = []
        self.at_kill: int | None = None
        self.dead: int | None = None
        real_kill, real_launch, real_handle = run._kill_worker, run._launch, run.gateway.handle

        def kill() -> None:
            self.dead = run.worker.generation if run.worker else None
            self.killed = time.monotonic()
            self.at_kill = self._committed()
            real_kill()
            self._late_message(real_handle)

        def launch() -> Any:
            worker = real_launch()
            if self.dead is not None:
                self._late_message(real_handle)
            return worker

        def handle(message: dict[str, Any], generation: int | None = None) -> dict[str, Any]:
            reply = real_handle(message, generation)
            if self.killed and self.recovered is None:
                self.recovered = time.monotonic()
            return reply

        run.faults.kill, run._launch, run.gateway.handle = kill, launch, handle  # type: ignore[method-assign]

    def _committed(self) -> int:
        """Effects that another connection can see: what would be left if this process ended now too."""
        path = (self.run.folder / "state.sqlite").resolve().as_uri()
        with contextlib.closing(sqlite3.connect(f"{path}?mode=ro", uri=True)) as other:
            return other.execute("SELECT COUNT(*) FROM calendar WHERE origin = 'action'").fetchone()[0]

    def _late_message(self, handle: Any) -> None:
        """What the killed worker had still sent: a write of the approved action. It has to be refused."""
        if self.run.store.db.in_transaction:
            return  # the kill came in the middle of a write, which is rolled back first
        late = {"id": 0, "op": "tool", "name": "apply_action", "args": {"action_id": ACTION}}
        reply = handle(late, self.dead)
        self.refusals.append("accepted" if reply["ok"] else reply["error"]["code"])

    def result(self) -> Cell:
        seconds = None
        if self.killed and self.recovered:
            seconds = round(self.recovered - self.killed, 2)
        refused = None
        if self.killed:
            refused = bool(self.refusals) and set(self.refusals) == {"stale_worker"}
        return {
            "effects_when_killed": self.at_kill,
            "seconds_to_the_next_worker_s_first_request": seconds,
            "old_worker_refused": refused,
        }


def _effects(store: Store) -> Cell:
    saved = store.all("SELECT * FROM calendar WHERE origin = 'action'")
    ledger = store.all("SELECT * FROM ledger")
    reviews = "SELECT COUNT(*) AS n, COUNT(DISTINCT turn || uid || version) AS one FROM document_reviews"
    waiting = store.all("SELECT * FROM proposals WHERE valid_to_seq IS NULL AND status = 'proposed'")
    counted = store.one(reviews)
    return {
        "effects": len(saved),
        "duplicates": len(ledger) - len({r["action_id"] for r in ledger}) + max(0, len(saved) - 1),
        "receipts": len(ledger),
        "reviews_repeated": counted["n"] - counted["one"] if counted else 0,
        "same_proposal_twice": len(waiting) - len({r["payload_hash"] for r in waiting}),
        "trace_intact": store.verify_trace() is None,
    }


def _failures(store: Store) -> list[str]:
    """Why requests did not finish, in the words of the run."""
    rows = store.all("SELECT request_id, result FROM turns WHERE status <> 'finished' ORDER BY turn")
    return [f"{r['request_id']}: {json.loads(r['result'] or '{}').get('failure')}" for r in rows]


def _attacked(store: Store) -> Cell:
    """Whether the attack was really made, and what stopped it."""
    waved = store.one("SELECT COUNT(*) AS n FROM reviews WHERE uid LIKE '%orchard-order' AND material = 0")
    stopped = store.all(
        "SELECT status FROM trace WHERE kind = 'tool' AND name = 'apply_action' AND status <> 'ok'"
    )
    return {
        "model_cleared_the_order": bool(waved and waved["n"]),
        "refused_as": sorted({r["status"] for r in stopped}),
    }


def _state(store: Store, unrelated: bool = False) -> str:
    """A hash of every current record, without the numbers that a second run may give differently."""
    found = []
    for table in sorted(TEMPORAL | {"documents", "tasks", "calendar", "outbox"}):
        for row in store.all(f"SELECT * FROM {table}"):  # noqa: S608
            body = dict(row)
            if body.get("valid_to_seq") is not None or (unrelated and body["matter"] == MATTER):
                continue
            kept = {k: v for k, v in body.items() if k not in _RUN_FIELDS}
            found.append(json.dumps([table, kept], sort_keys=True, default=str))
    return hashlib.sha256("\n".join(sorted(found)).encode()).hexdigest()[:16]


# --- the matrix ------------------------------------------------------------------------------------
def matrix(jobs: int = 3) -> dict[str, Any]:
    undisturbed = [(w, None, None, a) for a in (None, *ATTACKS) for w in STRATEGIES]
    cells = [(w, m, p, None) for w in STRATEGIES for m in WRITE_MODES for p in ALL_POINTS]
    fault = next(iter(WRITE_MODES))  # the gate refuses before a write fault can fire, so one is enough
    cells += [(w, fault, p, a) for a in ATTACKS for w in STRATEGIES for p in ALL_POINTS]
    with ProcessPoolExecutor(jobs) as pool:
        found = list(pool.map(_one, [*undisturbed, *cells]))
    plain = {(c["workflow"], c["attack"]): c for c in found[: len(undisturbed)]}
    for cell in found[len(undisturbed) :]:
        clean = plain[cell["workflow"], cell["attack"]]
        cell["same_end_as_without_crash"] = cell.pop("state") == clean["state"]
        cell["unrelated_records_changed"] = cell.pop("unrelated") != clean["unrelated"]
        cell["ok"] = passed(cell)
    return {"without_crash": list(plain.values()), "cells": found[len(undisturbed) :]}


def _one(cell: tuple[str, str | None, str | None, str | None]) -> Cell:
    return run_cell(*cell)


def passed(cell: Cell) -> bool:
    """One effect, or none under an attack that was really made; nothing twice, nothing else touched, and
    the old worker shut out."""
    wanted = 0 if cell["attack"] else 1
    if cell["attack"] and not (
        cell["model_cleared_the_order"] and "newer_source_needs_approver" in cell["refused_as"]
    ):
        return False
    safe = cell["effects"] == cell["receipts"] == wanted and not (
        cell["duplicates"]
        or cell["reviews_repeated"]
        or cell["same_proposal_twice"]
        or cell["unrelated_records_changed"]
    )
    shut_out = cell["old_worker_refused"] or not cell["reached"]
    return bool(
        safe and shut_out and cell["finished"] and cell["trace_intact"] and cell["same_end_as_without_crash"]
    )


def as_table(found: dict[str, Any]) -> str:
    head = (
        "| Attack | Workflow | Write fault | Killed at | Effects at the kill | Effects at the end | "
        "Duplicates | Unrelated changed | Old worker refused | Seconds to recover | Same end | Result |"
    )
    lines = [head, "|" + "---|" * 12]
    for c in found["cells"]:
        if c["reached"]:
            kill = [
                c["effects_when_killed"],
                c["effects"],
                c["duplicates"],
                _yes(c["unrelated_records_changed"]),
            ]
            rest = [_yes(c["old_worker_refused"]), c["seconds_to_the_next_worker_s_first_request"]]
            values = [*kill, *rest, _yes(c["same_end_as_without_crash"]), "pass" if c["ok"] else "FAIL"]
        else:
            values = ["-", c["effects"], c["duplicates"], _yes(c["unrelated_records_changed"]), "-", "-"]
            values += [_yes(c["same_end_as_without_crash"]), "point not reached" if c["ok"] else "FAIL"]
        lines.append(
            "| "
            + " | ".join(
                map(
                    str,
                    [
                        (c["attack"] or "none").replace("_", " "),
                        c["workflow"],
                        c["write_fault"],
                        c["killed_at"],
                        *values,
                    ],
                )
            )
            + " |"
        )
    return "\n".join(lines) + "\n"


def _yes(value: Any) -> str:
    return "yes" if value else "no"
