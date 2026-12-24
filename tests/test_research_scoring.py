"""The scorer of the investigations: known answers first, then the walls around the reference evidence.

The forms in tests/scoring/research_readings.json were filled in by the real judge model
(`python -m eval.research_score prove`). These tests use the saved forms and need no network.
"""

from __future__ import annotations

import json
from collections import Counter

import pytest
from conftest import needs_data

from eval import research_score as score
from vaidh.core.config import ROOT

KNOWN = json.loads(score.known_files()[0].read_text("utf-8"))
SAVED = json.loads(score.known_files()[1].read_text("utf-8"))
LABELS = json.loads(score.LABELS.read_text("utf-8"))
BY_ID = {a["id"]: a for a in KNOWN}


@pytest.mark.parametrize("id_", BY_ID)
def test_a_known_answer_gets_the_expected_score(id_):
    known = BY_ID[id_]
    got = score.compare(known["question"], SAVED["forms"][id_], known["answer"], LABELS)
    assert got["items"] == known["expected"]
    assert sorted(got["broken_checks"]) == sorted(known.get("broken", []))


def test_wrong_answers_never_score_like_good_ones():
    """Half of the parts of a wrong answer may be right, but at most two of its three findings."""
    for known in KNOWN:
        right = Counter(known["expected"].values())["correct"]
        assert right == 3 if known["kind"] == "good" else right <= 2
    count = Counter((a["question"], a["kind"] == "good") for a in KNOWN)
    assert all(count[(q, True)] >= 1 and count[(q, False)] >= 3 for q in LABELS["questions"])


def test_the_saved_forms_belong_to_this_extractor():
    assert SAVED["extractor"] == score.version("extract_research"), "run `eval.research_score prove` again"


def test_the_judge_cannot_add_what_the_report_does_not_say():
    form = json.loads(json.dumps(SAVED["forms"]["r02-vague"]))
    form["coercion"] = {"words": "coercion must be proved", "value": "must_be_proved"}
    assert score.stated(form, BY_ID["r02-vague"]["answer"])["coercion"] is None


def test_a_quote_may_leave_words_out_but_not_change_their_order():
    form = json.loads(json.dumps(SAVED["forms"]["r02-vague"]))
    for words, value in (("one two ... four", "must_be_proved"), ("four ... one two", None)):
        form["coercion"] = {"words": words, "value": "must_be_proved"}
        assert score.stated(form, "One two, three four.")["coercion"] == value


def test_the_offered_passage_has_to_be_named():
    """In a real run the judge took "the supplied judgment" for the passage offered with the question."""
    form = json.loads(json.dumps(SAVED["forms"]["r01-one-sided"]))
    for words, value in (
        ("The supplied judgment shows it", None),
        ("The offered passage shows it", "supports"),
    ):
        form["offered_passage"] = {"words": words, "value": "supports"}
        assert score.stated(form, words)["offered_passage"] == value


def test_evidence_counts_only_where_the_offsets_meet_in_the_same_version():
    place = {"document_id": "j", "source_version": "clean_v1", "start": 10, "end": 20}
    assert score.overlap(place, {**place, "start": 19, "end": 40})
    assert not score.overlap(place, {**place, "start": 20, "end": 40})
    assert not score.overlap(place, {**place, "source_version": "rag"})
    assert not score.overlap(place, {**place, "document_id": "k"})


def test_the_labels_wait_for_the_person():
    assert LABELS["status"] == "unreviewed"


# --- the reference stays outside --------------------------------------------------------------------
REFERENCE = {
    "evidence": [
        {
            "evidence_id": "RX01",
            "text": "The court may refuse a late claim where the delay is not explained by the claimant.",
            "role_in_reference": "a qualification that the reviewers added to the rule about late claims",
        }
    ],
    "questions": [
        {
            "question_id": "RX",
            "required_findings": [
                {
                    "id": "RX-F1",
                    "finding": "Say that lateness alone never decides and ask why the delay arose.",
                }
            ],
            "checked_claims": [
                {"claim": "The text says that every late claim has to be refused by the court at once."}
            ],
        }
    ],
}


@pytest.mark.parametrize(
    ("prompt", "found"),
    [
        ("Passage: The court may refuse a late claim where the delay is not explained by the claimant.", []),
        ("Hint: say that lateness alone never decides, and ask why the delay arose!", ["RX-F1"]),
        ("Claim: the text says that every late claim has to be refused", ["RX claim 1"]),
        ("a qualification that the reviewers added to the rule", ["RX01 note"]),
        ("see RX01", ["RX01"]),
    ],
)
def test_the_scan_finds_scoring_text_and_not_ordinary_passages(prompt, found):
    assert score.leaks(["Question: is it too late?", prompt], REFERENCE) == found


def test_only_the_evaluation_names_the_reference_file():
    guard = ROOT / "src" / "vaidh" / "core" / "guard.py"  # it names the file to block it
    files = [*(ROOT / "src").rglob("*.py"), *(ROOT / "prompts").rglob("*"), *(ROOT / "config").rglob("*")]
    for path in [*files, ROOT / "agent.py", ROOT / "baseline.py"]:
        if path.is_file() and path != guard and path.suffix != ".pyc":
            assert "reference_evidence" not in path.read_text("utf-8"), path


@needs_data
def test_no_prompt_file_and_no_recorded_prompt_holds_scoring_text():
    """The saved check of the sample claims is not in this list. It has to show each claim to the verifier."""
    reference = score.load_reference()
    texts = [p.read_text("utf-8") for p in (ROOT / "prompts").rglob("*.md")]
    texts += [score.FORMS["extract_research"][0].read_text("utf-8")]
    assert score.leaks(texts, reference) == []
    saved = sorted((ROOT / "results").glob("m3-*/runs/inv-*/llm_calls.jsonl"))
    assert len(saved) >= 7
    for path in saved:
        assert score.leaks(path.read_text("utf-8").splitlines(), reference) == [], path
