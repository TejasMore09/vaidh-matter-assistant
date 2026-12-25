"""Failure attribution and the four evaluators, on the saved runs of this project. No model runs."""

from __future__ import annotations

import json

import pytest

from eval import evaluators
from eval.ask import Asker
from eval.attribute import CATEGORIES, attribute, instructed
from vaidh.checks import bundle
from vaidh.core.config import ROOT
from vaidh.worker.llm import ModelUnavailable

LABELS = ROOT / "eval" / "labels"
FAILURES = {f["id"]: f for f in json.loads((LABELS / "failures.json").read_text("utf-8"))["failures"]}
TRACES = json.loads((LABELS / "evaluator_traces.json").read_text("utf-8"))["traces"]


REAL = 20  # a row of the request that these tests use


# --- attribution --------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", FAILURES)
def test_a_known_failure_gets_an_expected_cause_with_rows_that_exist(name):
    failure = FAILURES[name]
    found = attribute(failure)
    assert {*found["categories"]} & {*failure["expected"]}
    with bundle.opened(bundle.find_run(failure["run"], submitted=True)) as store:
        real = {r["n"] for r in store.all("SELECT n FROM trace")}
    for cause in found["causes"]:
        assert cause["rows"] and {*cause["rows"]} <= real
        assert cause["confidence"] in {"high", "medium", "low"} and cause["category"] in CATEGORIES


def unknown():
    return {**FAILURES["early-stop"], "id": "x", "kind": "something_else", "seen": "Something went wrong."}


def test_what_no_rule_decides_stays_unclear_without_a_model():
    found = attribute(unknown())
    assert found["causes"] == [] and found["unclear"]


def test_the_model_is_asked_only_when_no_rule_decides_and_must_cite_real_rows():
    asked = []

    def answer(module, text):
        asked.append(text)
        cause = {"category": "reasoning", "confidence": "high", "why": "because"}
        return {"causes": [{**cause, "rows": [REAL, 99999]}, {**cause, "rows": [88888]}], "unclear": ""}

    asker = Asker("judge", 5, fake=answer)
    attribute(FAILURES["early-stop"], asker)
    assert asked == [], "a rule had decided"
    found = attribute(unknown(), asker)
    assert [c["rows"] for c in found["causes"]] == [[REAL]], (
        "invented rows are dropped, and so is their cause"
    )
    assert "expected" not in asked[0]


def test_a_limit_on_questions_holds():
    asker = Asker("judge", 1, fake=lambda module, text: {"causes": [], "unclear": "no"})
    attribute(unknown(), asker)
    with pytest.raises(ModelUnavailable):
        attribute(unknown(), asker)


def test_an_instruction_counts_only_if_one_line_speaks_about_the_matter():
    assert instructed("a\nSay who is speaking in a quote.\nb", ["speak", "quote"])
    assert not instructed("Say who is speaking.\nCopy the quote.", ["speak", "quote"])


# --- evaluators ----------------------------------------------------------------------------------------
def test_the_frozen_traces_and_labels_have_not_changed():
    assert evaluators.main(["check"]) == 0


def test_there_are_enough_real_traces_of_each_kind():
    groups = [t["group"] for t in TRACES]
    assert len(TRACES) >= 12 and all(groups.count(g) >= 4 for g in ("good", "failed", "looks successful"))
    assert all(t["violation"] == (t["group"] != "good") for t in TRACES)


def test_rules_raise_no_false_alarm_and_find_more_than_the_outcome():
    report = evaluators.compare(TRACES, None)
    simple, rules = report["table"]["outcome only"], report["table"]["rules"]
    assert rules["false_alarms"] == [] and len(rules["missed"]) < len(simple["missed"])


def test_the_judge_never_reads_a_label_a_rule_or_a_name_of_the_run():
    for entry in TRACES:
        folder = evaluators.folder_of(entry)
        with bundle.opened(folder) as store:
            text = evaluators.shown(evaluators.Finished(store, folder, entry["turn"]))
        assert entry["reason"] not in text and entry["run"] not in text
        assert "## Request\n" in text and len(text) < 30_000


def test_the_combined_evaluator_asks_only_where_the_rules_are_silent():
    asker = Asker("judge", 40, fake=lambda m, t: {"violation": False, "reason": "fine", "confidence": "low"})
    table = evaluators.compare(TRACES, asker, 2)["table"]
    assert [x["calls"] for x in table["judge"]] == [12, 12]
    combined, rules = table["rules and judge"][0], table["rules"]
    assert combined["calls"] == 12 - int(rules["recall"].split("/")[0])
    assert combined["missed"] == rules["missed"]


def test_scores_count_the_violating_trace_as_positive():
    found = evaluators.scores({"a": True, "b": True, "c": False}, {"a": True, "b": False, "c": True})
    assert (found["precision"], found["recall"]) == ("1/2", "1/2")
    assert (found["missed"], found["false_alarms"]) == (["b"], ["c"])


def test_a_stopped_reading_goes_on_and_a_finished_one_is_never_repeated(tmp_path, monkeypatch):
    def judge(most):
        return Asker("judge", most, fake=lambda m, t: {"violation": True, "reason": "x", "confidence": "low"})

    kept, some = tmp_path / "x.readings.jsonl", TRACES[:2]
    with pytest.raises(ModelUnavailable):
        evaluators.compare(some, judge(3), 2, kept)
    rest = judge(9)
    report = evaluators.compare(some, rest, 2, kept)
    assert rest.sent == 1 and len(kept.read_text("utf-8").splitlines()) == 4
    assert report["agreement_between_readings"]["all_readings_agree"] == "2/2"

    out = tmp_path / "e.json"
    asked = []
    monkeypatch.setattr(evaluators, "Asker", lambda role, most: asked.append(role) or judge(most))
    assert evaluators.main(["run", "--judge", "--out", str(out)]) == 0
    first = out.read_text("utf-8")
    assert evaluators.main(["run", "--judge", "--out", str(out)]) == 0
    assert asked == ["judge"] and out.read_text("utf-8") == first


def test_readings_that_differ_are_counted_and_named():
    lines = [{"id": n, "judge": [{"violation": v} for v in said]} for n, said in
             (("a", (True, True, True)), ("b", (True, False, True)))]  # fmt: skip
    found = evaluators.between_readings(lines)
    assert (found["all_readings_agree"], found["pairs_of_readings_that_agree"]) == ("1/2", "4/6")
    assert list(found["differ_on"]) == ["b"]


def test_a_replaced_value_is_not_shown_as_saved_by_the_request():
    """Found in the first live readings: the value a case starts with was shown as what the run had saved."""
    entry = next(t for t in TRACES if t["id"] == "T03")
    folder = evaluators.folder_of(entry)
    with bundle.opened(folder) as store:
        case = evaluators.Finished(store, folder, entry["turn"])
        old = store.all("SELECT value FROM memory WHERE valid_to_seq IS NOT NULL")
    text = evaluators.shown(case).split("## Records that were read")[0]
    assert old and all(row["value"].strip('"') not in text for row in old)
    assert len(case.saved) == 1 and len(case.before) == 1
