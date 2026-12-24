"""Submitted runs are scored again offline, and a changed one is noticed."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from eval import replay
from vaidh.checks.bundle import RESULTS_DIR

needs_data = pytest.mark.skipif(not replay.STORY.exists(), reason="the data folder is not here")


def one_run(bundle: str, starts: str) -> str:
    return sorted(p.name for p in (RESULTS_DIR / bundle / "runs").glob(f"{starts}*"))[0]


@needs_data
@pytest.mark.parametrize(
    ("bundle", "starts", "scorer"),
    [
        ("m2-live-story-2", "", "story check: 11 of 12 pass, saved 11"),
        ("m1-full-run-1-proposed", "", "supplied checker on"),
        ("m2-task2-memory", "cmp-catch-up", "saved in m2_task2"),
        ("m3-investigation", "inv-R01", "saved in m3_research_scored"),
    ],
)
def test_a_submitted_run_gets_the_score_it_was_submitted_with(bundle, starts, scorer):
    report = replay.replay(one_run(bundle, starts))
    assert not report.failed, "\n".join(report.lines)
    assert any(scorer in line for line in report.lines)
    assert any("fit the hash chain" in line for line in report.lines)


def test_a_changed_score_and_a_changed_file_are_noticed(tmp_path):
    name = one_run("m2-task2-memory", "cmp-catch-up")
    copy = Path(tmp_path) / "pack"
    shutil.copytree(RESULTS_DIR / "m2-task2-memory", copy)
    for path in copy.glob("*_scored.json"):
        found = json.loads(path.read_text(encoding="utf-8"))
        for attempt in found["attempts"]:
            if attempt["run"] == name:
                items = attempt["score"]["items"]
                items[next(k for k, v in items.items() if v != "wrong")] = "wrong"
        path.write_text(json.dumps(found), encoding="utf-8")
    report = replay.replay(str(copy / "runs" / name))
    assert report.failed
    text = "\n".join(report.lines)
    assert "changed: " in text and "not as saved in" in text
