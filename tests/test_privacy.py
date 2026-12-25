"""What the team and the agent write stays with those who may read it, also when it stands beside a record
that others may see. Each test puts a marked sentence into one kind of record and looks for it in every
answer of the API and in what the agent of the other person is told."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from stories import APPROVED, DOCUMENTS, PRIVATE_NOTE, matter

from vaidh.api import create_app
from vaidh.core.graph import Node, link, turn_node
from vaidh.core.models import NewDocument, Payload, SourceRef, canonical
from vaidh.session import queue
from vaidh.supervisor import inquiry, slots
from vaidh.tools.actions import save_proposal
from vaidh.tools.memory import read_memory
from vaidh.tools.reviews import review_document

OUR_VIEW = "Our own view: the client is likely to lose this point"
PATHS = ("state", "requests", "approvals", "memory", "graph", "trace", "windows", "proposals", "documents")
PATHS += ("investigations", "missing-evidence", "documents/larch-notice/impact")


class Desk:
    """One matter, worked on by code alone: `act` begins a request as somebody and gives their tools."""

    def __init__(self, folder) -> None:
        self.folder = folder / "runs" / "own"
        self.living = matter(self.folder, None)
        self.store, self.requests = self.living.store, 0
        self.api = TestClient(create_app(folder / "runs", folder / "web"))

    def act(self, actor: str, kind: str = "request", text: str = "Please look at the notice.") -> Any:
        self.end()
        self.requests += 1
        turn = queue(self.living, actor, text, f"Q{self.requests}", kind)
        assert turn
        self.store.db.execute("UPDATE turns SET status = 'running' WHERE turn = ?", (turn,))
        self.living.gateway.begin(turn, self.living.world.actor(actor).scope, checks_answers=False)
        return self.living.gateway.context()

    def end(self) -> None:
        if self.store.turn:
            row = self.store.one("SELECT * FROM turns WHERE turn = ?", self.store.turn)
            scope = self.living.gateway.scope
            self.living._close_turn(row, scope, {"outcome": "success", "answer": "Done."}, None)

    def reads(self, *names: str, version: int = 1) -> None:
        edges = [(Node("document", f"FIRM/LARCH/{n}"), version) for n in names]
        link(self.store, turn_node(self.store.turn), 1, edges)

    def seen_by(self, actor: str) -> str:
        """Every answer of the API to this person, and the context of their next request."""
        self.end()
        found = []
        for path in PATHS:
            reply = self.api.get(f"/api/runs/own/{path}", headers={"X-Actor-Id": actor})
            assert reply.status_code == 200, (path, reply.text)
            found.append(reply.text)
            for one in reply.json() if path == "investigations" else []:
                about = f"/api/runs/own/investigations/{one['inquiry']}"
                found.append(self.api.get(about, headers={"X-Actor-Id": actor}).text)
        for strategy in slots.STRATEGIES:
            ctx = self.act(actor)
            found.append(json.dumps(slots.build(ctx, strategy, "the notice")))
        return "\n".join(found)


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.living.close()


def notice() -> SourceRef:
    return SourceRef(uid="FIRM/LARCH/larch-notice", version=1)


def reminder() -> Payload:
    return Payload(type="reminder", fields={k: v for k, v in APPROVED.items() if k != "operation"})


def review(desk: Desk, actor: str, *also: str) -> None:
    ctx = desk.act(actor)
    text = DOCUMENTS[0]["text"]
    row = desk.store.one("SELECT * FROM documents WHERE doc_id = 'larch-notice'")
    desk.store.db.execute(
        "INSERT INTO text_reads VALUES (?, ?, 1, ?)", (desk.store.turn, row["uid"], len(text))
    )
    if also:
        read_memory(ctx, {"key": "PRIV-1", "private": "yes"})
        link(desk.store, turn_node(desk.store.turn), 1, [(Node("memory", also[0]), 1)])
    given = {"source_id": "larch-notice", "material": "yes", "reason": OUR_VIEW, "quote": text[:30]}
    review_document(ctx, given)


# --- the fault that was found, and the others of its kind ------------------------------------------------
def test_a_review_of_a_shared_document_is_not_shown_to_the_client(desk):
    review(desk, "tomasz")
    assert "larch-notice" in desk.seen_by("olga"), "the document itself is open to the client"
    assert OUR_VIEW not in desk.seen_by("olga")
    assert OUR_VIEW in desk.seen_by("ingrid") and OUR_VIEW in desk.seen_by("tomasz")


def test_a_review_made_after_opening_a_private_record_stays_with_the_lawyers(desk):
    uid = desk.store.one("SELECT uid FROM memory WHERE key = 'PRIV-1'")["uid"]
    review(desk, "ingrid", uid)
    assert OUR_VIEW not in desk.seen_by("tomasz") and OUR_VIEW not in desk.seen_by("olga")
    assert OUR_VIEW in desk.seen_by("ingrid")


def test_a_review_whose_request_is_not_known_is_shown_to_nobody(desk):
    review(desk, "tomasz")
    desk.end()
    desk.store.db.execute("DELETE FROM edges WHERE child_type = 'turn'")
    reply = desk.api.get("/api/runs/own/state", headers={"X-Actor-Id": "ingrid"})
    assert reply.json()["reviews"] == []


def test_why_the_team_cancelled_a_proposal_of_the_client_is_not_shown_to_the_client(desk):
    save_proposal(desk.act("olga"), "act-client", reminder(), [notice()])
    ctx = desk.act("tomasz")
    desk.reads("larch-notice")
    note = {"cancelled_because": OUR_VIEW, "cancelled_on": [notice().model_dump()]}
    desk.store.insert(
        "document_reviews",
        turn=desk.store.turn,
        uid=notice().uid,
        version=1,
        outcome="cancelled_proposal",
        what_changed="",
        quote="",
        reason=OUR_VIEW,
        question="",
        affected="[]",
        proposals="[]",
        corrected="[]",
        seq=desk.store.seq,
        org="FIRM",
        matter="LARCH",
        visibility=ctx.scope.work_class,
    )
    desk.store.revise("proposals", "act-client", status="cancelled", about=canonical(note))
    shown = desk.seen_by("olga")
    assert "act-client" in shown and OUR_VIEW not in shown
    assert OUR_VIEW in desk.seen_by("ingrid")


def test_a_client_who_asks_for_the_same_action_does_not_get_the_reason_the_team_had(desk):
    ctx = desk.act("tomasz")
    about = {"reason": OUR_VIEW, "quote": OUR_VIEW, "from_window": desk.store.turn, "priority": "high"}
    save_proposal(ctx, "act-same", reminder(), [notice()], about)
    desk.store.revise("proposals", "act-same", status="stale")
    save_proposal(desk.act("olga"), "act-same", reminder(), [notice()])
    shown = desk.seen_by("olga")
    assert "act-same" in shown and OUR_VIEW not in shown
    assert OUR_VIEW in desk.seen_by("ingrid")


def test_research_and_actions_from_a_private_record_are_private_themselves(desk):
    private = NewDocument(
        doc_id="larch-advice",
        text=PRIVATE_NOTE,
        kind="letter",
        org="FIRM",
        matter="LARCH",
        visibility="lawyer_private",
    )
    desk.living._add_document(private)
    ctx = desk.act("ingrid", "investigation", "What follows from our advice? " + OUR_VIEW)
    desk.reads("larch-advice", "larch-notice")
    number = desk.store.turn
    inquiry.save(ctx, number, "issue", "I1", {"question": PRIVATE_NOTE, "kind": "legal"}, "open")
    save_proposal(ctx, "act-private", reminder(), [notice()])
    for person in ("tomasz", "olga"):
        shown = desk.seen_by(person)
        assert PRIVATE_NOTE not in shown and OUR_VIEW not in shown and "act-private" not in shown
    assert PRIVATE_NOTE in desk.seen_by("ingrid")


def test_the_question_of_an_investigation_has_the_class_of_its_request(desk):
    """A later request on the same investigation can be open to more people than the first one was."""
    ctx = desk.act("ingrid", "investigation", OUR_VIEW)
    number = desk.store.turn
    inquiry.save(ctx, number, "issue", "I1", {"question": "Is it due?", "kind": "legal"}, "open")
    desk.end()
    desk.store.db.execute("UPDATE turns SET visibility = 'lawyer_private' WHERE turn = ?", (number,))
    shown = desk.seen_by("tomasz")
    assert "Is it due?" in shown and OUR_VIEW not in shown


def test_the_arrival_of_a_document_does_not_name_what_the_team_had_built_on_it(desk):
    ctx = desk.act("tomasz")
    uid = "FIRM/LARCH/brief/doubts-about-the-client"
    place = {"org": "FIRM", "matter": "LARCH", "visibility": ctx.scope.work_class}
    shape = {"section": "open_points", "label": "gap", "text": OUR_VIEW, "verified": 0, "position": 1}
    desk.store.revise(
        "items",
        uid,
        artifact_uid="FIRM/LARCH/brief",
        item_id="doubts-about-the-client",
        turn=desk.store.turn,
        status="active",
        **shape,
        **place,
    )
    link(desk.store, Node("item", uid), 1, [(Node("document", notice().uid), 1)])
    changed = {k: v for k, v in DOCUMENTS[1].items() if k not in {"document_id", "version"}}
    arrival = desk.living._add_document(NewDocument(doc_id="larch-notice", label="v2", **changed))
    assert [n.id for n in arrival.stale if n.type == "item"] == [uid]
    assert "doubts-about-the-client" not in desk.seen_by("olga")
    assert "doubts-about-the-client" in desk.seen_by("tomasz")


def test_a_sandbox_report_leaves_out_the_requests_of_other_people(desk):
    desk.act("tomasz")
    desk.act("olga")
    desk.end()
    line = {"kind": "request", "status": "finished", "outcome": "success", "failure": None}
    asked = [{"request_id": f"Q{n}", "turn": n, **line} for n in (1, 2)]
    effects = dict.fromkeys(("tasks", "calendar", "outbox", "ledger"), 0)
    result = {"requests": asked, "worker_killed": None, "workers_used": 0, "tool_calls_refused": None}
    result |= {"new_effects": effects, "duplicate_effects": 0, "audit_chain_intact": True}
    desk.store.save_state("sandbox", {"copy_of": "x", "by": "olga", "change": {}})
    desk.store.save_state("sandbox_result", result)
    reply = desk.api.get("/api/runs/own/break", headers={"X-Actor-Id": "olga"}).json()
    assert [r["request_id"] for r in reply["result"]["requests"]] == ["Q2"]
