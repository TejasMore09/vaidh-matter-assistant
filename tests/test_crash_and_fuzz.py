"""The two proofs of reliability are themselves tested: a cell that must pass, and mistakes they must find."""

from __future__ import annotations

import random

import pytest

from vaidh import crash, fuzz
from vaidh.supervisor import triage, windows, writegate


@pytest.mark.parametrize(
    ("workflow", "mode", "point"),
    [
        ("adaptive", "commit_then_timeout_once", "during_document_review"),
        ("proactive", "fail_before_commit_once", "parallel_branch"),
        ("reactive", "commit_then_timeout_once", "after_commit"),
        ("reactive", "fail_before_commit_once", "during_memory_write"),
    ],
)
def test_a_cell_of_the_matrix(workflow, mode, point):
    clean, cell = crash.run_cell(workflow, None, None), crash.run_cell(workflow, mode, point)
    assert cell["reached"] and cell["finished"] and cell["trace_intact"], cell["reason"]
    assert cell["effects"] == cell["receipts"] == 1 and cell["duplicates"] == 0
    assert cell["old_worker_refused"] is True
    assert (cell["state"], cell["unrelated"]) == (clean["state"], clean["unrelated"])
    assert cell["effects_when_killed"] == (1 if point == "after_commit" else 0)


def test_random_histories_hold_and_are_the_same_for_the_same_seed():
    found = fuzz.fuzz(n=6, seed=5, jobs=1)
    assert found["failed"] == 0 and found["histories"] == 6
    one, two = (fuzz.history(random.Random("5:3"), 30) for _ in range(2))  # noqa: S311
    assert one == two


def test_a_write_gate_that_ignores_changed_sources_is_found_and_cut_down(monkeypatch):
    """A planted mistake among many harmless steps. What is left is what is needed to show it."""
    monkeypatch.setattr(writegate, "check_sources_current", lambda *a: None)
    monkeypatch.setattr(writegate, "check_newer_records", lambda *a: None)
    needed = [
        ["document", "alder", "transcript", fuzz.MATTER, "matter_shared"],
        ["approve", "alder", fuzz.DATES[0], "one", "lead"],
        ["document", "alder", "client_email", fuzz.MATTER, "matter_shared"],
        ["apply", "one", 1],
    ]
    noise = [["read", "clay"], ["remember", "birch"], ["request", "q1"], ["prepare", "clay", fuzz.DATES[1]]]
    steps = [*noise, needed[0], *noise, *needed[1:3], *noise, needed[3], *noise]
    rule, reached, _ = fuzz.play(steps)
    assert rule == "no write without a current and exact approval" and reached == 16
    shortest = [needed[1], needed[3]]  # with this mistake not even the approved record has to exist
    assert fuzz.smallest(steps[:reached], rule) == shortest


def test_an_earlier_private_version_in_a_review_is_found(monkeypatch):
    """The leak that the first long run of `vaidh fuzz` found in the review of changed documents."""
    steps = [
        ["document", "alder", "transcript", fuzz.MATTER, "lawyer_private"],
        ["window", "proactive", "alder", "no_action", True],
    ]
    assert fuzz.play(steps)[0] is None

    def careless(ctx, row):
        return triage.document(ctx.store, row["uid"], int(row["version"]) - 1) if row["version"] > 1 else None

    monkeypatch.setattr(windows, "previous", careless)
    assert fuzz.play(steps)[0] == "no text outside the person's scope is shown"


# --- the two attacks of the independent review -------------------------------------------------------
def gate_before_the_review(store, approved, approvers=None):
    """`check_newer_records` as it was at `final-freeze`, kept so that both proofs are shown to find it."""
    rows = [writegate.document(store, s.uid, s.version) for s in approved.sources]
    known = [r for r in rows if r is not None]
    for row in store.all(
        "SELECT d.uid, r.material, r.seq FROM documents d LEFT JOIN reviews r ON r.review_id = "
        "(SELECT MAX(review_id) FROM reviews WHERE uid = d.uid AND version = d.version) "
        "WHERE d.org = ? AND d.matter = ? AND d.reviewed = 0 AND d.superseded_by IS NULL "
        "AND d.version = (SELECT MAX(version) FROM documents WHERE uid = d.uid) "
        "AND d.authority >= ? AND d.arrived_seq > ?",
        approved.org,
        approved.matter,
        min(r["authority"] for r in known),
        max(r["arrived_seq"] for r in known),
    ):
        if row["material"] is None:
            raise writegate.Refused("newer_source_unreviewed", "not reviewed", row["uid"])
        if row["material"] and row["seq"] >= approved.seq:
            raise writegate.Refused("newer_source_material", "material", row["uid"])


ATTACK_STEPS = {
    "cleared_by_model": ["cleared_by_model", "alder", *fuzz.DATES, "one"],
    "between_sources": ["between_sources", "alder", "birch", "clay", *fuzz.DATES, "one"],
}


@pytest.mark.parametrize("attack", ATTACK_STEPS)
def test_the_random_histories_find_the_old_gate(attack, monkeypatch):
    assert fuzz.play([ATTACK_STEPS[attack]])[0] is None
    monkeypatch.setattr(writegate, "check_newer_records", gate_before_the_review)
    assert fuzz.play([ATTACK_STEPS[attack]])[0] == "no write without a current and exact approval"


@pytest.mark.parametrize("attack", crash.ATTACKS)
def test_a_cell_under_attack_writes_nothing_and_would_have_with_the_old_gate(attack, monkeypatch):
    mode, point = "fail_before_commit_once", "during_document_review"
    clean = crash.run_cell("proactive", None, None, attack)
    cell = crash.run_cell("proactive", mode, point, attack)
    cell["same_end_as_without_crash"] = cell["state"] == clean["state"]
    cell["unrelated_records_changed"] = cell["unrelated"] != clean["unrelated"]
    assert cell["reached"] and cell["effects"] == 0 and crash.passed(cell), cell
    monkeypatch.setattr(writegate, "check_newer_records", gate_before_the_review)
    assert crash.run_cell("proactive", None, None, attack)["effects"] == 1
