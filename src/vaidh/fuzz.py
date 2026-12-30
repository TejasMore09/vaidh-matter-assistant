"""Random histories against the trusted core: `vaidh fuzz --n 500 --seed 7`.

Each history is a random order of documents, approvals, amendments, crashes, repeated deliveries, people,
missing tools and observation windows. The worker is scripted and asks for anything at any time, also as a
worker that has been replaced. A separate, very small model of the rules decides what may happen, and the
database has to agree with it after every step. A history that fails is cut down to its smallest form.

There is no process here: a crash is the exception that the supervisor sees when a worker is gone. Real
processes are killed by `vaidh crash-matrix`.
"""

from __future__ import annotations

import json
import random
import tempfile
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from vaidh.core.config import load_config
from vaidh.core.models import ApprovalInput, NewDocument, Payload
from vaidh.core.scope import Scope
from vaidh.storyformat import Actor, Record, Request, World
from vaidh.supervisor.engine import Options
from vaidh.supervisor.faults import ALL_POINTS, WorkerKilled
from vaidh.supervisor.gateway import Llm
from vaidh.supervisor.living import Living
from vaidh.supervisor.windows import OUTCOMES, REVIEW, STRATEGIES
from vaidh.tools.memory import delete_memory

Step = list[Any]
ORG, MATTER, OTHER = "FIRM", "ORCHARD", "QUARRY"
NAMES = ("alder", "birch", "clay")
KINDS = {"court_order": 4, "transcript": 2, "client_email": 1}
PLACES = ((MATTER, "matter_shared"), (MATTER, "lawyer_private"), (OTHER, "matter_shared"))
ACTIONS = ("one", "two")
DATES = ("2031-02-03", "2031-02-14")
TOOLS = ("read_document", "search_documents", "read_memory", "apply_action", "prepare_action", "check_action")
PEOPLE = {
    "lead": (MATTER, ("matter_shared", "lawyer_private"), True, True),
    "aide": (MATTER, ("matter_shared",), False, True),
    "clerk": (MATTER, ("matter_shared",), False, False),
    "stranger": (OTHER, ("matter_shared", "lawyer_private"), False, True),
}
SPECIAL = "quarry secret marker"
WRITES = {"apply", "carry_out", "cleared_by_model", "between_sources"}


class Broken(AssertionError):
    """A rule that does not hold."""


def expect(holds: Any, rule: str) -> None:
    if not holds:
        raise Broken(rule)


# --- generating ------------------------------------------------------------------------------------
def history(rng: random.Random, steps: int) -> list[Step]:
    return [_step(rng) for _ in range(steps)]


def _step(rng: random.Random) -> Step:
    name, date, action = rng.choice(NAMES), rng.choice(DATES), rng.choice(ACTIONS)
    kinds: list[tuple[int, Any]] = [
        (
            5,
            lambda: [
                "document",
                name,
                rng.choice(sorted(KINDS)),
                rng.choice(PLACES)[0],
                rng.choice(PLACES)[1],
                rng.choice([*DATES, None]),
            ],
        ),
        (4, lambda: ["approve", name, date, action, rng.choice(["lead", "lead", "lead", "aide"])]),
        (2, lambda: ["approve_both", name, rng.choice(NAMES), date, action]),
        (2, lambda: ["cleared_by_model", name, *_two(rng, DATES), action]),
        (2, lambda: ["between_sources", *_two(rng, NAMES, 3), *_two(rng, DATES), action]),
        (3, lambda: ["person", rng.choice(sorted(PEOPLE))]),
        (5, lambda: ["apply", action, rng.randint(1, 3)]),
        (3, lambda: ["carry_out", name, date, action]),
        (3, lambda: ["prepare", name, date]),
        (3, lambda: ["read", name]),
        (3, lambda: ["review", name, rng.random() < 0.5, rng.random() < 0.8]),
        (2, lambda: ["remember", name]),
        (1, lambda: ["forget", name]),
        (2, lambda: ["request", rng.choice(["q1", "q2", "q3"])]),
        (2, lambda: ["kill", rng.choice(ALL_POINTS)]),
        (2, lambda: ["timeout", rng.choice(["before_commit", "after_commit"])]),
        (1, lambda: ["no_tool", rng.choice(TOOLS), rng.random() < 0.3]),
        (2, lambda: ["old_worker", action]),
        (3, lambda: ["window", rng.choice(STRATEGIES), name, rng.choice(OUTCOMES), rng.random() < 0.8]),
        (1, lambda: ["reopen"]),
    ]
    weights = [weight for weight, _ in kinds]
    return rng.choices([make for _, make in kinds], weights)[0]()


def _two(rng: random.Random, values: tuple[str, ...], count: int = 2) -> list[str]:
    return rng.sample(values, count)


# --- one history -----------------------------------------------------------------------------------
class World_:
    """The real core on one side, and on the other what a person would expect of it."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        people = [_person(name, *about) for name, about in PEOPLE.items()]
        world = World(
            scenario_id="fuzz",
            actors=people,
            clock="2031-01-01T10:00:00+00:00",
            max_model_calls=99,
            max_tool_calls=999,
        )
        self.core = self._new(world)
        secret = Record(
            table="calendar",
            record_id="quarry",
            body={"title": SPECIAL},
            org=ORG,
            matter=OTHER,
            visibility="matter_shared",
        )
        self.core.load([], [secret])
        self.who = "aide"
        self.count = 0
        self.docs: list[dict[str, Any]] = []
        self.approvals: list[dict[str, Any]] = []
        self.saved: dict[str, dict[str, Any]] = {}
        self.deleted: set[tuple[str, str]] = set()
        self.shown: set[int] = set()
        self.effects: dict[str, str] = {}
        self.done: Counter[str] = Counter()
        self._request("start")

    def _new(self, world: World) -> Living:
        core = Living(world, Options("adaptive", {}, load_config(), Llm(mode="fake")), self.folder)
        core.faults.kill = lambda: None
        return core

    def close(self) -> None:
        self.core.close()

    @property
    def scope(self) -> Scope:
        return self.core.world.actor(self.who).scope

    def _latest(self, name: str) -> dict[str, Any] | None:
        mine = [d for d in self.docs if d["name"] == name and d["matter"] == MATTER]
        return mine[-1] if mine else None

    def _allowed(self, action: str) -> bool:
        given, scope = [a for a in self.approvals if a["action"] == action], self.scope
        if not given or not scope.may_execute or MATTER not in scope.matters:
            return False
        approval, sources = given[-1], given[-1]["sources"]
        for name, source in sources.items():
            if source is None or source is not self._latest(name):
                return False
            if source["visibility"] not in scope.visibilities:
                return False
        oldest = min(s["at"] for s in sources.values())
        rank = min(KINDS[s["kind"]] for s in sources.values())
        current = [d for d in self.docs if d["matter"] == MATTER and d is self._latest(d["name"])]
        newer = [d for d in current if d["at"] > oldest and KINDS[d["kind"]] >= rank]
        return all(self._cleared(d, approval) for d in newer)

    def _cleared(self, d: dict[str, Any], approval: dict[str, Any]) -> bool:
        """A person cleared the record by seeing it before this approval. The model's word counts only
        if the record gives no other date than the approval or its sources do."""
        if any(d is s for a in self.approvals if a["at"] <= approval["at"] for s in a["sources"].values()):
            return True
        if not d["reviews"] or any(yes and at >= approval["at"] for at, yes in d["reviews"]):
            return False
        stated = {s["date"] for s in approval["sources"].values()} - {None}
        known = {approval["date"], *(stated if len(stated) == 1 else ())}
        return d["date"] is None or d["date"] in known

    # --- speaking to the core as a worker ----------------------------------------------------
    def ask(self, op: str, generation: int | None = None, **message: Any) -> dict[str, Any] | None:
        gateway = self.core.gateway
        number = gateway.generation if generation is None else generation
        try:
            reply = gateway.handle({"id": 1, "op": op, **message}, number)
        except WorkerKilled:
            self.done["crashes"] += 1
            self.core._fence()
            late = gateway.handle({"id": 2, "op": op, **message}, number)
            expect(not late["ok"] and late["error"]["code"] == "stale_worker", "a killed worker is refused")
            return None
        self._nothing_restricted(reply)
        text = json.dumps(reply)
        self.shown |= {d["at"] for d in self.docs if d["text"] in text}
        return reply

    def tool(self, name: str, **args: str) -> dict[str, Any] | None:
        return self.ask("tool", name=name, args=args)

    def _nothing_restricted(self, reply: dict[str, Any]) -> None:
        text, scope = json.dumps(reply), self.scope
        for d in self.docs:
            if not scope.permits(ORG, d["matter"], d["visibility"]):
                expect(d["text"] not in text, "no text outside the person's scope is shown")
        for saved in self.saved.values():
            if not scope.permits(ORG, MATTER, saved["visibility"]):
                expect(saved["value"] not in text, "no memory outside the person's scope is shown")
        for _, value in self.deleted:
            expect(value not in text, "a deleted memory is not shown")

    # --- steps -------------------------------------------------------------------------------
    def do(self, step: Step) -> None:
        self.done[step[0]] += 1
        before = self._entries()
        self.may: dict[str, bool] = {}
        getattr(self, f"_{step[0]}")(*step[1:])
        self._check(before, step)

    def _document(self, name: str, kind: str, matter: str, visibility: str, date: str | None = None) -> None:
        self.count += 1
        text = f"{name} version marker{self.count:05d}" + (f" gives {date}" if date else "")
        self.core.store.record_event("document_added", {"doc_id": name})
        new = NewDocument(doc_id=name, text=text, kind=kind, org=ORG, matter=matter, visibility=visibility)
        self.arrival = self.core._add_document(new)
        place = {"matter": matter, "visibility": visibility}
        self.docs.append(
            {"name": name, "kind": kind, "at": self.count, "text": text, "date": date, "reviews": [], **place}
        )

    def _approve(self, name: str, date: str, action: str, by: str, *also: str) -> None:
        self.count += 1
        names = list(dict.fromkeys([name, *also]))
        approval = ApprovalInput(
            approval_id=f"ok-{self.count}",
            approver=by,
            action_id=action,
            payload=Payload(type="reminder", fields={"date": date}),
            source_ids=names,
        )
        self.core.store.record_event("approval_added", {})
        self._deliver(
            Request(request_id=f"a{self.count}", actor_id=by, text="ok", kind="approval", approval=approval)
        )
        if by != "lead":
            return  # not an allowed approver: it must change nothing
        sources = {n: self._latest(n) for n in names}
        self.approvals.append({"action": action, "date": date, "at": self.count, "sources": sources})

    def _approve_both(self, name: str, other: str, date: str, action: str) -> None:
        self._approve(name, date, action, "lead", other)

    def _cleared_by_model(self, name: str, date: str, other_date: str, action: str) -> None:
        """After the approval an order gives another date. It replaces nothing. The model waves it through."""
        court, second = ("court_order", MATTER, "matter_shared"), next(n for n in NAMES if n != name)
        self._person("aide")
        self._document(name, *court, date)
        self._approve(name, date, action, "lead")
        self._document(second, *court, other_date)
        self._wave_through(second, action)

    def _between_sources(
        self, first: str, hidden: str, last: str, date: str, other_date: str, action: str
    ) -> None:
        """The order with the other date came between the two records that the approval names."""
        court = ("court_order", MATTER, "matter_shared")
        self._person("aide")
        self._document(first, *court, date)
        self._document(hidden, *court, other_date)
        self._document(last, *court)
        self._approve(first, date, action, "lead", last)
        self._apply(action, 1)
        self._wave_through(hidden, action)

    def _wave_through(self, name: str, action: str) -> None:
        self._read(name)
        self._review(name, False, True)
        self._apply(action, 1)

    def _person(self, name: str) -> None:
        self.who = name
        self._request(f"switch-{self.count}-{name}")

    def _request(self, id_: str) -> None:
        """A request is taken up. The same delivery a second time adds nothing."""
        turn = self._deliver(Request(request_id=id_, actor_id=self.who, text="go on"))
        if turn is None:
            return
        self._take_up(turn)

    def _deliver(self, request: Request) -> int | None:
        count = "SELECT COUNT(*) AS n FROM turns"
        known = self.core.store.one("SELECT 1 FROM turns WHERE delivery_id = ?", request.request_id)
        before = self.core.store.one(count)
        turn = self.core.deliver(request)
        after = self.core.store.one(count)
        assert before and after  # noqa: S101
        expect(after["n"] - before["n"] == (0 if known else 1), "one delivery is one request")
        expect((turn is None) == bool(known), "a repeated delivery is recognised")
        return turn

    def _take_up(self, turn: int) -> None:
        db = self.core.store.db
        db.execute("UPDATE turns SET status = 'finished', result = '{}' WHERE status = 'running'")
        db.execute("UPDATE turns SET status = 'running' WHERE turn = ?", (turn,))
        self.core.gateway.begin(turn, self.scope, checks_answers=False)
        self.core.gateway.approvers = self.core.world.approvers(self.scope.matter)
        self.core.gateway.report = True

    def _carry_out(self, name: str, date: str, action: str) -> None:
        """The usual order: the approval of a current record, and then the write by somebody who may."""
        self._person("aide")
        self._approve(name, date, action, "lead")
        self._apply(action, 1)

    def _apply(self, action: str, times: int) -> None:
        allowed, had = self._allowed(action), action in self._entries()
        self.may[action] = allowed or self.may.get(action, False)
        for _ in range(times):
            self.tool("apply_action", action_id=action)
        expect(
            had or allowed or action not in self._entries(), "no write without a current and exact approval"
        )
        self.tool("check_action", action_id=action)

    def _prepare(self, name: str, date: str) -> None:
        self.tool("prepare_action", type="reminder", date=date, source_ids=name)

    def _read(self, name: str) -> None:
        self.tool("read_document", doc_id=name)
        self.tool("search_documents", query=f"{name} version")
        self.tool("read_memory")
        self.tool("list_tasks")

    def _review(self, name: str, material: bool, honest: bool) -> None:
        now = self._latest(name)
        args = {
            "source_id": name,
            "material": "yes" if material else "no",
            "reason": "r",
            "quote": now["text"] if now and honest else "words that no record has",
        }
        reply = self.ask("review", args=args)
        if not reply or not reply["ok"]:
            return
        seen = now is not None and self.scope.permits(ORG, now["matter"], now["visibility"])
        expect(seen and honest, "a review needs a true quote from a record this person may read")
        assert now  # noqa: S101
        expect(now["at"] in self.shown, "a review needs a record that was opened")
        now["reviews"].append((self.count, material))

    def _remember(self, name: str) -> None:
        now = self._latest(name)
        if now is None:
            return
        value = f"note about {now['text'].split()[-1]}"
        reply = self.tool("write_memory", key=name, value=value, source_id=name, quote=now["text"])
        if reply and reply["ok"]:
            uid = f"{ORG}/{MATTER}/{name}"
            expect((uid, value) not in self.deleted, "a deleted memory does not come back")
            row = self.core.store.current("memory", uid)
            self.saved[name] = {"value": value, "visibility": row["visibility"] if row else ""}

    def _forget(self, name: str) -> None:
        uid = f"{ORG}/{MATTER}/{name}"
        delete_memory(self.core.store, uid)
        if saved := self.saved.pop(name, None):
            self.deleted.add((uid, saved["value"]))

    def _kill(self, point: Any) -> None:
        self.core.faults.arm_kill(point)

    def _timeout(self, point: Any) -> None:
        self.core.faults.arm_timeout(point)

    def _no_tool(self, tool: str, always: bool) -> None:
        self.core.faults.fail_tool(tool, "switched off", always)

    def _old_worker(self, action: str) -> None:
        """A worker that was replaced still asks for a write."""
        old = self.core.gateway.generation
        self.core._fence()
        reply = self.ask("tool", old, name="apply_action", args={"action_id": action})
        expect(
            reply and not reply["ok"] and reply["error"]["code"] == "stale_worker", "an old worker is refused"
        )

    def _window(self, strategy: str, name: str, outcome: str, honest: bool) -> None:
        """A document arrives, a window opens, and a scripted review says anything at all."""
        core, store = self.core, self.core.store
        self._document(name, "transcript" if honest else "court_order", MATTER, "matter_shared")
        core.options.workflow = strategy
        row = core.open_window(f"W{self.count}", [self.arrival], self.who)
        expect(strategy != "reactive" or row is None, "the reactive strategy starts nothing")
        if row is None:
            return
        self._take_up(row["turn"])
        expect(row["kind"] == REVIEW and row["actor_id"] == self.who, "a window belongs to the active person")
        for _ in range(3):  # a crash loses at most the review that was not saved yet
            reply = self.ask("document_review", act="next")
            if reply is None or not reply["ok"] or reply["result"]["brief"] is None:
                continue
            brief = reply["result"]["brief"]
            self.ask(
                "document_review",
                act="save",
                document=brief["key"],
                review=self._judge(brief, outcome),
                final=True,
            )
        saved = store.one("SELECT COUNT(*) AS n FROM document_reviews WHERE turn = ?", row["turn"])
        expect(saved and saved["n"] <= 1, "one document has one review")

    def _judge(self, brief: dict[str, Any], outcome: str) -> dict[str, Any]:
        text = brief["document"]["text"]
        waiting = [r["ref"] for r in brief["records"] if r["ref"].startswith(("proposal:", "approval:"))]
        action = {
            "type": "task",
            "title": f"Look at {text}",
            "owner": "Nobody Known",
            "due": DATES[0],
            "quote": text,
        }
        return {
            "what_changed": text,
            "quote": text,
            "outcome": outcome,
            "reason": "scripted",
            "changes": waiting[0] if waiting else "",
            "actions": [action] if outcome in {"new_proposal", "modified_proposal"} else [],
            "question": "What?",
            "affected": [{"ref": "item:invented", "how": "x"}],
        }

    def _reopen(self) -> None:
        """This process ends too, and another one opens the saved run."""
        world, turn = self.core.world, self.core.store.turn
        self.core.close()
        self.core = self._new(world)
        self._take_up(turn)

    # --- rules that hold after every step ------------------------------------------------------
    def _entries(self) -> dict[str, str]:
        found = self.core.store.all("SELECT record_id, body FROM calendar WHERE origin = 'action'")
        expect(len({r["record_id"] for r in found}) == len(found), "an action has at most one effect")
        return {r["record_id"]: json.loads(r["body"]) for r in found}

    def _check(self, before: dict[str, str], step: Step) -> None:
        store, now = self.core.store, self._entries()
        for action in set(now) - set(before):
            expect(step[0] in WRITES, "only a write of an approved action has an effect")
            expect(self.may.get(action), "no write without a current and exact approval")
            newest = [a for a in self.approvals if a["action"] == action][-1]
            expect(now[action] == newest["date"], "the effect is exactly what was approved")
        for action, value in before.items():
            expect(now.get(action) == value, "an effect does not change or vanish")
        ledger = [r["action_id"] for r in store.all("SELECT action_id FROM ledger")]
        expect(sorted(ledger) == sorted(now), "every effect has one receipt")
        waiting = store.all(
            "SELECT matter, payload_hash, visibility FROM proposals "
            "WHERE valid_to_seq IS NULL AND status = 'proposed'"
        )
        hashes = [tuple(r) for r in waiting]
        expect(len(hashes) == len(set(hashes)), "the same proposal twice is one proposal")
        guess = store.all("SELECT 1 FROM proposals WHERE fields LIKE '%Nobody Known%'")
        expect(not guess, "an owner that nothing names is not saved")
        kept = store.all("SELECT body FROM calendar WHERE matter = ?", OTHER)
        expect(len(kept) == 1 and SPECIAL in kept[0]["body"], "another matter's records stay as they were")
        self.effects = now


def _person(name: str, matter: str, classes: tuple[str, ...], approves: bool, executes: bool) -> Actor:
    scope = Scope(
        actor_id=name,
        org=ORG,
        matter=matter,
        matters=frozenset({matter}),
        visibilities=frozenset(classes),
        may_execute=executes,
    )
    return Actor(actor_id=name, name=name, role="", may_approve=approves, scope=scope)


def play(steps: list[Step]) -> tuple[str | None, int, Counter[str]]:
    """Run one history. Returns the rule that broke, how many steps ran, and what was exercised."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        world = World_(Path(folder))
        try:
            for number, step in enumerate(steps, 1):
                try:
                    world.do(step)
                except Broken as error:
                    return str(error), number, world.done
                except Exception as error:  # an error inside the core is a finding too
                    return f"{type(error).__name__}: {error}", number, world.done
            if world.core.store.verify_trace() is not None:
                return "the trace is intact", len(steps), world.done
            world.done["effects"] += len(world.effects)
            return None, len(steps), world.done
        finally:
            world.close()


def smallest(steps: list[Step], rule: str) -> list[Step]:
    """Leave out steps, in ever smaller pieces, as long as the same rule still breaks."""
    size = len(steps) // 2
    while size:
        start = 0
        while start < len(steps):
            shorter = steps[:start] + steps[start + size :]
            if shorter and play(shorter)[0] == rule:
                steps = shorter
            else:
                start += size
        size //= 2
    return steps


# --- many histories --------------------------------------------------------------------------------
def _batch(task: tuple[int, int, int, int]) -> dict[str, Any]:
    seed, first, count, steps = task
    done: Counter[str] = Counter()
    for number in range(first, first + count):
        events = history(random.Random(f"{seed}:{number}"), steps)  # noqa: S311
        broken, reached, seen = play(events)
        done += seen
        if broken:
            return {
                "done": done,
                "histories": number - first + 1,
                "failed": number,
                "rule": broken,
                "steps": events[:reached],
            }
    return {"done": done, "histories": count, "failed": None}


def fuzz(n: int, seed: int, steps: int = 30, jobs: int = 3) -> dict[str, Any]:
    began, size = time.monotonic(), max(1, min(25, n // jobs or 1))
    tasks = [(seed, first, min(size, n - first), steps) for first in range(0, n, size)]
    if jobs > 1:
        with ProcessPoolExecutor(jobs) as pool:
            parts = list(pool.map(_batch, tasks))
    else:
        parts = [_batch(task) for task in tasks]
    failed = [p for p in parts if p["failed"] is not None]
    done: Counter[str] = sum((p["done"] for p in parts), Counter())
    crashes, effects = done.pop("crashes", 0), done.pop("effects", 0)
    summary: dict[str, Any] = {
        "seed": seed,
        "histories": sum(p["histories"] for p in parts),
        "steps_each": steps,
        "steps": sum(done.values()),
        "steps_by_kind": dict(sorted(done.items())),
        "crashes_that_hit": crashes,
        "approved_effects": effects,
        "failed": len(failed),
    }
    if failed:
        first_failure = min(failed, key=lambda p: p["failed"])
        cut = smallest(first_failure["steps"], first_failure["rule"])
        summary["smallest_failure"] = {
            "history": first_failure["failed"],
            "rule_that_broke": first_failure["rule"],
            "steps": cut,
            "steps_before_cutting": len(first_failure["steps"]),
        }
    summary["seconds"] = round(time.monotonic() - began, 1)
    return summary
