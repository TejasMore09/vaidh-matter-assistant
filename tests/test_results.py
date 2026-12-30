"""The table of results: every row leads to a saved trace, and the summary claims no more than it may."""

from __future__ import annotations

import csv
import json

import pytest

from eval import results
from vaidh.core.config import ROOT


@pytest.fixture(scope="module")
def found():
    return results.rows()


def test_every_row_of_a_run_leads_to_its_trace(found):
    assert found
    for row in found:
        assert row["phase"] in {"development", "post-fix", "final", "post-review"} and row["metric"]
        assert row["trace_path"] and (ROOT / row["trace_path"]).exists()


def test_a_share_agrees_with_its_count(found):
    for row in found:
        if row["of"]:
            assert row["value"] == round(row["count"] / row["of"], 4)


def test_the_saved_table_is_the_one_the_bundles_give(found):
    with (ROOT / "results" / "results.csv").open(encoding="utf-8", newline="") as file:
        saved = list(csv.DictReader(file))
    fresh = [{k: "" if v is None else str(v) for k, v in row.items()} for row in found]
    assert saved == fresh, "run `uv run python -m eval.results`"


def row(approach, trial, count, of=10, affected=False, phase="final"):
    base = dict.fromkeys(results.FIELDS)
    return base | {"phase": phase, "approach": approach, "trial": trial, "metric": "m", "value": count / of,
                   "count": count, "of": of, "case_id": "x", "infrastructure_affected": affected}  # fmt: skip


def test_only_trials_that_do_not_overlap_are_apart():
    apart = [row("a", 1, 9), row("a", 2, 8), row("b", 1, 5), row("b", 2, 7)]
    assert results.separate(apart, "m") == {("a", "b"): True}
    touching = [row("a", 1, 9), row("a", 2, 7), row("b", 1, 5), row("b", 2, 7)]
    assert results.separate(touching, "m") == {("a", "b"): False}


def test_one_trial_is_never_apart_from_another():
    assert results.separate([row("a", 1, 10), row("b", 1, 0)], "m") == {}


def test_phases_stay_separate_and_the_text_around_a_table_stays():
    text = "Before.\n<!-- table: phase=final; clean=yes; metric=m -->\nold\n<!-- end -->\nAfter.\n"
    some = [row("a", 1, 9), row("old way", 1, 1, phase="development"), row("hit", 1, 2, affected=True)]
    out = results.fill(text, some)
    assert out.startswith("Before.") and out.endswith("After.\n") and "\nold\n" not in out
    assert "| x | a | 1 |" in out and "old way" not in out and "hit" not in out
    assert results.fill(out, some) == out


def test_two_models_never_share_one_line(found):
    runs = {}
    for r in found:
        if r["task"] == "Task 2: memory":
            runs.setdefault((r["case_id"], r["approach"]), set()).add(r["model"])
    assert runs and all(len(models) == 1 for models in runs.values()), runs


def test_a_lesson_and_a_rollback_get_rows_of_their_own(tmp_path, monkeypatch):
    """Both sides of a lesson trial are told apart by the lesson, not by the planner they share."""
    folder = tmp_path / "post-review-x"
    folder.mkdir()
    score = {"correct": 3, "wrong": 0, "counted": 4, "broken_checks": []}
    shared = {
        "case": "c", "orchestration": "adaptive", "memory": "structured", "attempt": 1, "trial": 1,
        "infrastructure_affected": [], "cut_by_call_limit": False, "models": ["m"], "model_calls": 5,
        "tool_calls": 4, "input_tokens": 9, "output_tokens": 3, "started": None, "ended": None,
        "violations": 0, "failure": None, "outcome": "success", "score": score,
    }  # fmt: skip
    attempts = [{**shared, "run": f"r-{side}", "variant": side} for side in ("full", "lesson")]
    lesson = {"task": "lesson", "labels": "unreviewed", "attempts": attempts, "scoring": {}}
    rollback = {"score_active": 0.9, "score_worse": 0.4, "accepted": False, "restored": True}
    for name, body in {
        "manifest": {"label": "post-review"},
        "lesson_scored": lesson,
        "rollback": {**rollback, "regressions": ["one"]},
    }.items():
        (folder / f"{name}.json").write_text(json.dumps(body), "utf-8")
    monkeypatch.setattr(results, "RESULTS", tmp_path)
    found = results.rows()
    assert {r["phase"] for r in found} == {"post-review"}
    right = [r for r in found if r["metric"] == "relations_correct"]
    assert [(r["task"], r["approach"], r["changed_component"]) for r in right] == [
        ("Task 2: lesson", "full", "none (control)"),
        ("Task 2: lesson", "lesson", "one lesson in the context"),
    ]
    decided = {(r["approach"], r["metric"]): r["value"] for r in found if r["task"] == "Task 5: rollback"}
    assert decided[("worse", "decision")] == "rejected" and decided[("active", "development_score")] == 0.9


def test_the_stages_of_one_investigation_are_told_apart(found):
    keys = [
        tuple(
            r[k] for k in ("experiment", "run", "stage", "case_id", "approach", "trial", "attempt", "metric")
        )
        for r in found
        if r["run"]
    ]
    assert len(keys) == len(set(keys))
