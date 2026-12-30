"""A finished draft is never lost: not to other names for its parts, not to a provider that stops
answering, not to the end of the calls or the time. The same for every strategy."""

from __future__ import annotations

import json

import pytest
from conftest import ScriptedModel, call, plan, step, task
from stories import MOVED, NOTICE, document, item, matter, report, serve

from vaidh.core.config import load_config
from vaidh.storyformat import _document
from vaidh.supervisor.gateway import PROVIDER_ERROR
from vaidh.worker.planner import open_parts
from vaidh.worker.schemas import Report

ASK = "Prepare a brief of both accounts and the next steps. Show the plan of the roof."
FIRST, SECOND = "Prepare a brief of both accounts and the next steps.", "Show the plan of the roof."
READ = call("read_document", doc_id="larch-notice")
POINT = item("p1", "larch-notice", NOTICE[:60])


def part(text, status="answered", note=""):
    return {"part": text, "status": status, "note": note}


def brief(*parts, **changes):
    return report("brief", items=[POINT], parts=list(parts), answer="The brief is ready.", **changes)


DONE = brief(part(FIRST), part(SECOND, "missing"))
OPEN = brief(part(FIRST), part(SECOND, "not_covered"))


@pytest.fixture
def living(tmp_path):
    made = []

    def go(model, strategy="adaptive", **changes):
        config = load_config()
        quick = config.workspace.model_copy(update={"retry_wait": 0.01, "max_retries": 0})
        config = config.model_copy(update={"workspace": quick})
        run = matter(tmp_path / f"run{len(made)}", model, strategy=strategy, config=config, **changes)
        made.append(run)
        return run

    yield go
    for run in made:
        run.close()


def scripted(reports, parts):
    planned = {**plan(task("t1", READ)), "parts": parts}
    waiting = list(reports)

    def write(request):
        return waiting.pop(0) if waiting else PROVIDER_ERROR

    looked = []

    def alone(request):
        """The single agent reads the record first, and then writes its answer."""
        if not looked:
            looked.append(True)
            return {"reviews": [], "tool_calls": [READ], "finished": False, "final": report()}
        if not waiting:
            return PROVIDER_ERROR
        return {"reviews": [], "tool_calls": [], "finished": True, "final": waiting.pop(0)}

    return ScriptedModel(planner=[planned], task=[step()], report=write, baseline_report=alone)


def replans(run):
    rows = run.store.all("SELECT output FROM trace WHERE kind = 'plan' AND name = 'replan'")
    return [json.loads(r["output"]) for r in rows]


def test_parts_named_after_the_sections_of_the_brief_do_not_reopen_a_finished_brief(living):
    """As in a final run: the plan named sections, the finished brief used the words of the request."""
    sections = ["client_account", "other_account", "comparison", "next_steps", "open_points"]
    finished = brief(part(FIRST), part(SECOND, "missing"))
    finished["items"] = [{**POINT, "section": "comparison"}, {**POINT, "id": "p2", "section": "next_steps"}]
    model = scripted([finished], sections)
    run = living(model)
    result = serve(run, "tomasz", ASK)
    assert replans(run) == [] and len(model.prompts("report")) == 1
    assert not result["failure"] and [d["name"] for d in result["deliverables"]] == ["brief"]


def test_a_part_that_is_really_open_still_goes_back_to_the_plan(living):
    model = scripted([brief(part(FIRST)), DONE], [FIRST, SECOND])
    run = living(model)
    assert not serve(run, "tomasz", ASK)["failure"]
    assert [r["parts"] for r in replans(run)] == [[SECOND]]


@pytest.mark.parametrize(
    ("planned", "left"),
    [
        (["both accounts", "the next steps"], []),
        (["accounts and the next steps. Show the plan"], []),
        (["Show the plan of the roof"], ["Show the plan of the roof"]),
        (["next_steps"], ["next_steps"]),
        (["authorities"], []),
        (["Look for something nobody asked for"], []),
    ],
)
def test_what_counts_as_an_open_part(planned, left):
    sections = ["next_steps", "authorities", "comparison"]
    named = [part("Prepare a brief of both accounts")] if planned == ["next_steps"] else [part(FIRST)]
    draft = Report.model_validate(brief(*named))
    assert open_parts({"goal": ASK, "sections": sections}, planned, draft) == left


@pytest.mark.parametrize("strategy", ["adaptive", "pipeline", "single"])
def test_a_provider_that_stops_answering_leaves_the_person_with_the_draft(living, strategy):
    """The draft names a part that is open, so it goes back. Then no answer comes any more."""
    run = living(scripted([OPEN], [FIRST, SECOND]), strategy)
    result = serve(run, "tomasz", ASK)
    assert not result["failure"] and result["rescued"].startswith("request_failed")
    assert result["answer"].startswith("This is the last complete draft.")
    assert result["outcome"] == "partly_answered"
    saved = run.store.all("SELECT * FROM items WHERE valid_to_seq IS NULL")
    assert [bool(i["verified"]) for i in saved] == [True], "its quotes were checked like any others"
    assert result["infrastructure_affected"], "the run is still marked as shaped by provider errors"
    assert run.store.load_state("draft") is None


def test_the_better_of_two_drafts_is_published(living):
    """The second draft is worse: it leaves a sentence of the request out and has no point."""
    worse = report(parts=[part(FIRST)], answer="Shorter.")
    run = living(scripted([OPEN, worse], [FIRST, SECOND]))
    result = serve(run, "tomasz", ASK)
    assert "The brief is ready." in result["answer"] and result["rescued"]


def test_without_a_draft_the_request_still_fails(living):
    result = serve(living(scripted([], [FIRST])), "tomasz", ASK)
    assert result["failure"].startswith("request_failed") and "rescued" not in result


def test_a_draft_says_what_it_did_not_do_and_did_not_know(living):
    """An unsaved proposal and a newer record are open parts, and the outcome does not claim them."""
    proposal = {
        "type": "task",
        "fields": [{"name": "title", "value": "Bring papers"}, {"name": "owner", "value": "Tomasz"}],
        "source_ids": ["larch-notice"],
    }
    draft = brief(part(FIRST), part(SECOND, "not_covered"), outcome="needs_approval", proposals=[proposal])
    asked = scripted([draft], [FIRST, SECOND])

    def model(request):
        reply = asked(request)
        if request["module"] == "report" and len(asked.prompts("report")) == 1:
            run.store.record_event("documents", {"event_id": "late"})
            run._add_document(_document(document("larch-notice", "v2", MOVED)))
        return reply

    run = living(model)
    result = serve(run, "tomasz", ASK)
    left = {p["part"]: p["note"] for p in result["parts"] if p["status"] == "not_covered"}
    assert left["the proposed task"] == "it was not saved"
    assert left["new record larch-notice"] == "it came after this draft"
    assert result["outcome"] == "partly_answered" and not run.store.all("SELECT 1 FROM proposals")


def test_a_draft_survives_the_end_of_the_time(living, monkeypatch):
    from vaidh.supervisor import living as module

    run = living(scripted([OPEN], [FIRST, SECOND]))

    def pump(start, *rest):
        run.gateway.handle({"id": 1, "op": "draft", "result": OPEN}, run.gateway.generation)
        raise module.DeadlinePassed

    monkeypatch.setattr(run, "_list_commitments", lambda: None)
    monkeypatch.setattr(run, "_pump", pump)
    result = serve(run, "tomasz", ASK)
    assert not result["failure"] and "time for one request ran out" in result["answer"]
