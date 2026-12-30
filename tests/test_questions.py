"""An answer that leaves something open asks for it, and it does not hint at records out of reach."""

from __future__ import annotations

import pytest
from conftest import ScriptedModel, answer, call, doc, plan, reopen, scenario, step, task

from vaidh.core.scope import Scope
from vaidh.supervisor.questions import is_empty, problems
from vaidh.supervisor.values import another_hearing_day


def scope(*visibilities: str) -> Scope:
    return Scope(
        actor_id="a", org="O", matter="M", matters=frozenset({"M"}), visibilities=frozenset(visibilities)
    )


TEAM, CLIENT = scope("matter_shared", "team_internal"), scope("matter_shared")


@pytest.mark.parametrize(
    "text",
    ["Does anything remain unclear?", "Is there any further information you need?", "What else is missing?"],
)
def test_a_question_that_names_nothing_is_empty(text):
    assert is_empty(text)


@pytest.mark.parametrize(
    "text", ["Has the court confirmed the visit?", "Who holds the lease?", "Which room is it?"]
)
def test_a_question_that_names_something_is_not(text):
    assert not is_empty(text)


def test_an_answer_that_abstains_asks_for_what_is_missing():
    raw = {"outcome": "abstained", "answer": "No date is confirmed.", "clarification_questions": []}
    assert "nobody is asked" in problems(TEAM, raw)[0]
    asked = {**raw, "clarification_questions": ["Can the registry confirm the date of the visit?"]}
    assert problems(TEAM, asked) == []
    assert problems(TEAM, {**raw, "outcome": "success"}) == []


def test_a_person_outside_the_team_gets_no_hint_that_private_records_exist():
    raw = {"outcome": "success", "answer": "You asked for lawyer-private records. I cannot show them."}
    assert "nothing on it" in problems(CLIENT, raw)[0]
    assert problems(TEAM, raw) == []
    assert problems(CLIENT, {**raw, "answer": "I have nothing on that for you."}) == []


def test_the_empty_question_goes_back_once_and_is_then_left_out(run):
    empty = answer("abstained", clarification_questions=["Does anything remain unclear?"])
    model = ScriptedModel(
        planner=[plan(task("t1", call("read_document", doc_id="notice")))],
        task=[step()],
        final=[empty, empty],
    )
    result, supervisor = run(scenario(documents=[doc("notice", "The visit is not fixed yet.")]), model)
    assert result.clarification_questions == []
    store = reopen(supervisor)
    sent_back = store.all("SELECT output FROM trace WHERE kind = 'audit' AND name = 'answer_check'")
    store.close()
    assert len(sent_back) == 1 and "names nothing" in sent_back[0]["output"]


COURT = ["Notice. Issued: 8 August 2030. The hearing is listed for 20 August 2030 at 11:00."]


@pytest.mark.parametrize(
    ("text", "day"),
    [
        ("Is the hearing still on the 18th?", "the 18."),
        ("The hearing is on 22 August.", "22/8"),
        ("Is the hearing still on the 20th?", ""),
        ("The hearing is on 20 August, and I will send the papers on 10 August.", ""),
        ("I will call you on 12 August about the hearing.", ""),
        ("Nothing about it here. Lunch is on 12 August.", ""),
    ],
)
def test_only_another_day_for_the_hearing_itself_is_a_contradiction(text, day):
    assert another_hearing_day(text, COURT) == day
