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
