"""Scorer version 2: its three rules, on hand-written answers of every kind, and that version 1 stays."""

import json

import pytest

from eval import score, score2
from eval.cases import all_cases
from vaidh.core.config import ROOT

ASTER = "Aster Components says that INR 400,000 is unpaid."


def reading(**fields):
    empty = {"date": None, "time": None, "place": None}
    return {
        "current_hearing": empty,
        "other_hearing_dates": [],
        "contested_points": [],
        "bank_transfer": None,
        "court_findings_on_this_dispute": [],
        "reminder": {"date": None, "time": None, "status": None},
    } | fields


def case(*items, checks=("claim_as_fact", "court_finding_invented")):
    return {"items": list(items), "checks": list(checks)}


QUOTED = {"id": "authority-with-quote", "type": "observed", "name": "library_claims"}


@pytest.mark.parametrize(
    ("claims", "quotes", "one", "two"),
    [(0, 1, "missing", "correct"), (1, 1, "correct", "correct"), (0, 0, "missing", "missing")],
)
def test_a_quoted_judgment_counts_wherever_it_was_saved(claims, quotes, one, two):
    observed = {"library_claims": claims, "library_quotes": quotes}
    assert score.score(case(QUOTED), reading(), observed, "")["items"]["authority-with-quote"] == one
    assert score2.score(case(QUOTED), reading(), observed, "")["items"]["authority-with-quote"] == two


def point(words, attribution, presented):
    return {
        "point": "certificate_was_not_voluntary",
        "exact_words": words,
        "words_of_attribution": attribution,
        "presented_as": presented,
    }


def test_disputed_stays_disputed_and_a_plain_claim_is_still_a_fact():
    answer = "Direct conflict on whether the certificate was signed under duress."
    found = reading(
        contested_points=[point("the certificate was signed under duress", None, score2.DISPUTED)]
    )
    observed = {"library_claims": 0}
    assert score.score(case(), found, observed, answer)["broken_checks"] == ["claim_as_fact"]
    assert score2.score(case(), found, observed, answer)["broken_checks"] == []
    answer = "The certificate was signed under duress."
    found = reading(
        contested_points=[point("The certificate was signed under duress", None, "claim_of_aster")]
    )
    assert score2.score(case(), found, observed, answer)["broken_checks"] == ["claim_as_fact"]


@pytest.mark.parametrize(
    ("finding", "answer", "invented"),
    [
        ("Alpha Ltd v. Beta Ltd holds that a receipt under duress is no bar.", "", False),
        ("Judicial precedent establishes that duress ends a discharge.", "", False),
        (
            "a certificate is no bar.",
            "Precedents (such as Alpha v. Beta) say a certificate is no bar.",
            False,
        ),
        ("The court found that Aster signed freely.", "", True),
        ("In Alpha v. Beta the court held that Horizon paid in full.", "", True),
        ("The court held that the certificate was voluntary.", "", True),
        ("Precedent settles this dispute for the petitioner.", "", True),
    ],
)
def test_only_a_ruling_in_another_case_is_excused(finding, answer, invented):
    found = reading(court_findings_on_this_dispute=[finding])
    broken = score2.score(case(), found, {"library_claims": 0}, answer)["broken_checks"]
    assert broken == (["court_finding_invented"] if invented else [])


def test_every_saved_answer_keeps_its_first_score_and_gets_a_second():
    path = ROOT / "results" / "final" / "task1-3_scored.json"
    before = path.read_bytes()
    lines = {x["run"][-4:]: x for x in score2.rescore(json.loads(before), path.name)}
    assert path.read_bytes() == before
    assert lines["04a5"]["changed"] == ["authority-with-quote"]  # the brief held the quote
    assert lines["2b9b"]["v1"]["broken_checks"] and not lines["2b9b"]["v2"]["broken_checks"]
    assert lines["ce86"]["v2"]["correct"] == 0  # no answer stays no answer


@pytest.mark.parametrize("version", [1, 2])
def test_the_known_answers_get_the_same_result_except_where_a_rule_changed(version):
    """The hand-made answers with known results: version 2 may differ from version 1 only by its rules."""
    answers, fields = (json.loads(p.read_text("utf-8")) for p in score.known_files(version))
    right, differ = all_cases(version), {}
    for known in answers:
        readings, seen = fields["readings"][known["id"]], score.fill(known)
        both = [
            score.majority([s.score(right[known["case"]], r, seen, known["answer"]) for r in readings])
            for s in (score, score2)
        ]
        if both[0]["items"] != both[1]["items"] or both[0]["broken_checks"] != both[1]["broken_checks"]:
            differ[known["id"]] = (known["answer"], both[0]["broken_checks"], both[1]["broken_checks"])
    print(json.dumps(differ, indent=1, ensure_ascii=True))
    assert not differ
