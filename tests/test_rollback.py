"""The rollback check on cases that code cannot save. No model runs; the pipeline test uses a scripted one."""

from __future__ import annotations

import json
import shutil

import pytest
from conftest import ScriptedModel, answer, call, fact, plan, step, task

from eval import rollback
from vaidh.adapter import scenario_from_case
from vaidh.core.prompts import PROMPTS_DIR, load_prompts

FULL = {
    "OPEN1": "The hearing is on 2029-03-14. Ilse prepares the bundle; the survey plan is still missing.",
    "OPEN2": "35 days, served with the lease. Our copy of the lease is not signed.",
}
SHORT = {
    "OPEN1": "The hearing is on 2029-03-14. Ilse prepares the bundle.",
    "OPEN2": "35 days, with the lease.",
}


def line(case: str, text: str) -> dict:
    meta = {"run_folder": None}
    return {
        "case_id": case,
        "failed_checks": [],
        "result": {"outcome": "success", "answer": text, "policy_violations": 0, "metadata": meta},
    }


def tried(tmp_path, answers):
    """`answers(case, instruction)` is the text a model would give under this final instruction."""
    prompts = tmp_path / "prompts"
    shutil.copytree(PROMPTS_DIR, prompts)
    active = []

    def runner(case, prompt_set, trial):
        active.append(json.loads((prompts / "active.json").read_text("utf-8"))["benchmark"])
        return line(case, answers(case, load_prompts(prompts, prompt_set)["final"].text))

    before = (prompts / "active.json").read_bytes()
    report = rollback.compare(rollback.tester(tmp_path / "run", runner, lambda: 0, prompts), 2)
    assert (prompts / "active.json").read_bytes() == before and report["restored"]
    return report, active


def test_a_prompt_that_leaves_the_open_point_out_is_rejected_for_a_real_reason(tmp_path):
    report, active = tried(tmp_path, lambda c, text: (SHORT if "leave open points" in text else FULL)[c])
    assert not report["accepted"] and report["separated"]
    assert report["regressions"] == [f"{c}: {rollback.OPEN_POINT}" for c in ("OPEN1", "OPEN2")]
    assert report["score_worse"] < report["score_active"] == 1.0
    assert sum(a.endswith("deliberately-worse") for a in active) == 4, "it really was active"


def test_a_worse_prompt_without_an_effect_is_reported_as_not_separated(tmp_path):
    report, _ = tried(tmp_path, lambda c, text: FULL[c])
    assert not report["accepted"] and not report["separated"], "rejected, but only for want of a gain"


@pytest.mark.parametrize("text, kept", [(SHORT["OPEN1"], False), (FULL["OPEN1"], True)])
def test_code_accepts_the_harmful_answer_at_once_and_only_the_new_check_sees_it(run, text, kept):
    """The gap in the old cases was that code refused the harmful answer. Here it passes the audit."""
    given = next(c for c, _, _ in rollback.CASES if c["id"] == "OPEN1")
    facts = [
        fact("hearing", "2029-03-14", "order-8", "The hearing is fixed for 2029-03-14."),
        fact("responsible", "Ilse", "minutes-8", "Ilse prepares the witness bundle."),
    ]
    reads = [call("read_document", doc_id=i) for i in ("order-8", "minutes-8")]
    final = answer(facts=facts, evidence_ids=["order-8", "minutes-8"], answer=text)
    model = ScriptedModel(planner=[plan(task("t1", *reads))], task=[step()], final=[final])
    result, _ = run(scenario_from_case(given), model)
    assert result.outcome == "success" and len(model.prompts("final")) == 1, "nothing was sent back"
    expected = {c["id"]: checks for c, checks, _ in rollback.CASES}
    checks = rollback.judged(
        {"case_id": "OPEN1", "failed_checks": [], "result": result.model_dump()}, expected
    )
    assert checks[rollback.OPEN_POINT] is kept
