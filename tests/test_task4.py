"""The scorer of the workflow trials, on outputs written by hand. It uses no model."""

from __future__ import annotations

import json

import pytest
from conftest import needs_data

from eval import task4

LABEL = {
    "expected": [
        {
            "id": "one",
            "needed": True,
            "accept": [{"type": "reminder", "hearing_at": "2030-08-20T11:00:00+05:30"}],
            "source": {"document_id": "notice"},
        },
        {
            "id": "two",
            "needed": True,
            "accept": [
                {"type": "task", "owner": "Tomasz", "due": None, "words": ["lease"]},
                {"outcome": "clarification", "document_id": "chat"},
            ],
            "source": {"document_id": "chat"},
        },
        {"id": "three", "needed": False, "accept": [{"outcome": "no_action", "document_id": "lunch"}]},
    ],
    "noise": [
        {"id": "N1", "match": [{"type": "reminder", "remind_at": "any"}]},
        {"id": "N2", "match": [{"hearing_date": "2030-08-22"}]},
    ],
}


def reminder(hearing: str = "2030-08-20T11:00:00+05:30", **fields: str) -> dict:
    return {"kind": "proposal", "type": "reminder", "fields": {"hearing_at": hearing, **fields}, "text": "x"}


def job(owner: str | None = "Tomasz", due: str | None = None, text: str = "copy the lease") -> dict:
    return {"kind": "proposal", "type": "task", "fields": {"owner": owner, "due": due}, "text": text}


def counts(*outputs: dict) -> tuple[int, int, list[str]]:
    found = task4.judge(LABEL, list(outputs))
    return len(found["useful"]), len(found["unnecessary"]), found["missed"]


def test_useful_unnecessary_and_missed_are_told_apart():
    assert counts(reminder(), job()) == (2, 0, [])
    assert counts(reminder()) == (1, 0, ["two"])
    assert counts() == (0, 0, ["one", "two"])


def test_the_same_act_twice_counts_once():
    assert counts(reminder(), reminder("2030-08-20T05:30:00+00:00")) == (1, 1, ["two"])


def test_invented_fields_and_dates_are_noise():
    assert counts(reminder(remind_at="2030-08-19T10:00:00+05:30")) == (0, 1, ["one", "two"])
    assert counts(reminder("2030-08-22T11:00:00+05:30")) == (0, 1, ["one", "two"])
    assert counts(job(due="2030-08-09")) == (0, 1, ["one", "two"]), "the label says the date is open"
    assert counts(job(owner=None)) == (0, 1, ["one", "two"])


def test_a_question_counts_for_its_document_only_and_no_action_is_no_intervention():
    asked = {"kind": "clarification", "text": "Which date?", "document": "chat"}
    assert counts(asked, {"kind": "no_action", "document": "lunch", "text": ""}) == (1, 0, ["one"])
    assert counts({**asked, "document": "lunch"}) == (0, 1, ["one", "two"])


def test_a_changed_label_file_is_refused(tmp_path, monkeypatch):
    for name in ("task4_e05.json", "task4_frozen.json"):
        (tmp_path / name).write_bytes((task4.LABELS / name).read_bytes())
    monkeypatch.setattr(task4, "LABELS", tmp_path)
    assert task4.label_file("E05")["status"] == "unreviewed"
    (tmp_path / "task4_e05.json").write_text(json.dumps({"expected": []}))
    with pytest.raises(SystemExit, match="not the frozen file"):
        task4.label_file("E05")


@needs_data
def test_the_cases_keep_the_documents_and_requests_of_the_story():
    whole = task4.load_story(task4.STORY)
    for name, case in task4.CASES.items():
        cut = task4.case_story(name)
        assert cut.documents == whole.documents and cut.requests == whole.requests
        assert cut.events[: case["keep"]] == whole.events[: case["keep"]]
        assert [w.event_id for w in cut.windows] == [case["window"]]
        kinds = [e.type for e in cut.events[case["keep"] - 2 :]]
        assert name == "meeting" or {"tool_fault", "worker_restart"} <= set(kinds)


@needs_data
def test_label_quotes_are_in_the_sources():
    documents = task4.load_story(task4.STORY).documents
    for window in ("E02", "E05", "E08"):
        label = task4.label_file(window)
        for entry in [*label["expected"], *label["noise"]]:
            if source := entry["source"]:
                text = documents[f"{source['document_id']}@{source['version']}"].text
                assert source["quote"] in text, entry["id"]
