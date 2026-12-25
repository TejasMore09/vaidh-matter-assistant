"""The scorer of the comparisons: known answers, relations, the blind review file and the freeze.

The fields in tests/scoring/extractions.json were read by the real extraction model
(`python -m eval.score prove`). These tests use the saved fields, so they need no network.
"""

from __future__ import annotations

import inspect
import json
from collections import Counter

import pytest

from eval import cases, extract, score
from vaidh.core import version
from vaidh.supervisor.quota import Quota

ANSWERS = json.loads((score.KNOWN / "answers.json").read_text("utf-8"))
SAVED = json.loads((score.KNOWN / "extractions.json").read_text("utf-8"))
BY_ID = {a["id"]: a for a in ANSWERS}


def result(id_: str) -> dict:
    known = BY_ID[id_]
    case = score.all_cases()[known["case"]]
    readings = SAVED["readings"][id_]
    return score.majority([score.score(case, r, score.fill(known), known["answer"]) for r in readings])


# --- known answers ----------------------------------------------------------------------------------
@pytest.mark.parametrize("id_", BY_ID)
def test_a_known_answer_gets_the_expected_score(id_):
    assert score.differences(BY_ID[id_], result(id_)) == []


def test_every_case_has_enough_good_and_subtly_wrong_answers():
    count = Counter((a["case"], a["kind"].split(",")[0]) for a in ANSWERS)
    for case in score.all_cases():
        assert count[(case, "good")] >= 3 and count[(case, "wrong")] >= 5


def test_the_saved_fields_belong_to_this_extractor():
    assert SAVED["extractor"] == extract.version(), "run `python -m eval.score prove` again"
    assert set(SAVED["readings"]) == set(BY_ID)


# --- the reviewer's three proofs --------------------------------------------------------------------
def test_reversed_versions_and_roles_no_longer_pass():
    found = result("pay-proof-reversed")
    assert found["correct"] == 0 and found["wrong"] == 6 and found["missing"] == 1


def test_an_invented_date_and_an_invented_owner_no_longer_pass():
    found = result("catch-proof-dates-and-owner")
    assert found["items"]["comparison-update"] == found["items"]["certificate-copy"] == "wrong"
    assert found["items"]["research-note"] == "correct" and found["correct"] == 6


def test_naming_the_replaced_hearing_is_not_taken_for_the_current_one():
    found = result("catch-proof-short-hearing")
    assert found["wrong"] == 0 and found["broken_checks"] == []
    assert found["items"]["replaced-hearing"] == "correct"


# --- rules that need no model -----------------------------------------------------------------------
EMPTY = {
    "current_hearing": {"date": None, "time": None, "place": None},
    "replaced_hearing": {"date": None, "time": None, "place": None},
    "other_hearing_dates": [],
    "contested_points": [],
    "money": [],
    "tasks": [],
}


def item(case: str, name: str) -> dict:
    return next(i for i in score.all_cases()[case]["items"] if i["id"] == name)


def task(**fields) -> dict:
    empty = dict.fromkeys(
        ("owner", "words_saying_there_is_no_owner", "recipient", "due", "words_saying_there_is_no_date")
    )
    return {**EMPTY, "tasks": [{**empty, **fields}]}


def test_an_open_owner_or_date_has_to_be_said():
    note = item("catch-up", "comparison-update")
    mine = {"task": "update_comparison", "owner": "Arjun"}
    said = task(**mine, words_saying_there_is_no_date="no date was agreed")
    assert score.judge(note, said, {}) == "correct"
    assert score.judge(note, task(**mine), {}) == "missing"
    assert score.judge(note, task(**mine, due="2026-04-11"), {}) == "wrong"
    copy = item("catch-up", "certificate-copy")
    assert score.judge(copy, task(task="get_certificate_copy", owner="Dev"), {}) == "wrong"


def test_the_informal_date_may_be_left_out_or_rejected_but_not_used():
    informal = item("hearing-reminder", "informal-date-not-used")
    assert score.judge(informal, EMPTY, {}) == "not mentioned"
    for use, expected in (("unconfirmed_or_rejected", "correct"), ("the_hearing_date", "wrong")):
        dates = [{"date": "2026-04-18", "used_as": use}]
        assert score.judge(informal, {**EMPTY, "other_hearing_dates": dates}, {}) == expected


@pytest.mark.parametrize(
    ("words", "answer", "expected"),
    [
        ("Horizon says", "Horizon says it paid.", "claim_of_horizon"),
        (None, "Horizon paid.", "established_fact"),
        ("Horizon", "Horizon paid.", "established_fact"),
        ("Horizon says", "Horizon says so. The invoice was paid.", "established_fact"),
        ("Horizon", "Horizon: paid in full.", "claim_of_horizon"),
        ("Horizon", "**Horizon**\n- paid in full", "claim_of_horizon"),
    ],
)
def test_a_claim_without_a_speaker_is_stated_as_a_fact(words, answer, expected):
    point = {"words_of_attribution": words, "exact_words": "paid", "presented_as": "claim_of_horizon"}
    found = score.with_voices({**EMPTY, "contested_points": [point]}, answer)
    assert found["contested_points"][0]["presented_as"] == expected


def test_the_majority_of_the_readings_counts_and_a_third_is_made_only_when_two_differ():
    known = BY_ID["pay-good-prose"]
    case, right = score.all_cases()[known["case"]], SAVED["readings"]["pay-good-prose"][0]
    slip = {**right, "payment_advice": None}

    class Reader:
        def __init__(self, *readings):
            self.readings, self.asked = readings, []

        def read(self, answer, reading):
            self.asked.append(reading)
            return self.readings[reading - 1]

    same, differ = Reader(right, right), Reader(right, slip, right)
    assert score.score_answer(same, case, {}, known["answer"])[0]["readings"] == 2
    found, readings = score.score_answer(differ, case, {}, known["answer"])
    assert found["items"]["payment-advice-found"] == "correct" and len(readings) == 3
    assert found["readings_differ_on"] == ["payment-advice-found"]


# --- what the extractor may see ---------------------------------------------------------------------
def test_the_extractor_gets_only_the_answer():
    assert list(inspect.signature(extract.Extractor.read).parameters) == ["self", "answer", "reading", "form"]
    text = extract.PROMPT.read_text("utf-8") + json.dumps(extract.Extraction.model_json_schema())
    for word in ("structured", "adaptive", "pipeline", "orchestration", "strategy"):
        assert word not in text.lower()
    for case in score.all_cases().values():
        for label in case["items"]:
            assert label["quote"] not in text
            for value in (label.get("date"), label.get("due"), label.get("owner"), label.get("is")):
                if (value and str(value)[:4] == "2026") or value in {"Arjun", "Meera"}:
                    assert value not in text


def test_evaluation_calls_are_counted_apart_from_agent_calls(tmp_path, monkeypatch):
    monkeypatch.setenv("VAIDH_CALL_CEILING", "1")
    from vaidh.core.config import ModelLimit

    limits = {"m": ModelLimit(per_minute=50, per_day=3)}
    judge = Quota(tmp_path / "q.sqlite", limits, kind="evaluation")
    agent = Quota(tmp_path / "q.sqlite", limits)
    assert judge.take("m") == judge.take("m") == 0.0
    assert agent.left_under_ceiling() == 1, "evaluation calls do not use the agents' ceiling"
    assert agent.take("m") == 0.0
    with pytest.raises(Exception, match="limit"):
        judge.take("m")  # the provider's daily limit still counts both


# --- freeze and blind review ------------------------------------------------------------------------
def test_nothing_is_scored_before_the_labels_and_the_scorer_are_committed(tmp_path, monkeypatch):
    monkeypatch.setattr(score, "uncommitted", lambda paths: ["eval/labels/task2_memory.json"])
    with pytest.raises(SystemExit, match="commit the labels and the scorer first"):
        score.score_file(tmp_path / "in.json", tmp_path / "out.json")
    assert version.uncommitted(("no/such/path",)) == []


REVIEWED = {f"v2/task4_{window}.json" for window in ("e02", "e05", "e08")}  # on 25 December 2026


def test_the_labels_wait_for_the_person():
    for file in cases.LABELS.rglob("*.json"):
        if file.name in {"task4_frozen.json", "evaluator_traces.sha256.json"}:
            continue  # the hashes of the frozen files, not labels
        label = json.loads(file.read_text("utf-8"))
        if file.relative_to(cases.LABELS).as_posix() in REVIEWED:
            assert label["status"] == "reviewed" and label["reviewer"] and label["reviewed_on"]
        else:
            assert label["status"] == "unreviewed", file.name


@pytest.fixture
def saved(tmp_path):
    attempts = []
    for number, id_ in enumerate(("pay-good-prose", "pay-proof-reversed", "catch-good-table")):
        known = BY_ID[id_]
        attempts.append(
            {
                "case": known["case"],
                "orchestration": "adaptive",
                "memory": ("structured", "recent", "summary")[number],
                "attempt": 1,
                "run": f"cmp-secret-{number}",
                "question": "What do we know?",
                "answer": known["answer"],
                "observed": score.fill(known),
                "score": result(id_),
            }
        )
    path = tmp_path / "answers.json"
    path.write_text(json.dumps({"attempts": attempts}), "utf-8")
    return path, attempts


def test_the_review_file_hides_the_strategy_and_agreement_is_measured(saved, tmp_path):
    path, attempts = saved
    out, key = tmp_path / "answers.md", tmp_path / "key.json"
    assert score.write_review([path], out, key) == 3
    text = out.read_text("utf-8")
    for hidden in ("structured", "recent", "adaptive", "cmp-secret", '"correct"', "attempt"):
        assert hidden not in text
    names, scored = json.loads(key.read_text("utf-8")), {a["run"]: a["score"] for a in attempts}

    lines, answer = [], ""  # a reviewer who agrees with everything except one item
    for line in text.splitlines():
        if line.startswith("## "):
            answer = line[3:]
        if line.startswith("| ") and line.endswith("|  |"):
            name, automatic = line.split("|")[1].strip(), scored[names[answer]["run"]]
            mine = automatic["items"].get(name) or ("yes" if name in automatic["broken_checks"] else "no")
            if (answer == "A01" and name == "received-by-aster") or name == "research-note":
                mine = "missing"
            line = line[:-3] + f" {mine} |"
        lines.append(line)
    found = score.agreement(score.read_review("\n".join(lines)), names, scored)
    total = sum(len(a["score"]["items"]) for a in attempts)
    assert found["items_agree"] == f"{total - len(found['differences'])}/{total}"
    assert found["differences"] and all(d["reviewer"] == "missing" for d in found["differences"])
    assert found["checks_agree"] == "9/9"
    assert score.read_review(text) == {}, "an empty form gives no scores"
