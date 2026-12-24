"""The three orchestration strategies: what runs together, what waits, and what a change redoes."""

from __future__ import annotations

import json
import time

import pytest
from conftest import ScriptedModel, call, needs_data, plan, say, step, task
from stories import DOCUMENTS, MOVED, document, matter, report, runner, serve
from test_story import STORY, reminders

from eval.story_check import Checker
from vaidh.storyformat import _document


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


def spans(run) -> dict[str, tuple[float, float]]:
    """Task start and end times as saved in the trace. The last run of a task counts."""
    rows = run.store.all("SELECT * FROM trace WHERE kind = 'task' AND name = 'finished' ORDER BY n")
    return {r["task_id"]: (r["started"], r["ended"]) for r in rows}


def slow_step(request):
    time.sleep(0.4)
    return step()


def test_adaptive_branches_overlap_and_pipeline_stages_never_do(living):
    branches = plan(
        task("t1", call("read_document", doc_id="larch-notice")),
        task("t2", call("read_document", doc_id="larch-note")),
        task("t3", after=["t1", "t2"]),
    )
    model = ScriptedModel(planner=[branches], task=slow_step, report=[report()])
    run = living(model, "adaptive")
    serve(run, "tomasz", "What is open?")
    first, second, last = (spans(run)[name] for name in ("t1", "t2", "t3"))
    assert max(first[0], second[0]) < min(first[1], second[1]), "the branches must be at work together"
    assert last[0] >= max(first[1], second[1]), "a dependent task waits"

    run = living(ScriptedModel(task=slow_step, report=[report()]), "pipeline", strategy="pipeline")
    serve(run, "tomasz", "What is open?")
    find, check, act = (spans(run)[name] for name in ("find", "check", "act"))
    assert find[1] <= check[0] and check[1] <= act[0]
    assert not run.store.all("SELECT 1 FROM llm_calls WHERE module = 'planner'"), "no planning call"


REDONE = [("adaptive", {"t1"}), ("pipeline", {"find", "check", "act"})]


@pytest.mark.parametrize(("strategy", "redone"), REDONE)
def test_a_change_redoes_the_affected_task_or_the_whole_pipeline(living, strategy, redone):
    """The notice changes while the tasks work. Only the adaptive agent keeps the unaffected one."""
    branches = plan(
        task("t1", call("read_document", doc_id="larch-notice")),
        task("t2", call("read_document", doc_id="larch-note")),
    )
    changed = False

    def change_once(request):
        nonlocal changed
        if request["module"] == "report" and not changed:
            changed = True
            run.store.record_event("documents", {"event_id": "late"})
            run._add_document(_document(document("larch-notice", "v2", MOVED)))
        return say(request, report()) if request["module"] == "report" else model(request)

    model = ScriptedModel(planner=[branches], task=[step()])
    run = living(change_once, strategy=strategy)
    serve(run, "tomasz", "What is open?")
    again = run.store.one("SELECT output FROM trace WHERE kind = 'plan' AND name = 'replan'")
    assert again and {t["id"] for t in json.loads(again["output"])["tasks"]} == redone


@needs_data
def test_the_pipeline_also_finishes_the_whole_story(tmp_path):
    run = runner(STORY, tmp_path / "run", strategy="pipeline")
    outcome = run.play()
    assert outcome["status"] == "completed", outcome["reason"]
    assert len(reminders(run)) == 1
    run.close()
    assert all(line.passed for line in Checker(run.folder, STORY).run())


def test_all_strategies_get_the_same_tools_and_limits(living):
    seen = []
    for strategy in ("adaptive", "pipeline", "single"):
        run = living(lambda request: "{}", strategy, strategy=strategy, documents=[DOCUMENTS[0]])
        seen.append((run.setup.tools, run.setup.limits))
    assert seen[0] == seen[1] == seen[2]


def test_a_task_that_already_read_the_new_version_is_not_repeated(living):
    """Seen in a live run: the task had handled the new notice, and was then run again in full."""
    only = plan(task("t1", call("read_document", doc_id="larch-notice")))
    asked = 0

    def respond(request):
        nonlocal asked
        if request["module"] != "task":
            return say(request, only if request["module"] == "planner" else report())
        asked += 1
        if asked > 1:
            return json.dumps(step())
        run.store.record_event("documents", {"event_id": "late"})
        run._add_document(_document(document("larch-notice", "v2", MOVED)))
        return json.dumps(step(call("read_document", doc_id="larch-notice")))

    run = living(respond)
    serve(run, "tomasz", "What is open?")
    names = [r["name"] for r in run.store.all("SELECT name FROM trace WHERE kind IN ('plan', 'note')")]
    assert names == ["plan", "no_replan"] and asked == 2
