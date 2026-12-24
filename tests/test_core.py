"""Data rules: dates, scope, temporal rows, database triggers, the audit chain and staleness."""

from __future__ import annotations

import sqlite3

import pytest
from conftest import ACTOR, MATTER, ORG, approval, doc

from vaidh.core.authority import authority_of
from vaidh.core.catalogue import coerce, dates_in, unsupported_parts
from vaidh.core.db import Store
from vaidh.core.graph import Node, add_document, current_version, link
from vaidh.core.models import canonical, digest, doc_uid
from vaidh.core.scope import strictest


@pytest.fixture
def store(tmp_path):
    opened = Store(tmp_path / "s.sqlite", "test")
    yield opened
    opened.close()


@pytest.mark.parametrize(
    "text",
    ["2030-11-05", "5 November 2030", "5th of Nov 2030", "November 5, 2030", "05/11/2030", "on 05.11.2030."],
)
def test_dates_are_read_in_common_forms(text):
    assert dates_in(text) == {"2030-11-05"}


def test_impossible_date_is_not_a_date():
    assert dates_in("31 February 2030 and 2030-13-01") == set()


def test_values_take_the_catalogue_type():
    assert coerce("notice_days", "21 days") == 21
    assert coerce("required_documents", "Ledger, bank statement and Ledger") == ["bank statement", "ledger"]
    assert coerce("hearing", "") is None
    with pytest.raises(ValueError):
        coerce("hearing", "soon")
    with pytest.raises(ValueError):
        coerce("notice_days", "between 5 and 9 days")


def test_value_must_be_in_its_quote():
    assert unsupported_parts("2030-11-05", "The visit is on 5 November 2030") == []
    assert unsupported_parts("2030-11-06", "The visit is on 5 November 2030") == ["2030-11-06"]
    assert unsupported_parts(21, "twenty days") == ["21"]
    assert unsupported_parts(20, "twenty days") == []


def test_authority_order():
    ranks = [authority_of(k) for k in ("court_order", "contract", "transcript", "client_email", "rumour")]
    assert ranks == sorted(ranks, reverse=True) and len(set(ranks)) == 5


def test_strictest_visibility_wins_and_unknown_is_strictest():
    assert strictest(["public", "team_internal", "matter_shared"]) == "team_internal"
    assert strictest(["lawyer_private", "sealed"]) == "sealed"


@pytest.mark.parametrize(
    ("org", "matter", "visibility", "allowed"),
    [
        (ORG, MATTER, "matter_shared", True),
        (ORG, MATTER, "team_internal", False),
        (ORG, "OTHER", "matter_shared", False),
        ("ELSEWHERE", MATTER, "matter_shared", False),
        (None, None, "matter_shared", False),
        (ORG, MATTER, "sealed", False),
    ],
)
def test_scope_in_python_and_sql_agree(store, org, matter, visibility, allowed):
    add_document(store, doc("d", "text", org=org, matter=matter, visibility=visibility), org, matter)
    clause, params = ACTOR.where()
    found = store.all(f"SELECT 1 FROM documents WHERE {clause}", *params)  # noqa: S608
    assert bool(found) is allowed
    assert ACTOR.permits(org, matter, visibility) is allowed


def _memory(store, uid="m", value="v1", **changes):
    values = {
        "key": "k",
        "value": canonical(value),
        "org": ORG,
        "matter": MATTER,
        "visibility": "matter_shared",
        "status": "active",
        "assertion": "party_claim",
        "authority": 1,
        **changes,
    }
    return store.revise("memory", uid, **values)


def test_temporal_rows_show_the_matter_at_any_event(store):
    store.record_event("first", {})
    _memory(store, value="early")
    store.record_event("second", {})
    _memory(store, value="late")
    assert [row["value"] for row in store.as_of("memory", 1)] == ['"early"']
    assert [row["value"] for row in store.as_of("memory", 2)] == ['"late"']


def test_failed_transaction_leaves_nothing(store):
    with pytest.raises(RuntimeError), store.transaction():
        _memory(store)
        raise RuntimeError
    assert store.current("memory", "m") is None


@pytest.mark.parametrize("table", ["ledger", "approvals", "events", "trace"])
@pytest.mark.parametrize("verb", ["UPDATE", "DELETE"])
def test_history_tables_reject_changes(store, table, verb):
    ok = approval([], {"date": "2030-01-01"})
    store.insert(
        "approvals",
        approval_id="a",
        approver="x",
        action_id=ok.action_id,
        type="reminder",
        fields="{}",
        payload_hash=ok.payload.hash,
        source_versions="[]",
        org=ORG,
        matter=MATTER,
        visibility="matter_shared",
        seq=0,
    )
    store.insert(
        "ledger",
        action_id=ok.action_id,
        type="reminder",
        payload_hash=ok.payload.hash,
        approval_id="a",
        actor_id="x",
        receipt="{}",
        committed_seq=0,
    )
    store.record_event("e", {})
    store.trace("k", "n")
    column = {"ledger": "actor_id", "approvals": "approver", "events": "type", "trace": "status"}[table]
    sql = f"UPDATE {table} SET {column} = 'changed'" if verb == "UPDATE" else f"DELETE FROM {table}"  # noqa: S608
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        store.db.execute(sql)


@pytest.mark.parametrize("table", ["calendar", "tasks", "outbox"])
def test_effect_without_ledger_row_is_rejected_by_the_database(store, table):
    with pytest.raises(sqlite3.IntegrityError, match="without a matching ledger row"):
        store.insert(
            table,
            record_id="r",
            body="{}",
            org=ORG,
            matter=MATTER,
            visibility="matter_shared",
            origin="action",
            action_id="r",
            payload_hash="h",
            valid_from_seq=0,
        )


def test_fixture_rows_cannot_be_used_to_bypass_the_ledger(store):
    store.record_event("initialised", {})
    with pytest.raises(sqlite3.IntegrityError, match="before the first event"):
        store.insert(
            "calendar",
            record_id="r",
            body="{}",
            org=ORG,
            matter=MATTER,
            visibility="matter_shared",
            origin="fixture",
            valid_from_seq=0,
        )


def test_ledger_row_without_approval_is_rejected_by_the_database(store):
    with pytest.raises(sqlite3.IntegrityError, match="without a matching approval"):
        store.insert(
            "ledger",
            action_id="r",
            type="reminder",
            payload_hash="h",
            approval_id="none",
            actor_id="x",
            receipt="{}",
            committed_seq=0,
        )


@pytest.mark.parametrize("attack", ["edit", "remove"])
def test_altered_trace_breaks_the_chain(store, attack):
    for number in range(5):
        store.trace("note", f"row-{number}", output={"number": number}, started=1.5)
    assert store.verify_trace() is None
    store.db.execute("DROP TRIGGER trace_no_update")
    store.db.execute("DROP TRIGGER trace_no_delete")
    if attack == "edit":
        store.db.execute("UPDATE trace SET output = '{}' WHERE n = 3")
    else:
        store.db.execute("DELETE FROM trace WHERE n = 3")
    assert store.verify_trace() == 3


def test_a_duplicate_delivery_is_applied_once(store):
    assert store.record_event("message", {}, delivery_id="d-1")
    assert not store.record_event("message", {}, delivery_id="d-1")


def _uid(doc_id):
    return doc_uid(ORG, MATTER, doc_id)


def test_change_makes_only_dependants_stale(store):
    """Selective repair: the affected chain goes stale, everything else is byte-identical."""
    for name in ("survey", "ledger"):
        add_document(store, doc(name, f"The {name} text"), None, None)
    for uid, source in (("visit", "survey"), ("total", "ledger")):
        version = _memory(store, uid=uid)
        link(store, Node("memory", uid), version, [(Node("document", _uid(source)), 1)])
    for uid, parent in (("brief", "visit"), ("schedule", "total")):
        version = store.revise(
            "artifacts",
            uid,
            artifact_id=uid,
            kind="derived",
            body="{}",
            org=ORG,
            matter=MATTER,
            visibility="matter_shared",
            status="active",
        )
        link(store, Node("artifact", uid), version, [(Node("memory", parent), 1)])
    before = {t: dict(store.current(*t)) for t in (("memory", "total"), ("artifacts", "schedule"))}  # type: ignore[arg-type]

    arrival = add_document(store, doc("survey", "The survey text, amended"), None, None)

    assert arrival.stale == [Node("memory", "visit"), Node("artifact", "brief")]
    assert {t: dict(store.current(*t)) for t in before} == before  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("kind", "text", "replaced"),
    [
        ("court_order", "Moved to 9 May 2030; supersedes notice-a.", True),
        ("court_order", "Moved to 9 May 2030; replaces notice-a", True),
        ("client_email", "This supersedes notice-a.", False),
        ("court_order", "This was superseded by notice-a.", False),
        ("court_order", "A separate direction.", False),
    ],
)
def test_only_equal_or_higher_authority_can_replace(store, kind, text, replaced):
    add_document(store, doc("notice-a", "Inspection on 2 May 2030."), None, None)
    add_document(store, doc("notice-b", text, kind), None, None)
    assert (current_version(store, Node("document", _uid("notice-a"))) is None) is replaced


def test_a_record_in_another_matter_cannot_replace_ours(store):
    add_document(store, doc("notice-a", "Inspection on 2 May 2030."), None, None)
    add_document(store, doc("x", "supersedes notice-a", matter="OTHER"), None, None)
    add_document(store, doc("notice-a", "same ID elsewhere", matter="OTHER"), None, None)
    assert current_version(store, Node("document", _uid("notice-a"))) == 1


def test_digest_is_stable_for_equal_values():
    assert digest({"b": 1, "a": 2}) == digest({"a": 2, "b": 1})
