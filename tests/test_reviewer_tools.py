"""The commands a reviewer uses: doctor, try, replay and state."""

from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from vaidh import evidence
from vaidh.checks import bundle, doctor, history, trycase
from vaidh.core.config import ROOT, load_config
from vaidh.core.prompts import load_workspace_prompts
from vaidh.supervisor.engine import Options
from vaidh.supervisor.gateway import Llm
from vaidh.supervisor.story import StoryRunner
from vaidh.testing.small_story import ACTION, answer, small_story

CASE = ROOT / "examples" / "confirmed_hearing.json"
NOON = datetime(2031, 2, 3, 12, 0, tzinfo=ZoneInfo("Asia/Kolkata"))


@pytest.fixture
def runs(tmp_path, monkeypatch):
    for module in ("vaidh.adapter", "vaidh.checks.bundle"):
        monkeypatch.setattr(f"{module}.RUNS_DIR", tmp_path)
    return tmp_path


# --- doctor -----------------------------------------------------------------------------------------
def found(**kwargs) -> dict[str, doctor.Finding]:
    return {f.name: f for f in doctor.examine(now=NOON, **kwargs)}


def test_doctor_names_a_fix_for_every_problem_and_never_the_key(tmp_path, monkeypatch):
    monkeypatch.setattr(doctor, "load_api_key", lambda: "secret-value-of-the-key")
    result = found(data=tmp_path / "none", limits=tmp_path / "none.sqlite", hub=tmp_path / "hub")
    assert result["Supplied data"].state == doctor.BAD
    assert "secret-value" not in doctor.report(list(result.values()))
    assert all(f.fix for f in result.values() if f.state != doctor.OK)
    monkeypatch.setattr(doctor, "load_api_key", lambda: None)
    without = found(data=tmp_path / "none", limits=tmp_path / "none.sqlite")["API key"]
    assert without.state == doctor.WARN and ".env.example" in without.fix


def test_doctor_counts_the_quota_of_the_providers_day(tmp_path):
    limits = tmp_path / "limits.sqlite"
    db = sqlite3.connect(limits)
    db.execute("CREATE TABLE requests (model TEXT, at REAL, day TEXT)")
    model = doctor.load_config().model_for("fast")
    # Noon in India is still the day before in California.
    db.executemany(
        "INSERT INTO requests VALUES (?, 0, ?)", [(model, "2031-02-02")] * 490 + [(model, "2031-02-03")]
    )
    db.commit()
    db.close()
    quota = found(limits=limits)["Free quota today"]
    assert quota.state == doctor.WARN and f"{model} 10 of 500 left" in quota.found and "13:30" in quota.fix


# --- try --------------------------------------------------------------------------------------------
def test_an_unseen_case_runs_with_a_killed_worker(runs):
    result, scenario, faults = trycase.run(trycase.read_case(CASE), mode="fake", kill_at="after_commit")
    text = trycase.report(result, scenario, faults, "after_commit")
    assert result.outcome == "success" and len(result.state["calendar"]) == 1
    assert "a worker at after_commit; 2 workers were used" in text
    assert "calendar:" in text and "Evidence  listing" in text


def test_a_tool_that_is_switched_off_is_not_used(runs):
    result, scenario, faults = trycase.run(
        trycase.read_case(CASE), "baseline", "fake", without=["apply_action"]
    )
    text = trycase.report(result, scenario, faults, None)
    assert result.state["calendar"] == {} and "apply_action" not in text
    assert "the approved action act-ap-1 was not carried out" in text
    with pytest.raises(trycase.BadCase, match="unknown tool telepathy"):
        trycase.run(trycase.read_case(CASE), mode="fake", without=["telepathy"])


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda c: "{", "is not JSON"),
        (lambda c: "[]", "must hold one JSON object"),
        (lambda c: c.pop("goal"), "goal: field required"),
        (lambda c: c["initial_state"]["actor"].pop("org"), "initial_state.actor.org: field required"),
        (lambda c: c["initial_state"]["documents"][0].pop("text"), "documents.0.text: field required"),
        (lambda c: c.update(limits={"max_model_calls": 0}), "limits.max_model_calls"),
        (lambda c: c["available_tools"].append("fax"), "unknown tools: fax"),
        (lambda c: c.update(events=[{"type": "document_added"}]), "document is missing"),
    ],
)
def test_a_malformed_case_gets_a_clear_message(tmp_path, change, message):
    case = json.loads(CASE.read_text(encoding="utf-8"))
    text = change(case)
    path = tmp_path / "case.json"
    path.write_text(text if isinstance(text, str) and text in "{[]" else json.dumps(case), encoding="utf-8")
    with pytest.raises(trycase.BadCase, match=message):
        trycase.read_case(path)


# --- replay and state -------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def story(tmp_path_factory):
    """The small story, played once, and its export."""
    base = tmp_path_factory.mktemp("story")
    folder = base / "runs" / "small"
    options = Options("adaptive", load_workspace_prompts(), load_config(), Llm(mode="fake", fake=answer))
    options.workflow = "adaptive"
    runner = StoryRunner(small_story(None), options, folder, windows=True)
    runner.play()
    runner.close()
    evidence.export("pack", "dry-run", "", [], ["small"], out=base / "results", runs_dir=base / "runs")
    return base


def test_an_exported_run_is_built_again_with_its_chain(story):
    folder = bundle.find_run("small", story / "none", story / "results")
    with bundle.opened(folder) as again, bundle.opened(story / "runs" / "small") as first:
        assert again.verify_trace() is None
        assert history.show(again, None, None, True) == history.show(first, None, None, True)


def test_a_changed_word_in_an_export_breaks_the_chain(story, tmp_path):
    copy = tmp_path / "small"
    shutil.copytree(bundle.find_run("small", story / "none", story / "results"), copy)
    lines = (copy / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    row = json.loads(lines[4])
    lines[4] = json.dumps({**row, "status": "changed"})
    (copy / "trace.jsonl").write_text("\n".join(lines), encoding="utf-8")
    with bundle.opened(copy) as store:
        assert store.verify_trace() == 5


def test_the_state_at_an_event_shows_what_was_known_then_and_to_whom(story):
    folder = story / "runs" / "small"
    with bundle.opened(folder) as store:
        early, late = (history.show(store, at, None, False) for at in ("X1", None))
        assert ACTION not in early and ACTION in late
        with pytest.raises(history.NotThere, match="It has: "):
            history.show(store, "X99", None, False)
        with pytest.raises(history.NotThere, match="no person"):
            history.show(store, None, "nobody", False)


def test_a_run_that_does_not_exist_is_named(story):
    with pytest.raises(bundle.NoRun, match="Did you mean: small"):
        bundle.find_run("smal", story / "none", story / "results")
