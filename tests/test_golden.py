"""The golden set is checked, and the checker is checked with planted mistakes."""

from __future__ import annotations

import json
from datetime import date

import pytest

from eval import golden_check
from vaidh.adapter import scenario_from_case

needs_data = pytest.mark.skipif(not golden_check.DATA.exists(), reason="the data folder is not here")
WHOLE = json.loads(golden_check.MANIFEST.read_text(encoding="utf-8"))


def problems(tmp_path, change) -> list[str]:
    whole = json.loads(json.dumps(WHOLE))
    change(whole, {i["id"]: i for i in whole["items"]})
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(whole), encoding="utf-8")
    return golden_check.check(path, today=date(2027, 1, 1))["problems"]


def test_the_golden_set_is_sound_and_only_what_the_author_read_is_called_reviewed():
    found = golden_check.check()
    assert found["problems"] == []
    assert 30 <= found["items"] <= 40
    assert set(found["by_difficulty"]) == golden_check.DIFFICULTIES
    items = json.loads(golden_check.MANIFEST.read_text("utf-8"))["items"]
    reviewed = {i["id"] for i in items if i["status"] == "reviewed"}
    assert reviewed == {"T4-window-E02", "T4-window-E05", "T4-window-E08"}
    assert len(found["unreviewed"]) == found["items"] - len(reviewed)


def test_mistakes_of_form_are_found(tmp_path):
    def change(whole, items):
        whole["files"]["eval/labels/task2_memory.json"] = "0" * 64
        items["T2-catch-up"]["status"] = "reviewed"
        items["T1-first-brief"]["input"] = items["T1-hearing-reminder"]["input"]
        items["R-lost-owner"]["tests"] = ["tests/test_commitments.py::test_that_nobody_wrote"]
        items["T3-D02"]["difficulty"] = "hard"

    found = "\n".join(problems(tmp_path, change))
    for words in ("not the version", "needs a reviewer", "same input as", "does not exist", "'hard'"):
        assert words in found


@needs_data
def test_a_wrong_quote_a_wrong_version_and_a_leak_are_found(tmp_path):
    def change(whole, items):
        items["T1-first-brief"]["sources"][0]["quote"] = "it has received INR 90,000"
        items["F3-quoted-rule"]["sources"][0]["version"] = "clean_v2"
        items["F3-overruled"]["sources"][0]["start"] += 3
        items["T2-catch-up"]["split"] = "frozen"

    found = "\n".join(problems(tmp_path, change))
    assert "T1-first-brief: the quote is not in matter-a-petition v1" in found
    assert "has no version clean_v2" in found and "F3-overruled: the quote is not at" in found
    assert "both splits use E02" in found


@needs_data
def test_a_frozen_item_may_not_use_a_judgment_that_development_met(tmp_path):
    def change(whole, items):
        items["T3-claims-wrong-role"]["split"] = "frozen"
        whole["items"] = [items["T3-claims-wrong-role"]]

    assert any("frozen, but" in p for p in problems(tmp_path, change))


def test_the_common_cases_have_the_supplied_form():
    for item in WHOLE["items"]:
        if "case" in item["input"]:
            case = json.loads((golden_check.ROOT / item["input"]["case"]).read_text(encoding="utf-8"))
            assert scenario_from_case(case).documents
