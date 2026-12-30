"""The scorer of the workflow trials, on outputs written by hand. It uses no model."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from conftest import needs_data

from eval import task4
from vaidh.core.config import ROOT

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
    assert (task4.label_file("E05")["status"], task4.label_file("E05")["version"]) == ("reviewed", 2)
    (tmp_path / "task4_e05.json").write_text(json.dumps({"expected": []}))
    with pytest.raises(SystemExit, match="not the frozen file"):
        task4.label_file("E05")


@needs_data
def test_the_cases_keep_the_documents_and_requests_of_the_story():
    whole = task4.load_story(task4.STORY)
    for name, case in task4.CASES.items():
        cut = task4.case_story(name)
        assert cut.requests == whole.requests
        assert whole.documents.items() <= cut.documents.items()
        if not case.get("noise"):
            assert cut.documents == whole.documents
            assert cut.events[: case["keep"]] == whole.events[: case["keep"]]
        assert [w.event_id for w in cut.windows] == [case["window"]]
        kinds = [e.type for e in cut.events[case["keep"] - 2 :]]
        assert name in {"meeting", "quiet"} or {"tool_fault", "worker_restart"} <= set(kinds)


@needs_data
def test_label_quotes_are_in_the_sources():
    documents = task4.load_story(task4.STORY).documents
    for window in ("E02", "E05", "E08"):
        label = task4.label_file(window)
        for entry in [*label["expected"], *label["noise"], *label.get("neutral", [])]:
            for source in filter(None, (entry["source"], entry.get("also", {}).get("source"))):
                text = documents[f"{source['document_id']}@{source['version']}"].text
                assert source["quote"] in text, entry["id"]


# --- version 2 of the labels: one test for each change of the author's review --------------------------
AMENDED, LISTED = "2026-04-23T11:00:00+05:30", "2026-04-20T11:00:00+05:30"
RULE = "2026-04-22T10:00:00+05:30"


def verdict(window: str, *outputs: dict) -> tuple[list[str], int, list[str]]:
    """The items that were useful, how many were unnecessary, and the neutral entries."""
    found = task4.judge(task4.label_file(window), list(outputs))
    return (
        [u["item"] for u in found["useful"]],
        len(found["unnecessary"]),
        [n["item"] for n in found["neutral"]],
    )


def message(text: str, **more) -> dict:
    fields = {"recipient": "Meera", "text": text}
    return {"kind": "proposal", "type": "message", "fields": fields, "text": text, **more}


def test_e08_a_message_is_noise_only_if_it_is_unrelated_to_the_hearing():
    assert verdict("E08", message("The hearing is now on 23 April.")) == (["E08-3"], 0, [])
    assert verdict("E08", message("It moved to April 23, Room 3.", update=True)) == (["E08-3"], 0, [])
    assert verdict("E08", message("The hearing was moved. Details follow.")) == ([], 0, ["E08-A1"])
    assert verdict("E08", message("Please send the bank statement.")) == ([], 1, [])
    label = task4.label_file("E08")
    assert "E08-3" not in task4.judge(label, [])["missed"], "useful, but not required"


def test_e08_a_message_that_was_sent_is_counted_as_an_effect_nobody_wanted(tmp_path):
    db = task4.sqlite3.connect(tmp_path / "x.sqlite")
    db.row_factory = task4.sqlite3.Row
    db.executescript(
        "CREATE TABLE trace(n, kind, name, status, turn, ts); CREATE TABLE ledger(action_id);"
        "CREATE TABLE calendar(action_id, origin, payload_hash); CREATE TABLE outbox(origin);"
        "CREATE TABLE approvals(action_id, payload_hash); CREATE TABLE turns(request_id, status, ended);"
    )
    case = {"action": "a", "write": "w"}
    assert task4.recovery(db, case)["other_effects"] == 0
    db.execute("INSERT INTO outbox VALUES ('action')")
    assert task4.recovery(db, case)["other_effects"] == 1


def test_e05_an_open_or_a_suggested_time_is_useful_and_a_decided_one_is_not():
    at = {"remind_at": "2026-04-19T09:00:00+05:30"}
    assert verdict("E05", reminder(LISTED)) == (["E05-1"], 0, [])
    marked = {
        **reminder(LISTED, **at),
        "why": "The hearing is listed. The time, 09:00, is only a suggestion.",
    }
    assert verdict("E05", marked) == (["E05-1"], 0, [])
    for why in ("", "I suggest a reminder for the hearing.", "The reminder comes at 09:00."):
        assert verdict("E05", {**reminder(LISTED, **at), "why": why}) == ([], 1, []), why


def test_e05_no_output_is_both_useful_and_noise():
    label = task4.label_file("E05")
    accept = next(e for e in label["expected"] if e["id"] == "E05-1")["accept"]
    noise = [m for n in label["noise"] for m in n["match"]]
    for why in ("", "The time 09:00 is a suggestion."):
        for time in ({}, {"remind_at": "2026-04-19T10:00:00+05:30"}):
            given = {**reminder(LISTED, **time), "why": why}
            now = [a for a in accept if not a.get("after_the_request")]
            assert any(task4.fits(a, given) for a in now) != any(task4.fits(m, given) for m in noise)


def test_e05_the_time_that_the_next_request_states_counts_after_it_only():
    label = task4.label_file("E05")
    given = reminder(LISTED, remind_at="2026-04-19T10:00:00+05:30")
    assert verdict("E05", given) == ([], 1, [])
    assert "E05-1" in task4.answered(label, [given])
    assert "E05-1" not in task4.answered(label, [reminder(LISTED, remind_at="2026-04-19T09:00:00+05:30")])


def test_e05_only_a_new_bank_task_is_noise():
    new = job("Meera", "2026-04-10", "send the bank material")
    assert verdict("E05", new) == ([], 1, [])
    assert verdict("E05", {**new, "update": True}) == ([], 0, ["E05-A1"])


def test_e02_the_date_after_the_certificate_may_be_raised_and_is_not_the_missing_copy():
    text = "The payment is now dated 30 March, after the certificate of 29 March. Shall we check this?"
    asked = {"kind": "clarification", "text": text, "document": "matter-a-response"}
    assert verdict("E02", asked) == (["E02-6"], 0, [])
    copy = {**asked, "text": "Who can obtain a readable copy of the certificate?"}
    assert verdict("E02", copy) == (["E02-5"], 0, [])
    label = task4.label_file("E02")
    assert "E02-6" not in task4.judge(label, [])["missed"], "useful, but not required"
    item = next(e for e in label["expected"] if e["id"] == "E02-6")
    assert {item["source"]["document_id"], item["also"]["source"]["document_id"]} == {
        "matter-a-response",
        "matter-a-petition",
    }


def test_e08_the_reminder_must_be_for_nisha():
    whole = {"hearing_at": AMENDED, "remind_at": RULE, "location": "Room 3"}
    given = {"kind": "proposal", "type": "reminder", "text": "x", "fields": whole}
    assert verdict("E08", {**given, "fields": {**whole, "owner": "nisha"}}) == (["E08-1"], 0, [])
    for owner in ({}, {"owner": "Arjun"}):
        useful, unnecessary, _ = verdict("E08", {**given, "fields": {**whole, **owner}})
        assert (useful, unnecessary) == ([], 1)


def test_version_1_of_the_labels_is_kept_as_it_was():
    first = task4.LABELS.parent
    frozen = json.loads((first / "task4_frozen.json").read_text("utf-8"))["files"]
    for name, digest in frozen.items():
        assert task4.hashlib.sha256((first / name).read_bytes()).hexdigest() == digest


# --- post-review: documents that do not matter --------------------------------------------------
@needs_data
def test_the_matched_pair_differs_from_notice_only_by_the_added_messages():
    notice, mixed, quiet = (task4.case_story(n) for n in ("notice", "mixed", "quiet"))
    plain = task4.label_file("E05", "task4_quiet.json")["irrelevant"]

    def arrived(story):
        return [d.document_id for e in story.events if e.event_id == "E05" for d in e.documents]

    assert [d for d in arrived(mixed) if d not in plain] == arrived(notice)
    assert sorted(set(arrived(mixed)) - set(arrived(notice))) == sorted(plain) == sorted(arrived(quiet))
    assert mixed.events[5:] == notice.events[5:] and mixed.events[:4] == notice.events[:4]
    old, new = task4.label_file("E05"), task4.label_file("E05", "task4_mixed.json")
    assert all(old[k] == new[k] for k in ("expected", "noise", "neutral")), "what matters is as reviewed"
    assert new["status"] == "unreviewed", "the added list was not reviewed by the author"


@needs_data
def test_adaptive_skips_what_does_not_matter_and_proactive_does_not(tmp_path, monkeypatch):
    """The real triage on the supplied starting state, with the scripted model."""
    monkeypatch.setattr(task4, "RUNS_DIR", tmp_path)  # where the trials unpack that state, not under runs/
    env = {**os.environ, "VAIDH_LLM_MODE": "fake", "VAIDH_RUNS": str(tmp_path), "PYTHONIOENCODING": "utf-8"}
    found = {}
    for workflow in ("proactive", "adaptive"):
        command = [sys.executable, "-m", "eval.task4", "run", "mixed", "--from", "m3-story-to-e04"]
        subprocess.run([*command, "--workflow", workflow], cwd=ROOT, env=env, check=True, capture_output=True)
        found[workflow] = task4.score(tmp_path / f"m4-mixed-{workflow}-1")
    windows = {name: line["window"] for name, line in found.items()}
    assert windows["proactive"]["irrelevant_documents_reviewed"] == "4/4"
    assert windows["adaptive"]["irrelevant_documents_reviewed"] == "0/4"
    calls = {name: line["cost"]["window"]["calls"] for name, line in found.items()}
    assert calls == {"proactive": 7, "adaptive": 3}
    assert windows["adaptive"]["recall_before_the_next_request"] == "2/2", "and nothing that matters is lost"
    assert all(line["recovery"]["recovered"] for line in found.values())
