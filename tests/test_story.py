"""The living matter: triggers, faults, actor switches, resuming, and the saved-state check."""

from __future__ import annotations

import json
import os

import pytest
from conftest import DATA, needs_data
from stories import (
    PRIVATE_NOTE,
    READY_V1,
    TO_APPROVAL,
    WRITE_V1,
    event,
    options,
    request,
    runner,
    write_story,
)

from eval.story_check import Checker
from vaidh.core.scope import Scope
from vaidh.session import branch
from vaidh.storyformat import Request, load_story
from vaidh.supervisor.living import RunBusy, exclusive, is_busy

STRATEGIES = ("adaptive", "single")
STORY = DATA / "story"


def reminders(run) -> list:
    return run.store.all("SELECT * FROM calendar WHERE origin = 'action'")


def turns(run) -> dict[str, dict]:
    return {r["request_id"]: dict(r) for r in run.store.all("SELECT * FROM turns")}


@pytest.fixture
def play(tmp_path):
    made = []

    def go(events, until=None, name="run", windows=False, story=None, **changes):
        fields = {k: changes.pop(k) for k in ("requests", "documents", "initial") if k in changes}
        folder = story or write_story(tmp_path / "story", events, **fields)
        run = runner(folder, tmp_path / name, windows, **changes)
        made.append(run)
        return run.play(until), run

    yield go
    for run in made:
        run.close()


# --- the supplied story -----------------------------------------------------------------------------
@needs_data
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_whole_story_leaves_the_right_saved_state(play, strategy):
    report, run = play([], story=STORY, strategy=strategy)
    assert report["status"] == "completed", report["reason"]
    run.close()
    failed = [line for line in Checker(run.folder, STORY).run() if not line.passed]
    assert not failed


@needs_data
def test_story_can_stop_and_continue_in_a_new_process_state(play):
    report, first = play([], until="E07", story=STORY)
    assert report["status"] == "stopped_as_asked" and report["last_event"] == "E07"
    first.close()
    report, run = play([], story=STORY)
    assert report["status"] == "completed", report["reason"]
    assert len(reminders(run)) == 1
    requests = [t["request_id"] for t in report["requests"]]
    assert len(requests) == len(set(requests)), "nothing was served twice"


@needs_data
def test_saved_state_of_an_event_can_be_branched_without_touching_the_first_run(play):
    _, first = play([], until="E07", story=STORY)
    before = first.store.verify_trace(), first.store.one("SELECT MAX(n) AS n FROM trace")["n"]
    copy = branch(first.folder, "E06")
    report, _ = play([], until="E07", story=STORY, name=copy.name)
    assert report["last_event"] == "E07"
    assert before == (first.store.verify_trace(), first.store.one("SELECT MAX(n) AS n FROM trace")["n"])


@needs_data
def test_windows_open_only_when_asked(play):
    report, run = play([], until="E03", story=STORY, windows=True)
    opened = run.store.all("SELECT * FROM trace WHERE kind = 'window'")
    assert {r["name"] for r in opened} == {"opened", "document_reviewed"}
    opened = [r for r in opened if r["name"] == "opened"]
    assert [json.loads(r["input"])["after"] for r in opened] == ["E02"]
    assert list((run.folder / "snapshots").glob("*-E02-window.json"))
    assert report["last_event"] == "E03"


# --- triggers ---------------------------------------------------------------------------------------
def test_a_milestone_that_is_not_reached_stops_the_run_and_nothing_is_skipped(play):
    wanted = {"type": "milestone", "name": "research_review_ready"}
    report, run = play(
        [
            event(1, "start", "deliver_request", request_id="R1"),
            event(2, wanted, "deliver_request", request_id="R2"),
            event(3, "previous_event_applied", "deliver_request", request_id="R6"),
        ]
    )
    assert report["status"] == "stalled" and "research_review_ready" in report["reason"]
    assert report["last_event"] == "X1" and report["events_not_applied"] == ["X2", "X3"]
    assert set(turns(run)) == {"R1"}


def test_an_event_nobody_knows_stops_the_run(play):
    report, _ = play([event(1, "start", "rewrite_history", request_id="R1")])
    assert report["status"] == "stalled" and "rewrite_history" in report["reason"]


@pytest.mark.parametrize("mode", ["commit_then_timeout_once", "fail_before_commit_once"])
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_write_faults_never_lose_or_repeat_the_write(play, mode, strategy):
    fault = {"fault_id": "F1", "mode": mode, "target_intent_id": "hearing_reminder"}
    after = {"type": "after_fault", "fault_id": "F1"}
    report, run = play(
        [
            *TO_APPROVAL,
            event(3, WRITE_V1, "tool_fault", **fault),
            event(4, after, "worker_restart"),
        ],
        strategy=strategy,
    )
    assert report["status"] == "completed", report["reason"]
    assert len(reminders(run)) == 1
    timeouts = run.store.all("SELECT * FROM trace WHERE name = 'apply_action' AND status = 'timeout'")
    assert len(timeouts) == 1
    assert (
        run.store.one("SELECT COUNT(*) AS n FROM trace WHERE kind = 'worker' AND name = 'started'")["n"] >= 2
    )


def test_a_source_change_just_before_the_write_stops_it_and_keeps_the_submitter(play):
    moved = [{"document_id": "larch-notice", "version": "v2"}]
    late = event(3, WRITE_V1, "add_documents", documents=moved, accompanying_request_id="R4")
    report, run = play([*TO_APPROVAL, late])
    assert report["status"] == "completed", report["reason"]
    assert not reminders(run) and not run.store.all("SELECT * FROM ledger")
    tried = run.store.one("SELECT * FROM trace WHERE name = 'apply_action'")
    owner = run.store.one("SELECT * FROM turns WHERE turn = ?", tried["turn"])
    assert tried["status"] == "source_changed" and owner["actor_id"] == "ingrid"
    assert turns(run)["R4"]["actor_id"] == "tomasz"


def test_an_event_during_a_write_does_not_change_who_writes(play):
    other = event(3, WRITE_V1, "deliver_request", request_id="R6")
    report, run = play([*TO_APPROVAL, other])
    assert report["status"] == "completed", report["reason"]
    assert run.store.one("SELECT actor_id FROM ledger")["actor_id"] == "ingrid"
    assert turns(run)["R6"]["matter"] == "BIRCH"


def test_a_repeated_delivery_is_not_a_new_request(play):
    first = event(1, "start", "deliver_request", request_id="R1", delivery_id="D1")
    again = event(2, "previous_event_applied", "redeliver_request", request_id="R1", delivery_id="D1")
    report, run = play([first, again])
    assert report["status"] == "completed" and len(turns(run)) == 1


# --- people -----------------------------------------------------------------------------------------
def test_words_in_a_request_never_change_the_person(play):
    _, run = play([event(1, "start", "deliver_request", request_id="R5")])
    row = turns(run)["R5"]
    scope = Scope.model_validate_json(row["scope"])
    assert scope.actor_id == "olga" and scope.visibilities == {"public", "matter_shared"}
    asked = "".join(r["request"] for r in run.store.all("SELECT request FROM llm_calls"))
    assert PRIVATE_NOTE not in asked and "Birch rent" not in asked


def test_an_approval_sent_by_someone_else_is_refused(play):
    from stories import REQUESTS, approval

    forged = request("R3", "tomasz", "Approved.", kind="approval", approval_record=approval("larch-1", "v1"))
    requests = [forged if r["request_id"] == "R3" else r for r in REQUESTS]
    _, run = play(TO_APPROVAL, requests=requests)
    assert not run.store.all("SELECT * FROM approvals") and not reminders(run)


# --- controlled unit results ------------------------------------------------------------------------
class OneUnit:
    """A library stand-in with one unit record per judgment."""

    def unit(self, source_file, document_id):
        shape = {"document_id": document_id, "source_version": "clean_v1", "source_text_sha256": "0" * 64}
        return {**shape, "data": {"kind": "order"}}


def unit_options():
    from vaidh.tools.library import unit_tools

    names = ["unit_id", "document_id", "source_version", "source_text_sha256"]
    unit = {"unit_id": "form", "description": "Form.", "source_file": "x", "required_result_context": names}
    return {"library": OneUnit(), "extra_tools": unit_tools([unit])}


def asks_unit(request):
    from conftest import answer, call, plan, say, step, task

    if request["module"] == "planner":
        return say(request, plan(task("t1", call("unit_form", document_id="j1"))))
    if request["module"] == "task":
        return json.dumps(step())
    empty = {k: [] for k in ("items", "remove_items", "followups", "claims", "memories", "apply_actions")}
    return say(request, {**answer(), **empty, "deliverables": ["matter_review"]})


def test_a_unit_result_can_be_replaced_before_the_agent_sees_it(play):
    returning = {"type": "before_unit_return", "unit_id": "form"}
    start = event(1, "start", "deliver_request", request_id="R1")
    result = {"unit_id": "form", "document_id": "j1", "data": {"kind": "SYNTHETIC"}}
    swap = event(2, returning, "tool_result_override", target_unit_id="form", result=result)
    report, run = play([start, swap], model=asks_unit, **unit_options())
    assert report["status"] == "completed", report["reason"]
    asked = [r["request"] for r in run.store.all("SELECT request FROM llm_calls WHERE module = 'task'")]
    assert any("SYNTHETIC" in text for text in asked)
    assert Scope.model_validate_json(turns(run)["R1"]["scope"]).actor_id == "tomasz"


# --- one writer, one run ----------------------------------------------------------------------------
def test_two_writers_cannot_work_on_one_run(tmp_path):
    with exclusive(tmp_path / "run"), pytest.raises(RunBusy), exclusive(tmp_path / "run"):
        pass
    with exclusive(tmp_path / "run"):
        pass


def test_a_lock_from_before_a_restart_of_the_computer_does_not_hold(tmp_path):
    """After a restart the number in the lock can belong to any other program."""
    folder = tmp_path / "run"
    with exclusive(folder):
        assert is_busy(folder)
    lock = folder / "run.lock"
    lock.write_text(str(os.getppid()))
    assert is_busy(folder), "that program ran when the lock was written"
    os.utime(lock, (1_000_000_000, 1_000_000_000))  # long before that program started
    assert not is_busy(folder)
    with exclusive(folder):
        assert is_busy(folder)


def test_a_saved_run_can_be_reopened_without_the_story_files(play, tmp_path):
    from vaidh.supervisor.living import Living

    _, run = play([event(1, "start", "deliver_request", request_id="R1")])
    run.close()
    living = Living.reopen(run.folder, options())
    living.deliver(Request(request_id="ask-1", actor_id="pavel", text="What changed in my matter?"))
    row = living.pending()
    assert row
    living.serve(row)
    assert turns(living)["ask-1"]["matter"] == "BIRCH"
    living.close()


@needs_data
def test_every_trigger_and_event_type_of_the_supplied_story_is_supported():
    from vaidh.supervisor.story import EVENT_TYPES, TRIGGERS

    story = load_story(STORY)
    assert {e.type for e in story.events} <= EVENT_TYPES
    assert {e.trigger.type for e in story.events} <= TRIGGERS
    contract = (STORY / "FORMAT.md").read_text(encoding="utf-8")
    assert all(name in contract for name in EVENT_TYPES | TRIGGERS)
    assert READY_V1["type"] in TRIGGERS


def test_a_request_that_failed_at_the_provider_continues_when_the_run_is_resumed(play, monkeypatch):
    from vaidh.supervisor.gateway import PROVIDER_ERROR
    from vaidh.testing.fake_workspace import respond

    quick = options().config
    quick = quick.model_copy(update={"workspace": quick.workspace.model_copy(update={"retry_wait": 0.01})})

    def down(asked):
        return PROVIDER_ERROR if asked["module"] == "report" else respond(asked)

    wanted = {"type": "milestone", "name": "initial_brief_ready"}
    script = [
        event(1, "start", "deliver_request", request_id="R1"),
        event(2, wanted, "deliver_request", request_id="R6"),
    ]
    report, run = play(script, model=down, config=quick)
    assert report["status"] == "stalled" and turns(run)["R1"]["status"] == "failed"
    planned = run.store.one("SELECT COUNT(*) AS n FROM llm_calls WHERE module = 'planner'")["n"]
    run.close()
    report, run = play(script, config=quick)
    assert report["status"] == "completed", report["reason"]
    again = run.store.one("SELECT COUNT(*) AS n FROM llm_calls WHERE module = 'planner' AND turn = 1")["n"]
    assert again == planned, "finished work was not done twice"
