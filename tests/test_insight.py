"""Change impact and missing evidence, on a small matter whose answers are known."""

from __future__ import annotations

import json
from typing import Any

import pytest

from vaidh.core.db import Store
from vaidh.core.graph import Node, add_document, link
from vaidh.core.models import NewDocument, Payload, canonical
from vaidh.core.scope import Scope
from vaidh.insight import impact, missing
from vaidh.supervisor import writegate

PLACE = {"org": "MILL", "matter": "LARCH"}
TEAM = Scope(
    actor_id="ada", org="MILL", matter="LARCH", matters=frozenset({"LARCH"}),
    visibilities=frozenset({"matter_shared"}),
)  # fmt: skip


class Matter:
    def __init__(self) -> None:
        self.store = Store(":memory:", "insight")
        self.event("X1")

    def event(self, name: str) -> None:
        self.store.record_event("event", {"event_id": name})

    def document(self, name: str, text: str, kind: str = "filed_document", **more: Any) -> tuple[Node, int]:
        ref = add_document(
            self.store, NewDocument(doc_id=name, text=text, kind=kind, **PLACE, **more), None, None
        )
        return Node("document", ref.ref.uid), ref.ref.version

    def research(
        self, item: str, type_: str, body: dict[str, Any], parents=(), **more: Any
    ) -> tuple[Node, int]:
        uid = f"MILL/LARCH/research/1/{item}"
        row = {"status": "active", "visibility": "matter_shared", **more}
        self.store.insert(
            "research", uid=uid, version=1, inquiry=1, type=type_, item=item, body=canonical(body), turn=1,
            **PLACE, valid_from_seq=self.store.seq, **row,
        )  # fmt: skip
        link(self.store, Node("research", uid), 1, list(parents))
        return Node("research", uid), 1

    def approve(self, action: str, *sources: tuple[Node, int]) -> None:
        payload = Payload(type="reminder", fields={"date": "2031-02-03"})
        refs = [{"uid": node.id, "version": version} for node, version in sources]
        self.store.insert(
            "approvals", approval_id=f"ap-{action}", approver="ada", action_id=action, type="reminder",
            fields=canonical(payload.fields), payload_hash=payload.hash, source_versions=canonical(refs),
            **PLACE, visibility="matter_shared", seq=self.store.seq,
        )  # fmt: skip


@pytest.fixture
def matter():
    """A reply that two records rest on, a lease that one rests on, a private note, and two approvals."""
    m = Matter()
    reply = m.document("reply", "The sum was paid on 1 March.")
    lease = m.document("lease", "The rent is due each month.", "contract")
    m.document("note", "Ask about the lease.", "note")
    paid = m.research("F1", "fact", {"statement": "It says it paid", "proven": False}, [reply])
    rent = m.research("F2", "fact", {"statement": "Rent is monthly", "proven": False}, [lease])
    claim = m.research("C1", "finding", {"statement": "A receipt can be challenged"}, status="supported")
    m.research(
        "K1", "conclusion",
        {"statement": "Payment is not shown", "issue": "I1", "claims": [], "facts": ["F1"], "contrary": [],
         "strength": "open"},
        [paid],
    )  # fmt: skip
    m.research(
        "K2", "conclusion",
        {"statement": "The receipt does not end the claim", "issue": "I2", "claims": ["C1"], "facts": ["F2"],
         "contrary": [], "strength": "arguable"},
        [claim, rent],
    )  # fmt: skip
    m.research("P1", "conclusion", {"statement": "secret view", "issue": "I1", "strength": "open"}, [paid],
               visibility="lawyer_private")  # fmt: skip
    m.approve("pay-reminder", reply)
    m.approve("rent-reminder", lease)
    yield m
    m.store.close()


def refs(rows: list[dict[str, Any]]) -> set[str]:
    return {r["ref"] for r in rows}


def test_a_new_version_reopens_what_rests_on_the_old_one_and_nothing_else(matter):
    matter.event("X2")
    matter.document("reply", "The sum was paid on 3 March.")
    found = impact.change_impact(matter.store, "reply")
    assert (found["event"], found["replaced"]) == ("X2", ["reply v1"])
    assert refs(found["stale"]) == {"research:1-F1"}
    assert refs(found["reopened_conclusions"]) == {"research:1-K1", "research:1-P1"}
    first = next(r for r in found["reopened_conclusions"] if r["ref"] == "research:1-K1")
    assert first["rests_on"] == "research:1-F1" and first["now"] == "still stale"
    lost = {a["text"]: a["why"] for a in found["approvals_no_longer_valid"]}
    assert "was replaced" in lost["pay-reminder"] and "review" in lost["rent-reminder"]
    alone = {ref for group in found["left_alone"] for ref in group.get("refs", [group.get("ref")])}
    assert {
        "research:1-K2",
        "research:1-F2",
        "research:1-C1",
        "reply v1",
    } <= alone
    assert not alone & refs(found["reopened_conclusions"])


def test_a_record_that_replaces_nothing_reopens_nothing(matter):
    matter.event("X2")
    matter.document("order", "The hearing is on 4 April.", "court_order")
    found = impact.change_impact(matter.store, "order")
    assert found["replaced"] == found["stale"] == found["reopened_conclusions"] == []
    # It is of higher authority than the sources of both approvals, so both wait for a review.
    lost = found["approvals_no_longer_valid"]
    assert {a["text"] for a in lost} == {"pay-reminder", "rent-reminder"}
    assert all("review" in a["why"] for a in lost)


@pytest.mark.parametrize(
    ("name", "kind", "lost"),
    [("chat", "informal_message", set()), ("lease", "contract", {"pay-reminder", "rent-reminder"})],
)
def test_it_agrees_with_the_write_gate_about_every_approval(matter, name, kind, lost):
    matter.event("X2")
    matter.document(name, "Something else.", kind)
    told = {a["text"] for a in impact.change_impact(matter.store, name)["approvals_no_longer_valid"]}
    refused = set()
    for row in matter.store.all("SELECT * FROM approvals"):
        approval = writegate.ApprovedAction(dict(row))
        try:
            writegate.check_sources_current(matter.store, approval.sources)
            writegate.check_newer_records(matter.store, approval, frozenset())
        except writegate.Refused:
            refused.add(approval.action_id)
    assert told == refused == lost


def test_each_version_is_told_apart_and_a_later_repair_is_shown(matter):
    matter.event("X2")
    second = matter.document("reply", "The sum was paid on 3 March.")
    old = "MILL/LARCH/research/1/K1"
    matter.store.revise("research", old, status="active")
    link(matter.store, Node("research", old), 3, [second])
    matter.event("X3")
    matter.document("reply", "The sum was paid on 5 March.")
    by = {v: impact.change_impact(matter.store, "reply", v) for v in ("v1", "v2", "v3")}
    assert by["v1"]["reopened_conclusions"] == []
    assert refs(by["v2"]["stale"]) == {"research:1-F1"}
    assert refs(by["v3"]["reopened_conclusions"]) == {"research:1-K1"} and by["v3"]["stale"] == []
    with pytest.raises(impact.NoDocument, match="with version 'v9'"):
        impact.change_impact(matter.store, "reply", "v9")


def test_a_person_does_not_learn_of_records_outside_their_scope(matter):
    matter.event("X2")
    matter.document("reply", "The sum was paid on 3 March.")
    seen = json.dumps(impact.change_impact(matter.store, "reply", None, TEAM))
    assert "secret view" not in seen and "1-P1" not in seen and "1-K1" in seen
    assert "secret view" not in json.dumps(missing.missing_evidence(matter.store, TEAM))


# --- missing evidence -------------------------------------------------------------------------------
def gap(matter: Matter, number: int, text: str, **more: Any) -> None:
    matter.research(f"G{number}", "gap", {"missing": text, "matters": "m", **more}, status="open")


def test_pieces_are_ranked_by_how_many_conclusions_depend_on_them(matter):
    gap(matter, 1, "The rent book of the mill", issue="I2", tests=["F2"], could="weaken")
    gap(matter, 2, "Bank statements for March", issue="I1", tests=[], could="either_way")
    gap(matter, 3, "Verified bank statement of March", issue="I2", tests=["C1"], could="either_way")
    found = missing.missing_evidence(matter.store, TEAM)
    first, second = found["missing"]
    assert first["conclusions"] == 2 and first["gaps"] == ["1-G2", "1-G3"]
    assert first["also_named"] == ["Verified bank statement of March"]
    alone, shared = first["bears_on"]
    # F1 is all that carries K1, so the piece could turn it round. K2 rests on F2 as well.
    assert [t["ref"] for t in alone["tests"]] == ["F1"] and "reverse" in alone["could"]
    assert [t["ref"] for t in shared["tests"]] == ["C1"] and shared["could"] == ["strengthen", "weaken"]
    assert second["bears_on"][0]["could"] == ["weaken"] and second["bears_on"][0]["basis"] == "recorded"


def test_only_open_conclusions_count_and_one_without_a_gap_is_named(matter):
    store = matter.store
    uid = "MILL/LARCH/research/1/K2"
    body = json.loads(store.current("research", uid)["body"])
    gap(matter, 1, "The rent book of the mill", issue="I2", tests=["F2"])
    store.revise("research", uid, body=canonical({**body, "strength": missing.SETTLED}))
    found = missing.missing_evidence(store, TEAM)
    assert [c["ref"] for c in found["open_conclusions"]] == ["1-K1"]
    assert found["missing"] == [] and found["without_a_named_gap"] == ["1-K1"]
    store.revise("research", uid, status="stale")  # reopened by a change, so it is open again
    assert len(missing.missing_evidence(store, TEAM)["open_conclusions"]) == 2


def test_it_never_predicts(matter):
    gap(matter, 1, "Bank statements for March", issue="I1", tests=[])
    found = missing.missing_evidence(matter.store)
    assert "does not say what will be found" in missing.as_text(found)
    assert not any(w in json.dumps(found).lower() for w in ("likely", "probab", "will win", "chance"))
