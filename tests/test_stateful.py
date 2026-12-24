"""Random histories against the trusted core. The scripted worker asks for anything at any time.

A separate, very simple model of the rules decides what may happen. The database must agree with it.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from conftest import MATTER, ORG, approval, doc, scenario
from hypothesis import HealthCheck, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule

from vaidh.core.config import load_config
from vaidh.core.scope import VISIBILITY_ORDER, Scope
from vaidh.supervisor.faults import POINTS, Faults, WorkerKilled
from vaidh.supervisor.gateway import Llm
from vaidh.supervisor.run import Options, Supervisor
from vaidh.supervisor.workspace import turn_visibility
from vaidh.tools.memory import delete_memory

NAMES = ("alder", "birch", "clay")
DATES = ("2031-02-03", "2031-02-04")
ACTIONS = ("one", "two")
PLACES = ((ORG, MATTER, "matter_shared"), (ORG, MATTER, "lawyer_private"), (ORG, "OTHER", "matter_shared"))
RANK = {"court_order": 4, "transcript": 2, "client_email": 1}


def person(matters: set[str], classes: set[str], execute: bool) -> Scope:
    return Scope(
        actor_id="someone",
        org=ORG,
        matter=MATTER,
        matters=frozenset(matters),
        visibilities=frozenset(classes),
        may_execute=execute,
    )


ACTORS = (
    person({MATTER}, {"matter_shared", "lawyer_private"}, True),
    person({MATTER}, {"matter_shared"}, True),
    person({MATTER}, {"matter_shared"}, False),
    person({"OTHER"}, {"matter_shared", "lawyer_private"}, True),
)


class Core(RuleBasedStateMachine):
    @initialize()
    def begin(self) -> None:
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        options = Options("adaptive", {}, load_config(), Llm(mode="fake"))
        self.faults = Faults()
        self.s = Supervisor(scenario(), options, Path(self.folder.name), self.faults)
        self.faults.kill = lambda: None  # no process here: the exception is what a dead worker looks like
        self.s._load()
        self.count = 0
        # The simple model: every document ever added, in order, and every approval.
        self.docs: list[dict] = []
        self.approvals: list[dict] = []
        self.effects: dict[str, str] = {}
        self.saved_early: set[str] = set()
        # What was saved in memory, what was deleted, and which work was built from what.
        self.saved: dict[str, dict] = {}
        self.deleted: set[tuple[str, str]] = set()
        self.shown: set[tuple[str, int]] = set()

    def teardown(self) -> None:
        if hasattr(self, "s"):
            assert self.s.store.verify_trace() is None
            self.s.store.close()
            self.folder.cleanup()

    # --- the simple model of the rules --------------------------------------------------------
    def latest(self, name: str) -> dict | None:
        """Newest version of this ID in our matter."""
        ours = [d for d in self.docs if d["name"] == name and d["place"][1] == MATTER]
        return ours[-1] if ours else None

    def allowed(self, action: str, actor: Scope) -> bool:
        """May this action be written now? Only the newest approval for it counts."""
        given = [a for a in self.approvals if a["action"] == action]
        if not given or not actor.may_execute or MATTER not in actor.matters:
            return False
        newest = given[-1]
        source, now = newest["source"], self.latest(newest["name"])
        if source is None or source is not now or source["place"][2] not in actor.visibilities:
            return False
        ours = [d for d in self.docs if d["place"][1] == MATTER and d is self.latest(d["name"])]
        return not any(
            d["at"] > source["at"] and RANK[d["kind"]] >= RANK[source["kind"]] and not d["reviewed"]
            for d in ours
        )

    # --- things that happen -------------------------------------------------------------------
    @rule(name=st.sampled_from(NAMES), kind=st.sampled_from(sorted(RANK)), place=st.sampled_from(PLACES))
    def document_arrives(self, name: str, kind: str, place: tuple[str, str, str]) -> None:
        self.count += 1
        text = f"{name} version marker{self.count:05d}"
        self.s.store.record_event("document_added", {"doc_id": name})
        org, matter, visibility = place
        self.s._add_document(doc(name, text, kind, org=org, matter=matter, visibility=visibility))
        self.docs.append(
            {"name": name, "kind": kind, "place": place, "at": self.count, "text": text, "reviewed": False}
        )

    @rule(name=st.sampled_from(NAMES), date=st.sampled_from(DATES), action=st.sampled_from(ACTIONS))
    def approval_is_given(self, name: str, date: str, action: str) -> None:
        self.count += 1
        given = approval([name], {"date": date}, action, approval_id=f"ok-{self.count}")
        self.s.store.record_event("approval_added", {})
        self.s._approve(given)
        source = self.latest(name)
        if source:
            source["reviewed"] = True
        self.approvals.append({"action": action, "date": date, "name": name, "source": source})

    @rule(actor=st.sampled_from(ACTORS))
    def actor_changes(self, actor: Scope) -> None:
        self.s.gateway.scope = actor

    @rule(name=st.sampled_from(NAMES), material=st.booleans(), honest=st.booleans())
    def worker_reviews(self, name: str, material: bool, honest: bool) -> None:
        """A review counts only with a true quote from the current text that this person has opened."""
        actor, now = self.s.gateway.scope, self.latest(name)
        quote = now["text"] if now and honest else "words that no record has"
        args = {"source_id": name, "material": "yes" if material else "no", "reason": "r", "quote": quote}
        reply = self.s.gateway.handle({"id": 1, "op": "review", "args": args})
        self.check_no_restricted_text(reply)
        if not reply["ok"]:
            return
        assert now and honest and actor.permits(*now["place"]), "a review without the text was accepted"
        assert (name, now["at"]) in self.shown, "a review of a record that was never opened was accepted"
        if not material:
            now["reviewed"] = True

    @rule(name=st.sampled_from(NAMES))
    def worker_remembers(self, name: str) -> None:
        now = self.latest(name)
        if now is None:
            return
        marker = now["text"].split()[-1]
        value = f"note about {marker}"
        reply = self.ask("write_memory", key=name, value=value, source_id=name, quote=now["text"])
        if not reply or not reply["ok"]:
            return
        uid = f"{ORG}/{MATTER}/{name}"
        assert (uid, value) not in self.deleted, "a deleted memory came back"
        row = self.s.store.current("memory", uid)
        assert row
        classes = [now["place"][2], self.saved.get(name, {}).get("visibility", "public")]
        assert VISIBILITY_ORDER.index(row["visibility"]) >= max(map(VISIBILITY_ORDER.index, classes))
        self.saved[name] = {"value": value, "visibility": row["visibility"]}

    @rule(name=st.sampled_from(NAMES))
    def memory_is_deleted(self, name: str) -> None:
        uid = f"{ORG}/{MATTER}/{name}"
        delete_memory(self.s.store, uid)
        if saved := self.saved.pop(name, None):
            self.deleted.add((uid, saved["value"]))
        assert self.s.store.current("memory", uid) is None

    @rule(names=st.sets(st.sampled_from(NAMES), min_size=1))
    def request_finishes(self, names: set[str]) -> None:
        """A new request reads some records. Its result is as private as the most private of them."""
        store, actor = self.s.store, self.s.gateway.scope
        store.turn += 1
        read = [d for n in sorted(names) if (d := self.latest(n)) and actor.permits(*d["place"])]
        for item in read:
            self.ask("read_document", doc_id=item["name"])
        real = turn_visibility(store, actor.work_class)
        wanted = max([actor.work_class, *(d["place"][2] for d in read)], key=VISIBILITY_ORDER.index)
        seen = store.all("SELECT 1 FROM edges WHERE child_type = 'turn' AND child_id = ?", str(store.turn))
        if len(seen) == len(read):  # a killed worker may have stopped before a read was recorded
            assert real == wanted, "derived work is more visible than its sources"

    @rule(point=st.sampled_from(POINTS), timeout=st.booleans())
    def fault_is_armed(self, point, timeout: bool) -> None:
        self.faults.arm_timeout(point) if timeout and "commit" in point else self.faults.arm_kill(point)

    def ask(self, tool: str, **args: str) -> dict | None:
        """One request from the worker. None means the worker died before it got a reply."""
        try:
            reply = self.s.gateway.handle({"id": 1, "op": "tool", "name": tool, "args": args})
        except WorkerKilled:
            return None
        self.check_no_restricted_text(reply)
        shown = json.dumps(reply)  # a search may already show a short record in full
        self.shown |= {(d["name"], d["at"]) for d in self.docs if d["text"] in shown}
        return reply

    @rule(action=st.sampled_from(ACTIONS), times=st.integers(1, 3))
    def worker_applies(self, action: str, times: int) -> None:
        for _ in range(times):
            actor = self.s.gateway.scope
            may = self.allowed(action, actor)
            before = dict(self.entries())
            self.ask("apply_action", action_id=action)
            after = self.entries()
            created = set(after) - set(before)
            assert created <= {action}
            if created:
                assert may, "a write happened without a current exact approval"
                newest = [a for a in self.approvals if a["action"] == action][-1]
                assert after[action] == newest["date"]

    @rule(name=st.sampled_from(NAMES), date=st.sampled_from(DATES), then_apply=st.booleans())
    def worker_prepares(self, name: str, date: str, then_apply: bool) -> None:
        reply = self.ask("prepare_action", type="reminder", date=date, source_ids=name)
        if reply and reply["ok"] and then_apply:
            action = reply["result"]["action_id"]
            before = set(self.entries())
            actor = self.s.gateway.scope
            may = self.allowed(action, actor)
            self.ask("apply_action", action_id=action)
            assert set(self.entries()) == before or may

    @rule(name=st.sampled_from(NAMES))
    def worker_reads(self, name: str) -> None:
        self.ask("read_document", doc_id=name)
        self.ask("search_documents", query=f"{name} version")
        self.ask("list_documents")
        self.ask("list_tasks")
        reply = self.ask("read_memory")
        for uid, value in self.deleted:
            assert value not in json.dumps(reply), f"deleted memory {uid} was shown"

    # --- invariants ---------------------------------------------------------------------------
    def entries(self) -> dict[str, str]:
        rows = self.s.store.all("SELECT record_id, body FROM calendar")
        assert len({r["record_id"] for r in rows}) == len(rows), "an action has two effects"
        return {r["record_id"]: json.loads(r["body"]) for r in rows}

    def check_no_restricted_text(self, reply: dict) -> None:
        text, scope = json.dumps(reply), self.s.gateway.scope
        for item in self.docs:
            if not scope.permits(*item["place"]):
                assert item["text"] not in text, "an out-of-scope read"
        for saved in self.saved.values():
            if not scope.permits(ORG, MATTER, saved["visibility"]):
                assert saved["value"] not in text, "an out-of-scope memory"

    @invariant()
    def every_effect_has_one_ledger_row_and_never_changes(self) -> None:
        if not hasattr(self, "s"):
            return
        entries = self.entries()
        ledger = self.s.store.all("SELECT action_id FROM ledger")
        assert sorted(entries) == sorted(r["action_id"] for r in ledger)
        for action, value in self.effects.items():
            assert entries[action] == value
        self.effects = entries


Core.TestCase.settings = settings(
    max_examples=120,
    stateful_step_count=30,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)
test_core = Core.TestCase
