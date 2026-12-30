"""Provider errors: the shared pause, the call ceiling, the one rule for affected trials, and the commit."""

from __future__ import annotations

import pytest
from conftest import ScriptedModel, call, plan, say, step, task
from stories import matter, report, serve

from eval import compare
from vaidh.core import version
from vaidh.core.config import ModelLimit, PauseRule, load_config
from vaidh.supervisor.gateway import PROVIDER_ERROR
from vaidh.supervisor.infrastructure import affected
from vaidh.supervisor.quota import DailyLimitReached, Quota

STRATEGIES = ("adaptive", "pipeline", "single")


# --- the shared pause -------------------------------------------------------------------------------
@pytest.fixture
def shared(tmp_path):
    """Two processes' views of one quota file, with a clock the test moves."""
    clock = [1_900_000_000.0]
    limits = {"m": ModelLimit(per_minute=50, per_day=500), "n": ModelLimit(per_minute=50, per_day=500)}
    rule = PauseRule(failures=3, of_last=5, seconds=60)
    return clock, *(Quota(tmp_path / "q.sqlite", limits, lambda: clock[0], rule) for _ in range(2))


def test_clustered_failures_pause_every_process_and_one_call_tests_the_provider(shared):
    clock, one, two = shared
    for ok in (True, False, True, False):
        one.record("m", ok)
    assert two.take("m") == 0.0, "single failures do not pause anything"
    one.record("m", False)
    assert two.take("m") == pytest.approx(60) and one.take("m") == pytest.approx(60)
    assert two.take("n") == 0.0, "another model goes on"
    clock[0] += 61
    assert one.take("m") == 0.0, "one call tests the provider"
    assert two.take("m") == 2.0, "the others wait for its result"
    clock[0] += 5
    one.record("m", False)
    assert two.take("m") == pytest.approx(60), "still failing, so the pause starts again"
    clock[0] += 61
    assert one.take("m") == 0.0
    clock[0] += 1
    one.record("m", True)
    assert two.take("m") == 0.0, "one success ends the pause"


def test_without_a_connection_nothing_is_sent_and_nothing_is_counted(tmp_path):
    clock, there = [1_900_000_000.0], [False]
    limits = {"m": ModelLimit(per_minute=5, per_day=5)}
    quota = Quota(tmp_path / "q.sqlite", limits, lambda: clock[0], online=lambda: there[0])
    for _ in range(20):
        assert quota.take("m") > 0 and quota.offline
        clock[0] += 5
    assert quota.used_today("m") == 0 and quota.used_since(0) == 0
    there[0] = True
    assert quota.take("m") == 0.0 and not quota.offline
    assert quota.used_today("m") == 1 and quota.used_since(clock[0]) == 1
    assert quota.was_offline(clock[0] - 10, clock[0]) and not quota.was_offline(clock[0] + 1, clock[0] + 9)


def test_a_pause_uses_no_call_and_old_failures_are_forgotten(shared):
    clock, one, _ = shared
    for _ in range(3):
        one.record("m", False)
    for _ in range(4):
        one.take("m")
    assert one.used_today("m") == 0
    clock[0] += 301
    assert one.take("m") == 0.0


def test_the_ceiling_counts_all_models_together(tmp_path, monkeypatch):
    monkeypatch.setenv("VAIDH_CALL_CEILING", "3")
    limits = {"m": ModelLimit(per_minute=50, per_day=500), "n": ModelLimit(per_minute=50, per_day=500)}
    quota = Quota(tmp_path / "q.sqlite", limits)
    assert [quota.take(model) for model in ("m", "n", "m")] == [0.0] * 3
    assert quota.left_under_ceiling() == 0
    with pytest.raises(DailyLimitReached, match="ceiling of 3"):
        quota.take("n")


# --- the rule for affected trials -------------------------------------------------------------------
@pytest.fixture
def quick(tmp_path):
    made = []
    config = load_config()
    changes = {"retry_wait": 0.01, "max_retries": 2}
    config = config.model_copy(update={"workspace": config.workspace.model_copy(update=changes)})

    def go(model, strategy):
        run = matter(tmp_path / f"{strategy}-{len(made)}", model, strategy=strategy, config=config)
        made.append(run)
        return run

    yield go
    for run in made:
        run.close()


def failing(times: int, module: str):
    """A model that works, except that the first requests of one module fail at the provider."""
    only = plan(task("t1", call("read_document", doc_id="larch-notice")))
    works = ScriptedModel(planner=[only], task=[step()], report=[report()])
    final = {"reviews": [], "tool_calls": [], "finished": True, "final": report()}
    left = times

    def respond(request):
        nonlocal left
        if request["module"] == module and left:
            left -= 1
            return PROVIDER_ERROR
        return say(request, final) if request["module"] == "baseline_report" else works(request)

    return respond


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_one_rule_marks_a_lost_step_in_every_strategy_and_forgives_a_recovered_one(quick, strategy):
    module = "baseline_report" if strategy == "single" else "report"
    lost = serve(quick(failing(3, module), strategy), "tomasz", "What is open?")
    assert lost["infrastructure_affected"] == ["step_removed"] and lost["failure"]
    recovered = serve(quick(failing(1, module), strategy), "tomasz", "What is open?")
    assert recovered["infrastructure_affected"] == [] and not recovered["failure"]


def test_errors_that_use_up_the_budget_count_and_a_full_budget_without_errors_does_not(quick):
    run = quick(failing(1, "report"), "adaptive")
    serve(run, "tomasz", "What is open?")
    used = run.store.one("SELECT COUNT(*) AS n FROM llm_calls WHERE turn = 1")["n"]
    assert affected(run.store, 1, used + 2) == ["budget_exhausted"]
    assert affected(run.store, 1, used + 3) == []
    clean = quick(failing(0, "report"), "adaptive")
    serve(clean, "tomasz", "What is open?")
    assert affected(clean.store, 1, 1, "the time limit for one request passed") == []


def test_an_affected_trial_is_kept_and_run_again_exactly_once(monkeypatch, tmp_path):
    results = iter([["step_removed"], ["budget_exhausted"], [], ["step_removed"], []])
    line = {"cut_by_call_limit": False}

    def trial(history, case, orchestration, memory, model, variant, parts, lesson):
        about = {"case": case["id"], "orchestration": orchestration, "memory": memory}
        return {**about, **line, "infrastructure_affected": next(results)}

    monkeypatch.setattr(compare, "trial", trial)
    monkeypatch.setattr(compare, "room_left", lambda: None)
    cells = [compare.cell(tmp_path, {"id": "c"}, name, "structured", None) for name in STRATEGIES]
    assert [len(attempts) for attempts in cells] == [2, 1, 2]
    first, clean = compare.views(cells)
    assert [x["attempt"] for x in first] == [1, 1, 1]
    assert [x.get("attempt") for x in clean] == [None, 1, 2]
    assert clean[0]["not_run"] == "no clean attempt", "a second affected attempt is not run a third time"

    monkeypatch.setattr(compare, "room_left", lambda: 3)
    assert "not_run" in compare.cell(tmp_path, {"id": "c"}, "single", "structured", None)[0]


# --- the commit -------------------------------------------------------------------------------------
def test_every_run_records_its_commit_and_a_resumed_run_each_change(quick, monkeypatch):
    run = quick(failing(0, "report"), "adaptive")
    now = {"commit": "a" * 40, "clean": True, "changed_files": 0}
    monkeypatch.setattr("vaidh.supervisor.living.code_version", lambda: now)
    serve(run, "tomasz", "What is open?")
    serve(run, "tomasz", "And now?")
    assert [x["version"]["commit"] for x in run.store.load_state("code")] == ["a" * 40]
    monkeypatch.setattr("vaidh.supervisor.living.code_version", lambda: {**now, "commit": "b" * 40})
    serve(run, "tomasz", "And later?")
    assert [x["version"]["commit"][0] for x in run.store.load_state("code")] == ["a", "b"]


def test_the_commit_is_read_from_git():
    found = version.code_version()
    assert len(found["commit"]) == 40 and found["clean"] == (found["changed_files"] == 0)
