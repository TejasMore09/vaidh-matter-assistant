"""The wrapper around check.py: a result is made once, and one that was cut off is kept and made again."""

from __future__ import annotations

import json
import subprocess
from typing import Any

import pytest

from eval import checked


@pytest.fixture
def world(tmp_path, monkeypatch):
    state: dict[str, Any] = {"runs": 0, "cut": 0}

    def run(command, **_):
        state["runs"] += 1
        out = command[command.index("--output") + 1]
        line = {"case_id": command[command.index("--only") + 1], "trial": 1}
        cut = state["runs"] <= state["cut"]
        line |= {"passed": False, "error": "timed out"} if cut else {"passed": True, "result": {}}
        with open(out, "w") as file:
            file.write(json.dumps([line]))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(checked.subprocess, "run", run)
    monkeypatch.setattr(checked.connection, "online", lambda: True)
    monkeypatch.setattr(checked, "_was_offline", lambda began: state["runs"] <= state["cut"])
    monkeypatch.setenv("VAIDH_LLM_MODE", "measure")
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps([{"id": "X1"}, {"id": "X2"}]))
    files = ["--cases", str(cases), "--expected", str(cases)]
    state["args"] = ["agent.py", *files, "--output", str(tmp_path / "out.json"), "--repeat", "2"]
    return state


def test_only_missing_results_are_made(world, tmp_path):
    checked.main(world["args"])
    assert world["runs"] == 4
    (tmp_path / "out.parts" / "X2-2.json").write_text('[{"case')  # the power went while it was written
    checked.main(world["args"])
    assert world["runs"] == 5
    lines = json.loads((tmp_path / "out.json").read_text())
    assert [(x["case_id"], x["trial"]) for x in lines] == [("X1", 1), ("X1", 2), ("X2", 1), ("X2", 2)]


def test_a_run_cut_off_by_the_network_is_kept_and_made_again(world, tmp_path):
    world["cut"] = 1
    checked.main([*world["args"], "--only", "X1"])
    assert world["runs"] == 3 and (tmp_path / "out.parts" / "X1-1.cut-off-1.json").exists()
    assert all(x["passed"] for x in json.loads((tmp_path / "out.json").read_text()))


def test_a_run_that_failed_by_itself_is_not_made_again(world, monkeypatch, tmp_path):
    world["cut"] = 1
    monkeypatch.setattr(checked, "_was_offline", lambda began: False)
    checked.main([*world["args"], "--only", "X1"])
    assert world["runs"] == 2 and not json.loads((tmp_path / "out.json").read_text())[0]["passed"]


def test_a_run_that_somebody_stopped_is_no_failure_of_the_system(world, tmp_path):
    """Closing the window killed the agent. The rollback check then took this for the fault of a prompt."""
    parts = tmp_path / "out.parts"
    parts.mkdir()
    error = "Command '['python', 'agent.py']' returned non-zero exit status {}."
    line = {"case_id": "X1", "trial": 1, "passed": False}
    (parts / "X1-1.json").write_text(json.dumps([{**line, "error": error.format(143)}]))
    (parts / "X1-2.json").write_text(json.dumps([{**line, "error": error.format(1)}]))
    checked.main([*world["args"], "--only", "X1"])
    assert world["runs"] == 1 and (parts / "X1-1.stopped-1.json").exists()
    assert [x["passed"] for x in json.loads((tmp_path / "out.json").read_text())] == [True, False]
