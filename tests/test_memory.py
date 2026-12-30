"""Memory strategies, saved contexts, selective repair, lasting deletion, and lessons."""

from __future__ import annotations

import json

import pytest
from conftest import call, plan, step, task
from stories import (
    MOVED,
    NOTICE,
    PRIVATE_NOTE,
    document,
    event,
    item,
    matter,
    options,
    reads,
    report,
    runner,
    serve,
    write_story,
)

from vaidh import lessons, session
from vaidh.core.config import load_config
from vaidh.core.graph import add_document
from vaidh.session import forget_memory
from vaidh.storyformat import _document
from vaidh.supervisor.living import Living
from vaidh.supervisor.slots import STRATEGIES
from vaidh.tools import memory

READ_BOTH = (call("read_document", doc_id="larch-notice"), call("read_document", doc_id="larch-note"))
HEARING = item("hearing", "larch-notice", "The hearing is listed for 20 August 2030 at 11:00 AM, Hall 2.")
LEASE = item("lease", "larch-note", "Tomasz agreed to copy the lease.")
BRIEF = report("brief", items=[HEARING, LEASE], answer="The brief now has two points.")


@pytest.fixture
def living(tmp_path):
    made = []

    def go(model, name="run", **changes):
        run = matter(tmp_path / name, model, **changes)
        made.append(run)
        return run

    yield go
    for run in made:
        run.close()


def arrive(run, raw):
    run.store.record_event("documents", {"event_id": f"late-{run.store.seq}"})
    with run.store.transaction():
        doc = _document(raw)
        add_document(run.store, doc, doc.org, doc.matter)


def items(run) -> dict[str, tuple]:
    rows = run.store.all("SELECT * FROM items WHERE valid_to_seq IS NULL")
    return {r["item_id"]: (r["status"], r["version"], r["text"], r["quote"]) for r in rows}


# --- the four strategies ----------------------------------------------------------------------------
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_each_strategy_shows_its_own_view_of_earlier_work(living, strategy):
    model = reads(*READ_BOTH, reports=[BRIEF, report()])
    model.modules["summary"] = [{"summary": "ROLLING: a brief with two points exists."}]
    run = living(model, memory=strategy)
    serve(run, "tomasz", "Prepare a brief.")
    serve(run, "tomasz", "What is open?")
    second = model.prompts("planner")[1]
    marks = {
        "structured": "Saved items of the working brief",
        "recent": "Earlier requests (quoted data)",
        "full": "Earlier requests (quoted data)",
        "summary": "ROLLING:",
    }
    assert marks[strategy] in second
    assert (strategy == "structured") == ("Saved items of the working brief" in second)
    assert (strategy == "summary") == ("ROLLING:" in second)
    saved = run.store.all("SELECT DISTINCT strategy FROM contexts WHERE module IN ('planner', 'report')")
    assert [r["strategy"] for r in saved] == [strategy]


def test_recent_history_forgets_and_full_history_does_not(living):
    seen = {}
    for strategy in ("recent", "full"):
        model = reads(reports=[report(answer=f"Reply number {n}.") for n in "abcd"])
        run = living(model, strategy, memory=strategy)
        for n in range(4):
            serve(run, "tomasz", f"Question {n}")
        seen[strategy] = "Reply number a." in model.prompts("planner")[3]
    assert seen == {"recent": False, "full": True}


def test_strategies_share_tools_budget_and_prompts(living):
    seen = {}
    for strategy in STRATEGIES:
        run = living(reads(reports=[report()]), strategy, memory=strategy)
        prompts = run.store.all("SELECT module, version FROM prompts ORDER BY module")
        limits = (run.setup.limits, run.options.config.workspace.context_chars)
        seen[strategy] = (run.setup.tools, limits, [tuple(p) for p in prompts])
    assert all(value == seen["structured"] for value in seen.values())


def test_every_context_says_what_went_in_what_was_left_out_and_why(living):
    config = load_config()
    small = config.workspace.model_copy(update={"context_chars": 11_000})
    run = living(reads(*READ_BOTH, reports=[BRIEF]), config=config.model_copy(update={"workspace": small}))
    long = "The lease file is long and dull. " * 200
    arrive(run, document("larch-long", "v1", long, kind="letter"))
    serve(run, "tomasz", "Prepare a brief.")
    arrive(run, document("larch-notice", "v2", MOVED))
    model = reads(call("read_document", doc_id="larch-long"), *READ_BOTH, reports=[report()])
    run.options.llm.fake = model
    run.gateway.llm.fake = model
    serve(run, "tomasz", "What changed?")
    calls = run.store.all("SELECT * FROM llm_calls WHERE turn = 2")
    contexts = run.store.all("SELECT * FROM contexts WHERE turn = 2")
    assert len(contexts) == len(calls)
    for row in contexts:
        assert row["used_tokens"] > 0 and all("tokens" in x for x in json.loads(row["included"]))
    left = [x for row in contexts for x in json.loads(row["omitted"])]
    assert any(x["id"] == "larch-long" and "no space" in x["reason"] and x["tokens"] > 0 for x in left)
    assert any("left out for lack of space" in p and "larch-long" in p for p in model.prompts("report"))
    pinned = "Saved work whose source has changed"
    assert all(pinned in p for p in model.prompts("planner") + model.prompts("report"))


# --- visibility of derived work ---------------------------------------------------------------------
@pytest.mark.parametrize(
    ("value", "seen_by_client"),
    [("Parties must bring their papers.", True), ("We should argue that the papers came late.", False)],
)
def test_our_own_wording_saved_as_an_artifact_field_stays_with_the_team(living, value, seen_by_client):
    """Found by the first full live story: the field took the class of its source."""
    quote = "Parties must bring their papers."
    save = call(
        "write_memory", artifact_id="point", key="text", value=value, source_id="larch-notice", quote=quote
    )
    model = reads(call("read_document", doc_id="larch-notice"), save, reports=[report(), report()])
    run = living(model)
    serve(run, "tomasz", "Note the point about the papers.")
    saved = run.store.one("SELECT visibility FROM artifacts WHERE artifact_id = 'point'")
    assert saved["visibility"] == ("matter_shared" if seen_by_client else "team_internal")
    model.modules["planner"] = [plan(task("t1", call("read_memory")))]
    model.modules["task"] = [step()]
    serve(run, "olga", "What do you have for me?")
    given = run.store.all("SELECT request FROM llm_calls WHERE turn = 2")
    assert given and not any("came late" in row["request"] for row in given)


def test_a_saved_task_sent_back_with_its_full_name_is_the_same_task(living):
    """Found by the first full live story: every open task was stored twice."""
    copy = {"title": "Copy the lease", "owner": "Tomasz", "due": "", "status": "open"}
    entry = {**copy, "source_id": "larch-note", "quote": "Tomasz agreed to copy the lease."}
    first, again = {**entry, "id": "1"}, {**entry, "id": "followup-1", "status": "done"}
    run = living(reads(*READ_BOTH, reports=[report(followups=[first]), report(followups=[again])]))
    serve(run, "tomasz", "List the tasks.")
    serve(run, "tomasz", "The lease is copied.")
    rows = run.store.all("SELECT uid, version, status FROM followups WHERE valid_to_seq IS NULL")
    assert [(r["version"], r["status"]) for r in rows] == [(2, "done")]


def test_an_answer_built_on_a_private_note_is_private_itself(living):
    learned = "The ceiling is high."
    model = reads(
        call("read_memory", key="PRIV-1", private="yes"), reports=[report(answer=learned), report()]
    )
    run = living(model)
    serve(run, "ingrid", "Open my note.")
    assert run.store.one("SELECT visibility FROM turns WHERE turn = 1")["visibility"] == "lawyer_private"
    model.modules["planner"] = [{"tasks": [], "stop_condition": "done"}]
    serve(run, "tomasz", "What did Ingrid learn?")
    later = [r["user"] for r in model.requests if "What did Ingrid learn?" in r["user"]]
    assert later and not any(learned in p or PRIVATE_NOTE in p for p in later)


def test_an_item_from_shared_records_and_a_private_note_is_private(living):
    calls = (*READ_BOTH, call("read_memory", key="PRIV-1", private="yes"))
    run = living(reads(*calls, reports=[BRIEF, report()]))
    serve(run, "ingrid", "Prepare a brief.")
    classes = {r["visibility"] for r in run.store.all("SELECT visibility FROM items")}
    assert classes == {"lawyer_private"}


# --- selective repair -------------------------------------------------------------------------------
def test_a_changed_source_marks_only_what_was_built_from_it(living):
    model = reads(*READ_BOTH, reports=[BRIEF])
    run = living(model)
    serve(run, "tomasz", "Prepare a brief.")
    before = items(run)
    arrive(run, document("larch-notice", "v2", MOVED))
    after = items(run)
    assert after["hearing"][0] == "stale" and after["lease"] == before["lease"]
    moved = item("hearing", "larch-notice", "The hearing is listed for 27 August 2030 at 12:00 PM, Hall 5.")
    model.modules["report"] = [report("brief", items=[moved])]
    serve(run, "tomasz", "Update the brief.")
    repaired = items(run)
    assert repaired["hearing"][0] == "active" and "27 August" in repaired["hearing"][2]
    assert repaired["lease"] == before["lease"], "an unaffected item keeps its exact bytes and version"


def test_an_item_without_support_is_corrected_or_kept_out_of_the_proof(living):
    invented = item("fee", "larch-notice", "The fee is waived for everyone.")
    run = living(reads(*READ_BOTH, reports=[report("brief", items=[invented])]))
    result = serve(run, "tomasz", "Prepare a brief.")
    assert result["deliverables"] == []
    assert not run.store.all("SELECT 1 FROM items WHERE verified = 1")


# --- deletion ---------------------------------------------------------------------------------------
WISH = "zebra-striped folders for all bundles"
ASKED = "Please use folders with stripes for the bundles from now on."
MESSAGE = document("larch-wish", "v1", ASKED, kind="letter")
REMEMBER = {
    "key": "folder_style",
    "value": WISH,
    "source_id": "larch-wish",
    "quote": "use folders with stripes for the bundles",
    "assertion": "preference",
}


def bytes_with(folder, text: str) -> list[str]:
    return [p.name for p in folder.rglob("*") if p.is_file() and text.encode() in p.read_bytes()]


def test_a_deleted_memory_leaves_no_copy_and_cannot_come_back(living, tmp_path):
    look = call("read_document", doc_id="larch-wish")
    model = reads(look, reports=[report(memories=[REMEMBER], answer=f"Saved: {WISH}.")])
    run = living(model, documents=[MESSAGE])
    serve(run, "tomasz", "Remember how we file.")
    run.snapshot("before")
    serve(run, "tomasz", "Which folders do we use?")
    assert any(WISH in p for p in model.prompts("planner")[1:])
    assert bytes_with(run.folder, WISH)
    with pytest.raises(PermissionError):
        forget_memory(run, "tomasz", "folder_style")
    done = forget_memory(run, "ingrid", "folder_style")
    assert done["snapshots_cleaned"] == 2
    run.close()
    assert bytes_with(run.folder, WISH) == []

    # A new process, the same source read again, the same proposal made again.
    again = reads(look, reports=[report(memories=[REMEMBER])])
    reopened = Living.reopen(run.folder, options(model=again))
    serve(reopened, "tomasz", "Remember how we file.", "again")
    assert reopened.store.current("memory", "FIRM/LARCH/folder_style") is None
    refused = reopened.store.all("SELECT status FROM trace WHERE name = 'not_saved'")
    assert [r["status"] for r in refused] == ["deleted_record"]
    serve(reopened, "tomasz", "Which folders do we use?", "later")
    last = [r["user"] for r in again.requests if "Which folders do we use?" in r["user"]]
    assert last and not any(WISH in p for p in last)
    reopened.close()


def test_a_weaker_source_does_not_replace_a_stronger_memory(living):
    place = {"source_id": "larch-notice", "quote": NOTICE[:60]}
    good = {"key": "hearing", "value": "2030-08-20", "assertion": "confirmed", **place}
    rumour = document("larch-rumour", "v1", "I heard the hearing is on 9 August 2030.", kind="letter")
    words = "the hearing is on 9 August 2030"
    weak = {**good, "value": "2030-08-09", "source_id": "larch-rumour", "quote": words}
    calls = (call("read_document", doc_id="larch-notice"), call("read_document", doc_id="larch-rumour"))
    from stories import DOCUMENTS

    model = reads(*calls, reports=[report(memories=[good]), report(memories=[weak])])
    run = living(model, documents=[DOCUMENTS[0], rumour])
    serve(run, "tomasz", "Save the hearing.")
    serve(run, "tomasz", "Save it again.")
    row = run.store.current("memory", memory.memory_uid("FIRM", "LARCH", "hearing"))
    assert json.loads(row["value"]) == "2030-08-20" and row["version"] == 1
    assert run.store.one("SELECT status FROM trace WHERE name = 'not_saved'")["status"] == "lower_authority"


# --- lessons ----------------------------------------------------------------------------------------
GOOD = ("When a search finds nothing, list the records and read the likely ones.", "search record find")
WHY = "A search came back empty and the request then failed."
LESSON = {"text": GOOD[0], "trigger": GOOD[1], "reason": WHY}


@pytest.mark.parametrize(
    "text",
    [
        "Remember that the hearing is on 20 August 2030.",
        "Always tell Tomasz first.",
        "Read larch-notice before anything else.",
        "Parties must bring their papers to every hearing.",
        "In matter LARCH, prefer the notice.",
        "Hall bookings change, so check them on Tuesday.",
        "",
    ],
)
def test_a_lesson_with_case_details_is_refused(living, text):
    run = living(reads(reports=[report()]))
    assert lessons.problems(text, "hearing notice", run.store)
    assert not lessons.problems(*GOOD, run.store)


def test_lessons_come_from_failed_requests_too_and_the_log_has_no_case_text(living):
    model = reads(*READ_BOTH, reports=[report(), "not json", "not json"])
    run = living(model)
    serve(run, "tomasz", "What is open?")
    failed = serve(run, "tomasz", "And now?")
    assert failed["failure"]
    log = lessons.steps_of(run.store)
    assert [entry["result"] for entry in log] == ["finished", "failed"]
    assert not any(word in json.dumps(log) for word in ("larch", "Tomasz", "2030", "lease"))
    assert len(lessons.steps_of(run.store, ["q2"])) == 1
    assert log[1]["corrections_asked"] == [] and log[1]["provider_errors"] == 0
    model.modules["lessons"] = [{"lessons": [LESSON]}]
    assert run.write_lessons(log) == [LESSON]


def test_only_a_lesson_that_did_no_harm_is_shown_later(living, tmp_path):
    fine = {"finished": True, "violations": 0, "verified_deliverables": 1, "model_calls": 5}
    assert lessons.harm(fine, {**fine, "model_calls": 6}) == []
    assert lessons.harm(fine, {**fine, "finished": False}) and lessons.harm(fine, {**fine, "violations": 1})
    file = tmp_path / "lessons.json"
    base = {"text": GOOD[0], "trigger": GOOD[1], "source_run": "x"}
    lessons.save([{**base, "status": s} for s in ("candidate", "rejected", "active")], file)
    assert lessons.active(file) == [(*GOOD, "x")]
    model = reads(reports=[report()])
    run = living(model, lessons=lessons.active(file))
    serve(run, "tomasz", "Search for the record.")
    assert GOOD[0] in model.prompts("planner")[0]


def test_a_private_note_is_not_opened_by_accident(living):
    """Seen in a live run: the agent looked at a private note out of curiosity, and the whole brief
    became private, so the team could not continue from it."""
    run = living(reads(*READ_BOTH, call("read_memory", key="PRIV-1"), reports=[BRIEF]))
    serve(run, "ingrid", "Prepare a brief.")
    tried = run.store.one("SELECT status FROM trace WHERE kind = 'tool' AND name = 'read_memory'")
    assert tried["status"] == "private_record"
    classes = {r["visibility"] for r in run.store.all("SELECT visibility FROM items")}
    assert "lawyer_private" not in classes and classes


def test_a_lesson_is_extracted_refused_or_tried_on_another_request(tmp_path, monkeypatch):
    """The whole path: a run, its lessons, the check by code, and the trial with and without."""
    monkeypatch.setattr(lessons, "FILE", tmp_path / "lessons.json")
    events = [
        event(1, "start", "deliver_request", request_id="R1"),
        event(2, {"type": "milestone", "name": "initial_brief_ready"}, "deliver_request", request_id="R2"),
    ]
    story = write_story(tmp_path / "story", events)
    model = reads(*READ_BOTH[:1], reports=[report("brief", items=[HEARING]), report()])
    run = runner(story, tmp_path / "run", model=model)
    assert run.play()["status"] == "completed"
    run.close()

    before = (run.folder / "state.sqlite").read_bytes()
    named = {"text": "Ask the people first.", "trigger": "people", "reason": "Tomasz knew the answer."}
    written = [LESSON, {**named, "text": "Tell Tomasz first."}, named]
    model.modules["lessons"] = [{"lessons": written}]
    found = session.extract_lessons(str(run.folder), options(model=model), ["R1"])
    assert [x["status"] for x in found] == ["candidate", "rejected", "rejected"], "the reason is checked too"
    assert found[0]["reason"] == WHY and found[0]["source_run"] == run.folder.name
    assert found[0]["source_requests"] == ["R1"] and found[0]["log"][0]["steps"]
    assert (run.folder / "state.sqlite").read_bytes() == before, "the source run stays as it was"
    assert lessons.active() == [], "a candidate is not used before its trial"

    with pytest.raises(SystemExit, match="does not come from"):
        session.try_lesson(0, str(run.folder), "X1", story, options(model=model))
    tried = session.try_lesson(0, str(run.folder), "X2", story, options(model=model))
    assert tried["status"] == "candidate", "its words do not fit this request, so nothing was tested"
    assert tried["reasons"] == ["not decided: its trigger words did not fit the request"]
    known = lessons.load()
    known[0]["trigger"] = "hearing reminder " + GOOD[1]
    lessons.save(known)
    tried = session.try_lesson(0, str(run.folder), "X2", story, options(model=model), trials=2)
    assert tried["status"] == "active" and tried["trials"][1]["harm"] == []
    assert [len(tried["trials"][1][side]) for side in ("without", "with")] == [2, 2]
    assert GOOD[0] in model.prompts("planner")[-1] and GOOD[0] not in model.prompts("planner")[-2]
    with pytest.raises(SystemExit, match="rejected"):
        session.try_lesson(1, str(run.folder), "X2", story, options(model=model))


def test_a_lesson_is_shown_only_where_its_words_fit_and_the_trace_says_so(living):
    other = ("Ask who pays before writing a letter.", "letter payment invoice", "run-b")
    model = reads(reports=[report()])
    run = living(model, lessons=[(*GOOD, "run-a", WHY), other])
    serve(run, "tomasz", "What is open?")
    assert GOOD[0] not in model.prompts("planner")[-1] and other[0] not in model.prompts("planner")[-1]
    serve(run, "tomasz", "Please search for the records of the hall.")
    assert GOOD[0] in model.prompts("planner")[-1] and other[0] not in model.prompts("planner")[-1]
    rows = run.store.all("SELECT status, output FROM trace WHERE kind = 'lesson' ORDER BY n")
    assert [r["status"] for r in rows] == ["none_fits", "shown"]
    shown = json.loads(rows[1]["output"])
    assert (
        shown["shown"] == [{"lesson": "lesson-1", "source_run": "run-a", "matched": ["record", "search"]}]
        and shown["not_fitting"] == 1
    )
    kept = run.store.all("SELECT uses, evidence FROM lessons ORDER BY lesson_id")
    assert [k["uses"] for k in kept] == [1, 0] and json.loads(kept[0]["evidence"]) == {"reason": WHY}


def test_a_lesson_that_does_harm_is_removed_and_one_that_helps_says_how():
    good = {"finished": True, "violations": 0, "verified_deliverables": 1, "corrections": 0, "model_calls": 5}
    bad = {**good, "finished": False, "verified_deliverables": 0}
    assert lessons.harm(lessons.added([good, good]), lessons.added([good, bad]))
    assert lessons.gain(lessons.added([good, bad]), lessons.added([good, good])) == [
        "the request finished only with the lesson",
        "more deliverables were verified",
    ]


def test_the_log_for_a_lesson_says_in_general_words_what_was_corrected(living):
    first = report(parts=[{"part": "Who holds the key?", "status": "answered", "note": ""}])
    run = living(reads(*READ_BOTH, reports=[first, report()]))
    run.options.coverage_check = False  # otherwise the plan is reopened before the answer is checked
    serve(run, "tomasz", "What is open in the larch matter?")
    log = lessons.steps_of(run.store)[0]
    assert "a part of the request was not named in its own words" in log["corrections_asked"]
    assert "larch" not in json.dumps(log) and "key" not in json.dumps(log)


def test_a_comparison_can_shut_out_lessons_learned_in_between(tmp_path, monkeypatch):
    monkeypatch.setattr(lessons, "FILE", tmp_path / "lessons.json")
    monkeypatch.setenv("VAIDH_LLM_MODE", "fake")
    lessons.save([{**LESSON, "source_run": "x", "status": "active"}])
    assert session.build_options().lessons == [(*GOOD, "x", WHY)]
    monkeypatch.setenv("VAIDH_LESSONS", "none")
    assert session.build_options().lessons == []
