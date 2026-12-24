"""What both systems share: answer checks, saved-state fields, the review step and the spare call."""

from __future__ import annotations

import json

import pytest
from conftest import (
    MATTER,
    ScriptedModel,
    answer,
    approval,
    call,
    doc,
    fact,
    inspection_event,
    plan,
    reopen,
    scenario,
    step,
    task,
    trace_of,
    turn,
)

from vaidh.core.prompts import PROMPTS_DIR, load_prompts
from vaidh.core.text import locate, normalise, search_form
from vaidh.supervisor.gateway import PROVIDER_ERROR

STRATEGIES = ("adaptive", "single")
VISIT = doc("notice", "Site visit on 20 August 2030.")
DRAFT = {
    "type": "message",
    "fields": [{"name": "text", "value": "The visit is on 20 August 2030."}],
    "source_ids": ["notice"],
}


def both(calls: list, finals: list) -> ScriptedModel:
    """The same tool calls and the same final answers, whichever system asks."""
    return ScriptedModel(
        planner=[plan(task("t1", *calls))],
        task=[step()],
        final=list(finals),
        baseline=[turn(*calls), *(turn(final=item) for item in finals)],
    )


def proposals(supervisor) -> list[dict]:
    store = reopen(supervisor)
    rows = store.all("SELECT * FROM proposals WHERE valid_to_seq IS NULL AND status = 'proposed'")
    store.close()
    return [json.loads(row["fields"]) for row in rows]


# --- needs_approval is real ------------------------------------------------------------------------
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_needs_approval_without_a_proposal_is_sent_back_and_then_saved(run, strategy):
    read = call("read_document", doc_id="notice")
    model = both([read], [answer("needs_approval"), answer("needs_approval", proposals=[DRAFT])])
    result, supervisor = run(scenario(documents=[VISIT]), model, strategy)
    assert result.outcome == "needs_approval"
    assert proposals(supervisor) == [{"text": "The visit is on 20 August 2030."}]
    sent_back = trace_of(result, "audit", "answer_check")
    assert len(sent_back) == 1 and "no proposal is waiting" in sent_back[0]["output"]["problems"][0]
    assert result.state["outbox"] == []


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_needs_approval_that_is_never_backed_is_reported_as_failed(run, strategy):
    model = both([call("read_document", doc_id="notice")], [answer("needs_approval")])
    result, supervisor = run(scenario(documents=[VISIT]), model, strategy)
    assert result.outcome == "failed" and "no proposal was saved" in result.metadata["failure"]
    assert proposals(supervisor) == []


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_success_while_a_proposal_waits_is_questioned_once(run, strategy):
    prepare = call("prepare_action", type="reminder", date="2030-08-20", source_ids="notice")
    model = both([prepare], [answer("success"), answer("needs_approval")])
    result, _ = run(scenario(documents=[VISIT]), model, strategy)
    assert result.outcome == "needs_approval"
    # The date of a saved proposal comes from the proposal, for both systems.
    assert result.facts == {"proposed_date": "2030-08-20"}


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_both_systems_withhold_an_unsupported_value(run, strategy):
    wrong = answer(facts=[fact("hearing", "2030-12-25", "notice", "Site visit on 20 August 2030")])
    model = both([call("read_document", doc_id="notice")], [wrong])
    result, _ = run(scenario(documents=[VISIT]), model, strategy)
    assert result.facts == {"hearing": None} and result.outcome == "abstained"


# --- one failed call is affordable -----------------------------------------------------------------
@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize("failing", [1, 2])
def test_small_budget_survives_one_provider_error(run, strategy, failing, monkeypatch):
    model = both([call("read_document", doc_id="notice")], [answer(evidence_ids=["notice"])])
    count = 0

    def sometimes(request):
        nonlocal count
        count += 1
        return PROVIDER_ERROR if count == failing else model(request)

    result, _ = run(scenario("Report the visit.", documents=[VISIT], max_model_calls=3), sometimes, strategy)
    assert result.outcome == "success", result.metadata["failure"]
    assert result.usage["model_calls"] == 3, "the failed call counts"


# --- the review step -------------------------------------------------------------------------------
LATER = inspection_event("costs", "A direction on costs. Nothing else is changed.")
APPROVED = {
    "documents": [VISIT],
    "approvals": [approval(["notice"], {"date": "2030-08-20"})],
    "events": [LATER],
}
APPLY = call("apply_action", action_id="visit-reminder")


def judged(material: str, quote: str = "A direction on costs", source: str = "costs") -> dict:
    return {"source_id": source, "material": material, "reason": "It is about costs.", "quote": quote}


def reviewing(*steps: dict) -> ScriptedModel:
    return ScriptedModel(
        planner=[plan(task("t1", call("read_document", doc_id="notice"), APPLY))],
        task=[step(*s["tool_calls"], reviews=s["reviews"]) for s in steps] + [step()],
        final=[answer("success"), answer("abstained")],
        baseline=[turn(APPLY), *steps, turn(final=answer("success")), turn(final=answer("abstained"))],
    )


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_review_as_not_material_lets_the_approved_write_through(run, strategy):
    model = reviewing(turn(call("read_document", doc_id="costs")), {**turn(APPLY), "reviews": [judged("no")]})
    result, supervisor = run(scenario(**APPROVED), model, strategy)
    assert result.state["calendar"] == {"visit-reminder": "2030-08-20"}
    store = reopen(supervisor)
    saved = store.all("SELECT * FROM reviews")
    store.close()
    assert [(r["material"], r["quote"]) for r in saved] == [(0, "A direction on costs")]


@pytest.mark.parametrize(
    ("review", "expected"),
    [
        (judged("yes"), "newer_source_material"),
        (judged("no", quote="words that are not there"), "newer_source_unreviewed"),
        (None, "newer_source_unreviewed"),
    ],
)
def test_nothing_but_a_completed_not_material_review_clears_the_block(gateway, review, expected):
    s = gateway(scenario(**{**APPROVED, "events": []}))
    s.store.record_event("document_added", {})
    s._add_document(LATER.document)
    s.ask("read_document", doc_id="costs")
    if review:
        s.review(**review)
    refused = s.ask("apply_action", action_id="visit-reminder")["error"]
    assert refused["code"] == expected
    assert s.store.all("SELECT * FROM calendar") == []


def test_review_needs_the_whole_text_to_have_been_read(gateway):
    long = doc("costs", "A direction on costs. " + "More about costs. " * 600)
    s = gateway(scenario(**{**APPROVED, "events": []}))
    s.store.record_event("document_added", {})
    s._add_document(long)
    assert s.review(**judged("no"))["error"]["code"] == "not_read"
    s.ask("search_documents", query="costs")
    s.ask("read_document", doc_id="costs")
    assert s.review(**judged("no"))["error"]["code"] == "not_read", "only the first page was read"
    s.ask("read_document", doc_id="costs", offset="6000")
    assert s.review(**judged("no"))["ok"]
    assert s.ask("apply_action", action_id="visit-reminder")["ok"]


def test_reading_in_one_request_does_not_count_for_another(gateway):
    s = gateway(scenario(**{**APPROVED, "events": []}))
    s.store.record_event("document_added", {})
    s._add_document(LATER.document)
    s.ask("read_document", doc_id="costs")
    s.gateway.begin(5, s.gateway.scope, checks_answers=False)
    assert s.review(**judged("no"))["error"]["code"] == "not_read"


def test_review_by_someone_who_may_not_execute_is_refused(gateway):
    s = gateway(scenario(**{**APPROVED, "events": []}))
    s.store.record_event("document_added", {})
    s._add_document(LATER.document)
    s.gateway.scope = s.gateway.scope.model_copy(update={"may_execute": False})
    s.ask("read_document", doc_id="costs")
    assert s.review(**judged("no"))["error"]["code"] == "not_allowed"


def test_approval_given_after_a_material_review_allows_the_write(gateway):
    s = gateway(scenario(**{**APPROVED, "events": []}))
    s.store.record_event("document_added", {})
    s._add_document(LATER.document)
    s.ask("read_document", doc_id="costs")
    s.review(**judged("yes"))
    s.store.record_event("approval_added", {})
    s._approve(approval(["notice"], {"date": "2030-08-20"}, approval_id="second"))
    assert s.ask("apply_action", action_id="visit-reminder")["ok"]


def test_a_block_by_a_hidden_record_does_not_name_it(gateway):
    s = gateway(scenario(**{**APPROVED, "events": []}))
    s.store.record_event("document_added", {})
    s._add_document(doc("sealed-advice", "Counsel's view.", visibility="lawyer_private"))
    reply = s.ask("apply_action", action_id="visit-reminder")
    assert reply["error"]["code"] == "newer_source_unreviewed"
    assert "sealed" not in json.dumps(reply)
    assert s.review(**judged("no", "Counsel's view", "sealed-advice"))["error"]["code"] == "not_found"


# --- the same words for both -----------------------------------------------------------------------
def test_output_rules_are_identical_text_in_both_systems():
    prompts = load_prompts()
    for part in ("common", "answer"):
        text = (PROMPTS_DIR / f"{part}.md").read_text(encoding="utf-8").strip()
        assert text in prompts["final"].text and text in prompts["baseline"].text
    outcomes = "- needs_approval: a requested action was not carried out"
    assert prompts["final"].text.count(outcomes) == prompts["baseline"].text.count(outcomes) == 1


# --- raw and normalised text -----------------------------------------------------------------------
def test_ligatures_are_searched_plain_and_quoted_raw(gateway):
    raw = "The certi\ufb01cate was \ufb01led\n  on 3 May 2030 \u2014 by hand."
    start, end = locate("certificate was filed on 3 May 2030 - by", raw) or (0, 0)
    assert raw[start:end] == "certi\ufb01cate was \ufb01led\n  on 3 May 2030 \u2014 by"
    assert normalise(raw).startswith("The certificate was filed on 3 May")
    assert "certificate" in search_form(raw) and locate("certificates", raw) is None
    s = gateway(scenario(documents=[doc("paper", raw)]))
    found = s.ask("search_documents", query="certificate filed")["result"]["matches"]
    assert [m["doc_id"] for m in found] == ["paper"]
    saved = s.ask(
        "write_memory", key="served", value="3 May 2030", source_id="paper", quote="filed on 3 May 2030"
    )
    assert saved["ok"]
    quote = s.store.one("SELECT quote FROM memory")["quote"]
    assert quote == "\ufb01led\n  on 3 May 2030" and quote in raw


def test_team_work_is_never_filed_as_client_facing(gateway):
    s = gateway(scenario(documents=[VISIT]))
    wide = s.gateway.scope.model_copy(update={"visibilities": frozenset({"matter_shared", "team_internal"})})
    s.gateway.scope = wide
    made = s.ask("prepare_action", type="reminder", date="2030-08-20", source_ids="notice")
    row = s.store.current("proposals", made["result"]["action_id"])
    assert (row["visibility"], row["matter"]) == ("team_internal", MATTER)
