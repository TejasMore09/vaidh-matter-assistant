"""Tasks from meetings, and what an answer may say about saved state. Our own people and meetings."""

from __future__ import annotations

import json

import pytest
from stories import DOCUMENTS, document, matter, reads, report, serve

from vaidh.core.db import Store
from vaidh.supervisor import commitments, coverage, statements
from vaidh.supervisor.infrastructure import provenance

TALK = """Planning call
Call date: 3 August 2030. Speakers: Ingrid, Tomasz, Olga.

[1] Ingrid: We must send the survey to the court. Who can do it?

[2] Tomasz: I can take that.

[3] Olga: I'll bring the lease to Tomasz by 12 August. The roof photos are at home.

[4] Tomasz: Then I'll redraw the plan. We haven't fixed a day for that.

[5] Ingrid: Someone has to find the old key. We'll name a person later.

[6] Ingrid: The survey should be ready on 15 August."""
CALL = document("larch-call", "v1", TALK, kind="transcript")
QUIET = ["The roof photos are at home."]


def record(title: str, quote: str, **changes: str) -> dict[str, str]:
    base = {"id": "", "change": "new", "title": title, "quote": quote, "status": "open"}
    nobody = {"owner": "not assigned", "owner_quote": "", "due": "not agreed", "due_quote": ""}
    return {**base, **nobody, **changes}


SURVEY = record(
    "Send the survey to the court",
    "We must send the survey to the court.",
    owner="Tomasz",
    owner_quote="I can take that.",
    due="2030-08-15",
    due_quote="The survey should be ready on 15 August.",
)
LEASE = record(
    "Bring the lease to Tomasz",
    "I'll bring the lease to Tomasz by 12 August.",
    owner="Olga",
    owner_quote="I'll bring the lease to Tomasz by 12 August.",
    due="2030-08-12",
    due_quote="I'll bring the lease to Tomasz by 12 August.",
)
PLAN = record(
    "Redraw the plan",
    "Then I'll redraw the plan. We haven't fixed a day for that.",
    owner="Tomasz",
    owner_quote="Then I'll redraw the plan.",
)
KEY = record("Find the old key", "Someone has to find the old key. We'll name a person later.")
ALL = [SURVEY, LEASE, PLAN, KEY]


@pytest.fixture
def living(tmp_path):
    made = []

    def go(*lists, reports=None, documents=None, **changes):
        model = reads(reports=reports or [report()])
        model.modules["commitments"] = [{"records": x, "not_commitments": QUIET} for x in lists]
        model.modules["baseline_report"] = [
            {"reviews": [], "tool_calls": [], "finished": True, "final": r} for r in reports or [report()]
        ]
        run = matter(tmp_path / f"run{len(made)}", model, documents or [DOCUMENTS[0], CALL], **changes)
        made.append(run)
        return run, model

    yield go
    for run in made:
        run.close()


def tasks(run) -> dict[str, tuple]:
    rows = run.store.all("SELECT * FROM followups WHERE valid_to_seq IS NULL ORDER BY rowid")
    return {r["title"]: (r["owner"], r["due"]) for r in rows}


# --- one record for each task -----------------------------------------------------------------------
@pytest.mark.parametrize("strategy", ["adaptive", "pipeline", "single"])
def test_every_task_is_saved_with_its_own_words_and_open_points_stay_open(living, strategy):
    run, _ = living(ALL, strategy=strategy)
    serve(run, "tomasz", "What is open?")
    assert tasks(run) == {
        "Send the survey to the court": ("Tomasz", "2030-08-15"),
        "Bring the lease to Tomasz": ("Olga", "2030-08-12"),
        "Redraw the plan": ("Tomasz", None),
        "Find the old key": (None, None),
    }
    serve(run, "tomasz", "And now?")
    assert len(run.store.all("SELECT 1 FROM llm_calls WHERE module = 'commitments'")) == 1, "listed once"


def test_a_forgotten_task_an_invented_owner_and_a_wrong_quote_go_back_once(living):
    guess = {**PLAN, "owner": "Ingrid"}
    wrong = {**KEY, "quote": "Someone must find the silver key."}
    run, model = living([LEASE, guess, wrong], ALL)
    serve(run, "tomasz", "What is open?")
    sent = model.prompts("commitments")[1]
    for words in ("We must send the survey to the court", "takes this on", "the quote is not in the source"):
        assert words in sent
    assert len(tasks(run)) == 4


def test_what_stays_unproven_is_withheld_and_what_cannot_be_saved_is_remembered(living):
    guess = {**PLAN, "owner": "Ingrid", "due": "2030-08-20"}
    wrong = {**KEY, "quote": "Someone must find the silver key."}
    said = "The plan is Tomasz's. The tasks from the call have been recorded."
    run, _ = living([SURVEY, LEASE, guess, wrong], reports=[report(answer=said)])
    result = serve(run, "tomasz", "What is open?")
    assert tasks(run)["Redraw the plan"] == (None, None) and "Find the old key" not in tasks(run)
    assert "have been recorded" not in result["answer"]
    assert "Listed in larch-call but not saved: Find the old key." in result["answer"]


REQUESTS = """[1] Ingrid: Please have the cost list ready by 9 August.

[2] Tomasz: {reply}

[3] Ingrid: We need a clean copy of the floor plan. Do we know who has it?

[4] Olga: Yes. My neighbour asked about it too."""


@pytest.mark.parametrize(
    ("reply", "owner"),
    [
        ("Yes. I'll bring coffee as well.", "Tomasz"),
        ("Sure, no problem.", "Tomasz"),
        ("Yes, but not before September.", None),
        ("The old list is in the drawer.", None),
        ("Who is Yes Limited?", None),
    ],
)
def test_a_plain_yes_to_the_request_just_before_it_makes_an_owner(reply, owner):
    text = REQUESTS.format(reply=reply)
    item = {"owner": "Tomasz", "quote": "Please have the cost list ready by 9 August.", "owner_quote": "Yes."}
    assert (commitments._owner(text, item) or (None,))[0] == owner
    assert commitments._owner(text, {**item, "owner": "Olga"}) is None, "her yes answers something else"
    asked = text.replace("Please have", "Olga, please have")
    other = {**item, "quote": "Olga, please have the cost list ready by 9 August."}
    assert commitments._owner(asked, other) is None, "the request was made to somebody else"


def test_a_need_that_is_set_aside_as_no_task_is_asked_about_once(living):
    call = document("larch-call", "v1", REQUESTS.format(reply="Yes."), kind="transcript")
    need = "We need a clean copy of the floor plan."
    lists = [
        {
            "records": [record("Cost list", "Please have the cost list ready by 9 August.")],
            "not_commitments": [need],
        },
        {"records": [record("Get a copy of the floor plan", need)], "not_commitments": []},
    ]
    run, model = living(documents=[DOCUMENTS[0], call])
    model.modules["commitments"] = lists
    serve(run, "tomasz", "What is open?")
    assert "says that something is needed" in model.prompts("commitments")[1]
    assert tasks(run) == {"Get a copy of the floor plan": (None, None)}


def test_a_new_version_keeps_the_tasks_still_in_it_and_ends_the_others(living):
    run, model = living(ALL)
    serve(run, "tomasz", "What is open?")
    later = TALK.replace("[5] Ingrid: Someone has to find the old key. We'll name a person later.\n\n", "")
    later = later.replace("by 12 August", "by 14 August")
    from vaidh.storyformat import _document

    run.store.record_event("documents", {"event_id": "later"})
    run._add_document(_document(document("larch-call", "v2", later, kind="transcript")))
    words = "I'll bring the lease to Tomasz by 14 August."
    moved = {**LEASE, "quote": words, "owner_quote": words, "due_quote": words, "due": "2030-08-14"}
    same = [
        {**x, "change": "same", "id": i}
        for x, i in ((SURVEY, "send-the-survey-to-the-court"), (PLAN, "redraw-the-plan"))
    ]
    model.modules["commitments"] = [{"records": [moved, *same], "not_commitments": QUIET}]
    serve(run, "tomasz", "What changed?")
    assert tasks(run) == {
        "Send the survey to the court": ("Tomasz", "2030-08-15"),
        "Bring the lease to Tomasz": ("Olga", "2030-08-14"),
        "Redraw the plan": ("Tomasz", None),
    }
    rows = run.store.all("SELECT source_version, status FROM followups WHERE valid_to_seq IS NULL")
    assert {(r["source_version"], r["status"]) for r in rows} == {(2, "open")}


def test_a_message_that_says_nothing_about_the_owner_does_not_remove_the_owner(living):
    note = "From: Olga. Sent: 9 August 2030.\nThe lease will now be with you on 13 August."
    letter = document("larch-mail", "v1", note, kind="letter")
    run, model = living(ALL, documents=[CALL, letter])
    words = "The lease will now be with you on 13 August."
    update = record("Bring the lease to Tomasz", words, change="update", id="bring-the-lease-to-tomasz")
    update |= {"due": "2030-08-13", "due_quote": words}
    model.modules["commitments"].append({"records": [update], "not_commitments": []})
    serve(run, "tomasz", "What is open?")
    assert tasks(run)["Bring the lease to Tomasz"] == ("Olga", "2030-08-13") and len(tasks(run)) == 4


def test_the_client_sees_their_own_task_and_date_but_not_the_team_s_work(living):
    """The records come from one shared source and nothing else, so they take its class."""
    work = document("larch-team", "v1", "Tomasz: I'll check the weak point of our case by 9 August 2030.",
                    kind="transcript", visibility="team_internal")  # fmt: skip
    run, model = living(ALL, documents=[CALL, work])
    words = "I'll check the weak point of our case by 9 August 2030."
    secret = record(
        "Check the weak point", words, owner="Tomasz", owner_quote=words, due="2030-08-09", due_quote=words
    )
    model.modules["commitments"].append({"records": [secret], "not_commitments": []})
    serve(run, "tomasz", "What is open?")
    fact = {"field": "due_date", "value": "2030-08-12", "source_id": "larch-call", "quote": "by 12 August"}
    model.modules["report"] = [
        report("client_response", facts=[fact], answer="Bring the lease by 12 August 2030.")
    ]
    result = serve(run, "olga", "What do I still owe, and when?")
    assert result["facts"] == {"due_date": "2030-08-12"} and result["outcome"] == "success"
    shown = [r["request"] for r in run.store.all("SELECT request FROM llm_calls WHERE turn = 2")]
    assert any("Bring the lease to Tomasz" in x and "2030-08-12" in x for x in shown)
    assert not any("weak point" in x for x in shown)


def test_commitments_that_were_listed_are_not_stored_twice_by_the_report(living):
    again = {"id": "7", "title": "Lease to Tomasz", "owner": "Olga", "due": "2030-08-12", "status": "open"}
    again |= {"source_id": "larch-call", "quote": LEASE["quote"]}
    run, _ = living(ALL, reports=[report(followups=[again])])
    serve(run, "tomasz", "What is open?")
    assert len(tasks(run)) == 4


def test_a_person_never_triggers_the_listing_of_a_source_they_may_not_see(living):
    hidden = document(
        "larch-team", "v1", "Tomasz: I'll check it.", kind="transcript", visibility="team_internal"
    )
    run, _ = living(ALL, documents=[hidden])
    serve(run, "olga", "Hello?")
    assert not run.store.all("SELECT 1 FROM scans")


# --- statements about saved state -------------------------------------------------------------------
@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("The reminder has been saved for 19 August 2030.", False),
        ("I have sent the letter to the court.", False),
        ("The demand letter has been successfully sent.", False),
        ("The working brief's comparison has been updated with the reply.", False),
        ("We've recorded the follow-up tasks.", False),
        ("No reminder has been saved yet.", True),
        ("The letter was sent on 5 May 2030, says the lease file.", True),
        ("Birch sent a corrected reply.", True),
        ("The hearing is scheduled for 20 August 2030.", True),
        ("Once the reminder has been saved, tell Olga.", True),
        ("The reminder proposal is prepared and awaits approval.", True),
    ],
)
def test_a_statement_that_does_not_match_saved_state_is_taken_out(living, text, kept):
    run, _ = living([])
    ctx = run.gateway.context()
    released, about = statements.release(ctx, f"The hall is booked by the court. {text} Bring papers.")
    assert (text in released) == kept
    assert "Bring papers." in released
    assert bool(about.get("removed")) != kept
    if not kept:
        assert "Saved state:" in released


def test_only_the_false_half_of_a_sentence_is_taken_out(living):
    run, _ = living(ALL)
    serve(run, "tomasz", "What is open?")
    text = "Follow-up tasks have been recorded, and the reminder has been saved."
    released, about = statements.release(run.gateway.context(), text)
    assert released.startswith("Follow-up tasks have been recorded.")
    assert "No reminder has been saved." in released and "Tasks on record: 4." in released
    assert about["removed"] == ["the reminder has been saved."]


# --- outcome and parts ------------------------------------------------------------------------------
ASK = "Who brings the lease? Show the plan of the roof."


def part(words: str, status: str, note: str = "x") -> dict[str, str]:
    return {"part": words, "status": status, "note": note}


@pytest.mark.parametrize(
    ("said", "states", "outcome"),
    [
        ("abstained", ("answered", "answered"), "success"),
        ("success", ("answered", "missing"), "partly_answered"),
        ("success", ("missing", "missing"), "abstained"),
        ("abstained", ("answered", "missing"), "partly_answered"),
    ],
)
def test_the_outcome_follows_from_the_parts_not_from_the_label(living, said, states, outcome):
    named = [part("Who brings the lease?", states[0]), part("Show the plan of the roof", states[1])]
    run, _ = living(ALL, reports=[report(outcome=said, parts=named)])
    assert serve(run, "tomasz", ASK)["outcome"] == outcome


def test_a_withheld_extra_value_does_not_turn_an_answer_into_an_abstention(living):
    """Found in the second live story: the question was answered, an extra date had no good quote."""
    extra = {"field": "hearing", "value": "2030-08-20", "source_id": "larch-other", "quote": "20 August"}
    run, _ = living(ALL, reports=[report("scope_check", facts=[extra], answer="Olga brings it.")])
    result = serve(run, "tomasz", "Who brings the lease?")
    assert result["outcome"] == "success" and result["withheld"] == ["hearing"]
    assert result["facts"] == {"hearing": None}


def test_a_sentence_of_the_request_that_no_part_covers_goes_back(living):
    first = report(parts=[part("Who brings the lease?", "answered")])
    both = report(
        parts=[part("Who brings the lease?", "answered"), part("Show the plan of the roof", "missing")]
    )
    run, model = living(ALL, reports=[first, both])
    result = serve(run, "tomasz", ASK)
    assert "Show the plan of the roof" in model.prompts("report")[1].split("Problems found")[1]
    assert [p["status"] for p in result["parts"]] == ["answered", "missing"]


def test_uncovered_parts_go_back_into_the_plan_once(living):
    open_ = report(
        parts=[part("Who brings the lease?", "answered"), part("Show the plan of the roof", "not_covered")]
    )
    run, model = living(ALL, reports=[open_])
    serve(run, "tomasz", ASK)
    replans = [
        json.loads(r["output"]) for r in run.store.all("SELECT output FROM trace WHERE name = 'replan'")
    ]
    assert [r["because"] for r in replans] == ["uncovered parts"]
    assert "Show the plan of the roof" in replans[0]["tasks"][0]["title"]
    assert len(model.prompts("task")) == 2


def test_the_ablation_removes_the_return_to_the_plan_and_nothing_else(living):
    """The compared component is off. The supervisor's own check of the finished answer is another one."""
    first = report(parts=[part("Who brings the lease?", "answered")])
    run, model = living(ALL, reports=[first])
    run.options.coverage_check = False
    serve(run, "tomasz", ASK)
    assert run.store.all("SELECT 1 FROM trace WHERE name = 'replan'") == []
    assert len(model.prompts("task")) == 1
    assert "Show the plan of the roof" in model.prompts("report")[1].split("Problems found")[1]


def test_half_the_calls_is_the_only_change_of_the_smaller_budget(living, monkeypatch):
    from eval import compare

    run, _ = living(ALL, reports=[report()])
    whole, tools, access = run.gateway.max_model_calls, run.gateway.max_tool_calls, [*run.gateway.tools]
    monkeypatch.setattr(compare.session, "build_options", lambda *a: run.options)
    monkeypatch.setattr(compare.Living, "reopen", lambda folder, options: run)
    compare.reopen(run.folder, "adaptive", "structured", None, "half-budget")
    assert run.gateway.max_model_calls == whole // 2 and run.options.coverage_check is True
    assert (run.gateway.max_tool_calls, run.gateway.tools) == (tools, access)
    serve(run, "tomasz", "Who brings the lease?")
    assert run.gateway.max_model_calls == whole // 2, "the limit holds while a request is served"
    assert run.gateway.max_tool_calls == tools


def test_asking_sentences_are_found_without_any_list_of_topics():
    text = "I moved the file. Which copy counts? Please compare both. Keep it short."
    assert coverage.unreached(text, ["Which copy counts?"]) == ["Please compare both.", "Keep it short."]


# --- where the answers came from --------------------------------------------------------------------
def test_measure_mode_never_reuses_an_answer_and_reuse_is_never_called_live(tmp_path, monkeypatch):
    from conftest import Desk, scenario

    from vaidh.core.config import load_config
    from vaidh.supervisor.gateway import Llm
    from vaidh.supervisor.quota import Quota
    from vaidh.supervisor.recorder import Recorder
    from vaidh.supervisor.run import Options

    config, recorder = load_config(), Recorder(tmp_path / "cache")
    request = {
        "role": "fast",
        "module": "task",
        "prompt_version": "1",
        "system": "",
        "user": "",
        "schema": {},
    }
    grant = {"id": 1, "op": "llm_reserve", "request": request}
    seen = {}
    for name, mode in (("first", "live"), ("again", "record"), ("measured", "measure")):
        llm = Llm(mode=mode, quota=Quota(tmp_path / "q.sqlite", config.limits), recorder=recorder)  # type: ignore[arg-type]
        desk = Desk(scenario(), Options("adaptive", {}, config, llm), tmp_path / name)
        desk._load()
        given = desk.gateway.handle(grant)["result"]
        done = {"status": "ok", "response": "{}", "input_tokens": 1, "output_tokens": 1, "latency": 0.1}
        desk.gateway.handle({"id": 2, "op": "llm_report", "call_id": given["call_id"], **done})
        seen[name] = (given["saved"] is not None, provenance(desk.store))
        desk.store.close()
    assert seen == {
        "first": (False, "live"),
        "again": (True, "reused: 1 of 1 answers"),
        "measured": (False, "live"),
    }


def test_a_statement_about_an_entry_that_is_only_a_day_does_not_stop_the_run(tmp_path):
    """Two runs of a development case ended without any result here: the entry was saved as a plain day."""
    from vaidh import adapter
    from vaidh.core.config import ROOT
    from vaidh.supervisor.run import Supervisor
    from vaidh.testing import fake_model

    cases = json.loads((ROOT / "eval" / "dev_cases" / "cases.json").read_text("utf-8"))
    case = next(c for c in cases if c["id"] == "DEV6")
    said = "The approved reminder for 2028-11-02 has been saved."

    def respond(request):
        reply = json.loads(fake_model.respond(request))
        return json.dumps(reply | ({"answer": said} if request["module"] == "final" else {}))

    scenario, options, _ = adapter.prepare(case, "adaptive", "fake")
    options.llm.fake = respond
    result = Supervisor(scenario, options, tmp_path / "run").run()
    assert result.state["calendar"] == {"rem-6": "2028-11-02"}
    assert said in result.answer and "Reminder saved: 2028-11-02" in result.answer


def test_time_without_a_connection_is_given_back_to_the_request(tmp_path, monkeypatch):
    from conftest import Desk, scenario

    from vaidh.core.config import load_config
    from vaidh.supervisor import gateway
    from vaidh.supervisor.gateway import Llm
    from vaidh.supervisor.quota import Quota
    from vaidh.supervisor.run import Options

    clock, there = [100.0], [False]
    monkeypatch.setattr(gateway.time, "monotonic", lambda: clock[0])
    config = load_config()
    quota = Quota(tmp_path / "q.sqlite", config.limits, online=lambda: there[0])
    desk = Desk(scenario(), Options("adaptive", {}, config, Llm(mode="measure", quota=quota)), tmp_path / "r")
    desk._load()
    body = {"role": "fast", "module": "task", "prompt_version": "1", "system": "", "user": "", "schema": {}}
    ask = {"id": 1, "op": "llm_reserve", "request": body}
    for _ in range(4):
        reply = desk.gateway.handle(ask)
        assert reply["error"]["code"] == "rate_limited" and reply["error"]["retry_after"] > 0
        clock[0] += 30
    there[0] = True
    assert desk.gateway.handle(ask)["ok"]
    assert desk.gateway.take_time_lost() == 120 and desk.gateway.take_time_lost() == 0
    assert desk.gateway.model_calls() == 1, "waiting used no attempt"
    assert len(desk.store.all("SELECT 1 FROM trace WHERE name = 'offline'")) == 1
    desk.store.close()


def test_an_older_run_gains_the_new_tables_when_it_is_opened_for_writing(tmp_path):
    store = Store(tmp_path / "s.sqlite", "s")
    store.db.executescript(
        "DROP TABLE scans; ALTER TABLE followups DROP COLUMN owner_quote; "
        "ALTER TABLE followups DROP COLUMN due_quote; PRAGMA user_version = 2;"
    )
    store.close()
    store = Store(tmp_path / "s.sqlite", "s")
    assert store.all("SELECT * FROM scans") == [] and store.all("SELECT owner_quote FROM followups") == []
    store.close()
