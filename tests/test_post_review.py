"""The runs after the review: they start from a clean copy, wait for the provider and keep to their limit."""

from __future__ import annotations

import gzip
import hashlib
import json
from types import SimpleNamespace

import pytest
from conftest import needs_data

from eval import blocks, checked, compare, freeze, lesson_transfer, long_case, post_review, provider, states
from eval.blocks import AGENT, Block, Set
from vaidh.core.config import ROOT, ModelLimit
from vaidh.supervisor.quota import Quota


# --- the supplied states --------------------------------------------------------------------------
def test_a_comparison_starts_on_a_copy_without_any_run(tmp_path):
    """The history is not here. Its state comes from the repository, byte for byte."""
    folder = compare.copy_state(tmp_path / "live-story-2", "E01-event", "one-trial")
    about = states.index()["live-story-2-E01-event.sqlite.gz"]
    assert hashlib.sha256((folder / "state.sqlite").read_bytes()).hexdigest() == about["sha256"]


def test_every_history_that_a_runner_needs_is_supplied():
    supplied = {(about["run"], name) for name, about in states.index().items()}
    runs = {run for run, _ in supplied}
    assert {blocks.HISTORY, "m3-story-to-e04", "m4-base-e06", lesson_transfer.SOURCE} <= runs
    for point in ("E01-event", "E05-event", "E06-event", "E14-served"):
        assert (blocks.HISTORY, f"{blocks.HISTORY}-{point}.sqlite.gz") in supplied


def test_a_supplied_state_never_replaces_a_run_and_a_damaged_one_is_refused(tmp_path, monkeypatch):
    own = tmp_path / "runs" / "story"
    own.mkdir(parents=True)
    monkeypatch.setattr(states, "STATES", tmp_path)
    monkeypatch.setattr(states, "INDEX", tmp_path / "index.json")
    entry = {"run": "story", "file": "01-E01-event.sqlite", "sha256": hashlib.sha256(b"good").hexdigest()}
    (tmp_path / "index.json").write_text(json.dumps({"a.gz": entry}), "utf-8")
    (tmp_path / "a.gz").write_bytes(gzip.compress(b"bad"))
    assert states.ensure("story", tmp_path / "runs") == [], "the run is here, so nothing is written"
    own.rmdir()
    with pytest.raises(SystemExit, match="not the file"):
        states.ensure("story", tmp_path / "runs")


def test_git_does_not_change_line_ends_inside_a_state():
    assert "*.gz binary" in (ROOT / ".gitattributes").read_text("utf-8").splitlines()


# --- waiting for the provider ---------------------------------------------------------------------
@pytest.fixture
def quota(tmp_path, monkeypatch):
    monkeypatch.setenv(provider.SWITCH, "1")
    monkeypatch.setenv("VAIDH_LLM_MODE", "measure")
    return Quota(tmp_path / "q.sqlite", {AGENT: ModelLimit(per_minute=15, per_day=500)})


def test_a_run_waits_after_an_error_until_a_test_request_is_answered(quota):
    assert provider.wait(quota=quota) == 0, "nothing was sent yet"
    quota.record(AGENT, False)
    slept, answers = [], iter([False, False, True])
    assert provider.wait(lambda q: next(answers), slept.append, quota) == 3
    assert slept == [60, 120, 300], "the waits grow"
    quota.record(AGENT, True)
    assert provider.wait(quota=quota) == 0


def test_a_provider_that_stays_overloaded_stops_the_work_and_says_so(quota):
    quota.record(AGENT, False)
    with pytest.raises(provider.StillOverloaded, match="Start the same command again later"):
        provider.wait(lambda q: False, lambda s: None, quota)


def test_only_the_post_review_runner_waits(quota, monkeypatch):
    monkeypatch.delenv(provider.SWITCH)
    quota.record(AGENT, False)
    assert provider.wait(quota=quota) == 0


# --- limits --------------------------------------------------------------------------------
def test_errors_of_the_provider_do_not_use_up_the_limit_of_a_block(tmp_path, monkeypatch):
    """Each run sends 30 requests, and 25 of them end with an error."""
    sent = {"all": 0, "answered": 0, "ceilings": []}

    def execute(command, env):
        sent["ceilings"].append(int(env["VAIDH_CALL_CEILING"]))
        sent["all"], sent["answered"] = sent["all"] + 30, sent["answered"] + 5
        return 0, "", "", False

    for name, value in {
        "LOGS": tmp_path, "OUT": tmp_path, "execute": execute, "code_version": lambda: {"clean": False},
        "agent_calls_since": lambda at: sent["all"], "answered_since": lambda at: sent["answered"],
        "agent_calls_today": lambda: 100 + sent["all"],
    }.items():  # fmt: skip
        monkeypatch.setattr(blocks, name, value)
    monkeypatch.setattr(blocks.connection, "online", lambda: True)
    monkeypatch.setattr(provider, "wait", lambda: 0)
    sets = [Set(f"s{n}", {AGENT: 10}, [["x", str(n)]]) for n in range(4)]
    one = Block("b", 1, lambda _: sets, cap=40, may_send=lambda: 450 - sent["all"])
    report = blocks.run_block(one, room=lambda: {AGENT: 500})
    assert report["status"] == "complete", "20 answered calls are under the limit of 40"
    assert set(sent["ceilings"]) == {550}, "all requests together never pass 450"


def test_the_plan_fits_the_total_and_names_every_block():
    expected = {name: blocks.total(b.sets(b.trials))[AGENT] for name, b in post_review.BLOCKS.items()}
    assert sum(expected.values()) <= post_review.TOTAL == 450
    assert all(expected[name] <= b.cap for name, b in post_review.BLOCKS.items() if b.cap)
    first_six = [n for n in expected if not n.startswith("g")]
    assert [n[0] for n in first_six] == list("abcdef")
    assert sum(expected[n] for n in first_six) * blocks.ERRORS <= post_review.TOTAL


def test_nothing_starts_without_the_second_record_or_after_a_change(tmp_path, monkeypatch):
    monkeypatch.setattr(post_review, "RECORD", tmp_path / "frozen.json")
    assert "not written yet" in (post_review.ready() or "")
    (tmp_path / "frozen.json").write_text("{}", "utf-8")
    monkeypatch.setattr(post_review, "changed", lambda path: ["src/a.py"])
    assert "src/a.py" in (post_review.ready() or "")
    monkeypatch.setattr(post_review, "changed", lambda path: [])
    assert post_review.ready() is None


def test_a_hard_stop_in_the_rollback_block_does_not_lock_the_runner_out(tmp_path, monkeypatch):
    """The worse prompt was active when the power went. That is a changed frozen file, so nothing started."""
    prompts, folder = tmp_path / "prompts", tmp_path / "rollback" / post_review.ROLLBACK
    prompts.mkdir()
    (prompts / "active.json").write_text("worse", "utf-8")
    monkeypatch.setattr(post_review, "RUNS_DIR", tmp_path)
    assert not post_review.restore_prompts(prompts), "nothing to do before the block has begun"
    folder.mkdir(parents=True)
    (folder / "begun.json").write_text(json.dumps({"at": 1, "pointer": "good"}), "utf-8")
    assert post_review.restore_prompts(prompts) and (prompts / "active.json").read_text("utf-8") == "good"
    (folder / "report.json").write_text("{}", "utf-8")
    assert not post_review.restore_prompts(prompts), "a finished block is left alone"


def test_the_fake_mode_reaches_the_runs_of_a_block(monkeypatch, tmp_path):
    """Before, `eval.blocks run` called the real model whatever VAIDH_LLM_MODE said."""
    modes = []
    monkeypatch.setattr(blocks, "LOGS", tmp_path)
    monkeypatch.setattr(blocks, "keep_awake", lambda: None)
    monkeypatch.setattr(blocks, "run_all", lambda found, mode="measure", *a: modes.append(mode) or 0)
    monkeypatch.setenv("VAIDH_LLM_MODE", "fake")
    blocks.main(["run", "task4"])
    monkeypatch.delenv("VAIDH_LLM_MODE")
    blocks.main(["run", "task4"])
    assert modes == ["fake", "measure"]


# --- single runs --------------------------------------------------------------------------------
def test_a_common_case_that_errors_shaped_is_kept_and_made_again_once(tmp_path, monkeypatch):
    lines = iter([["step_removed"], [], []])

    def check(command, **_):
        reasons = {"metadata": {"infrastructure_affected": next(lines)}}
        line = {
            "case_id": "C",
            "passed": not reasons["metadata"]["infrastructure_affected"],
            "result": reasons,
        }
        out = command[command.index("--output") + 1]
        with open(out, "w", encoding="utf-8") as file:
            json.dump([line], file)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(checked.subprocess, "run", check)
    line = checked.one_case("C", tmp_path / "C-1.json", "agent.py", [], {}, again=True)
    assert line["passed"] and checked.affected(checked.saved(tmp_path / "C-1.affected.json") or {})


def test_the_long_history_goes_on_by_itself_after_a_failed_step(tmp_path, monkeypatch):
    built = []
    monkeypatch.setattr(long_case.session, "run_folder", lambda name: tmp_path / name)
    monkeypatch.setattr(long_case.session, "build_options", lambda: None)
    monkeypatch.setattr(long_case, "build", lambda folder, options: built.append(folder) or {})
    monkeypatch.setattr(long_case, "usable", lambda folder: len(built) >= 3)
    monkeypatch.setattr("sys.argv", ["long_case", "--name", "h", "--tries", "4"])
    long_case.main()
    assert len(built) == 3


@needs_data
def test_a_lesson_is_tried_on_the_first_other_request_that_its_words_fit():
    cases = lesson_transfer.targets()
    lesson = {"text": "t", "trigger": "hearing reminder", "status": "candidate"}
    lesson |= {"source_run": lesson_transfer.SOURCE}
    found = lesson_transfer.choose([lesson], cases)
    assert found and found[1]["id"] == "catch-up", "the first in the declared order with one of the words"
    assert lesson_transfer.choose([{**lesson, "trigger": "xylophone"}], cases) is None
    assert lesson_transfer.choose([{**lesson, "status": "rejected"}], cases) is None


# --- two frozen versions --------------------------------------------------------------------------
def test_the_freeze_check_knows_both_versions(tmp_path, monkeypatch):
    first, second = tmp_path / "1.json", tmp_path / "2.json"
    here = freeze.hashes(("config",))
    first.write_text(json.dumps({"folders": ["config"], "files": {**here, "config/old.toml": "0"}}), "utf-8")
    second.write_text(json.dumps({"folders": ["config"], "files": here}), "utf-8")
    monkeypatch.setattr(freeze, "at_tag", lambda tag, folders: None if tag == "a" else here)
    one, two, three = freeze.which({"a": first, "b": second, "c": tmp_path / "none.json"})
    assert "1 files here are different" in one and "tag not found" in one
    assert "record and tag agree" in two and "the files here are this version" in two
    assert "no record yet" in three
