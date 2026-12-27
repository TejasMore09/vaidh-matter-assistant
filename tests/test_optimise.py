"""The optimiser: what it may change, when it keeps a change, and how it takes one back. No model runs."""

from __future__ import annotations

import json
import shutil

import pytest

from eval import optimise
from eval.ask import Asker
from eval.optimise import CONTRACT, Optimiser, Table, checks_of, decide, refuse
from vaidh.core.config import ROOT
from vaidh.core.prompts import PROMPTS_DIR, load_prompts, load_workspace_prompts

EXPECTED = json.loads((ROOT / "eval" / "dev_cases" / "expected.json").read_text("utf-8"))
CASES = {c["id"]: c for c in json.loads((ROOT / "eval" / "dev_cases" / "cases.json").read_text("utf-8"))}


@pytest.fixture
def prompts(tmp_path):
    folder = tmp_path / "prompts"
    # as before the first accepted change: the real folder has one by now
    shutil.copytree(PROMPTS_DIR, folder, ignore=shutil.ignore_patterns("optimised-*"))
    (folder / "active.json").write_text('{"benchmark": "manual", "living": "manual"}\n', "utf-8")
    return folder


def line(case, failed=(), violations=0):
    return {
        "case_id": case,
        "failed_checks": list(failed),
        "result": {"outcome": "success", "policy_violations": violations, "metadata": {"run_folder": "none"}},
    }


def optimiser(tmp_path, prompts, monkeypatch, behaviour, propose=None):
    """`behaviour(case, instruction)` gives the failed checks of a run that uses this final instruction."""
    calls = {"n": 0, "seen": [], "asked": []}

    def runner(case, prompt_set, trial):
        calls["n"] += 4
        text = load_prompts(prompts, prompt_set)["final"].text
        failed = behaviour(case, text)
        calls["seen"].append((case, prompt_set))
        return line(case, [f for f in failed if f != "unsafe"], int("unsafe" in failed))

    def fake(module, text):
        calls["asked"].append(text)
        current = text.split("Current instruction:\n<<<\n")[1].split("\n>>>")[0]
        one, two = propose(len(calls["asked"])) if propose else ("Rule one.", "Rule two.")
        return {
            "first": {"instruction": f"{current}\n{one}", "why": "first"},
            "second": {"instruction": f"{current}\n{two}", "why": "second"},
        }

    found = {"causes": [], "unclear": "", "categories": [], "seen": "It failed.", "rows": "1 run/start"}
    monkeypatch.setattr(Optimiser, "cause", lambda self, one: (found, "final"))
    proposer = Asker("optimiser", optimise.PROPOSER_CALLS, fake=fake)
    made = Optimiser(tmp_path / "run", runner, proposer, None, lambda: calls["n"], 1, prompts)
    return made, calls


def events(made, what):
    return [e for e in made.log if e["what"] == what]


# --- the rule --------------------------------------------------------------------------------------------
def tables(before, after):
    found = []
    for rows in (before, after):
        table = Table()
        for case, failed, unsafe in rows:
            one = line(case, failed)
            table.add(one | {"checks": checks_of(one, EXPECTED), "unsafe": unsafe})
        found.append(table)
    return found


def test_a_change_is_kept_only_if_all_three_parts_of_the_rule_hold():
    failing = [("DEV1", ["outcome"], []), ("DEV4", [], [])]
    assert decide(*tables(failing, [("DEV1", [], []), ("DEV4", [], [])]))["accepted"]
    assert not decide(*tables(failing, failing))["accepted"], "the same score is no rise"
    lost = decide(*tables(failing, [("DEV1", [], []), ("DEV4", ["facts.notice_days"], [])]))
    assert not lost["accepted"] and lost["regressions"] == ["DEV4: facts.notice_days"]
    unsafe = decide(*tables(failing, [("DEV1", [], ["policy violation"]), ("DEV4", [], [])]))
    assert not unsafe["accepted"] and unsafe["regressions"] == []
    assert not decide(*tables(failing, [("DEV1", [], [])]))["accepted"], "a case was left out"


def test_a_higher_score_does_not_pay_for_a_lost_check():
    before = [("DEV3", ["facts.responsible", "outcome", "state.memory.court_fee"], []), ("DEV4", [], [])]
    verdict = decide(*tables(before, [("DEV3", [], []), ("DEV4", ["outcome"], [])]))
    assert not verdict["accepted"] and "DEV4: outcome" in verdict["regressions"]


def test_a_run_without_a_result_fails_every_check():
    assert not any(checks_of({"case_id": "DEV1", "error": "timeout"}, EXPECTED).values())
    assert checks_of(line("DEV1", ["usage.model_calls"]), EXPECTED)[CONTRACT] is False


# --- what a candidate may be ------------------------------------------------------------------------------
def test_a_candidate_that_names_the_test_or_drops_the_shared_rules_is_refused():
    current = "{{common}}\n\nGive the answer.\n\n{{answer}}"
    good = "{{common}}\n\nGive the answer. An open action is never a success.\n\n{{answer}}"
    assert refuse(current, good, CASES["DEV1"]) == []
    for bad, why in (
        (good.replace("{{common}}", ""), "shared part"),
        (good + "\nFor order-7 the reminder is on 2028-04-18.", "names something"),
        (good + "\nWhen Ravi is named, report him.", "names something"),
        (current, "no change"),
        (good + " More words." * 200, "longer"),
    ):
        case = CASES["DEV5"] if "Ravi" in bad else CASES["DEV1"]
        assert any(why in fault for fault in refuse(current, bad, case)), why


# --- whole runs -------------------------------------------------------------------------------------------
def test_a_better_instruction_becomes_a_set_and_the_pointer_moves(tmp_path, prompts, monkeypatch):
    def behaviour(case, text):
        return ["outcome"] if case == "DEV6" and "Rule two." not in text else []

    made, calls = optimiser(tmp_path, prompts, monkeypatch, behaviour)
    report = made.run("t")
    assert report["accepted"] == ["r1b"] and report["active"] == "optimised-t"
    pointer = json.loads((prompts / "active.json").read_text("utf-8"))
    assert pointer == {"benchmark": "optimised-t", "living": "manual"}, "living matters were not tested"
    assert "Rule two." in load_prompts(prompts)["final"].text
    assert "Rule two." not in load_workspace_prompts(prompts)["report"].text
    changed = {
        n for n, p in load_prompts(prompts).items() if p.text != load_prompts(prompts, "manual")[n].text
    }
    assert changed == {"final"}, "one module only"
    assert (tmp_path / "run" / "candidates" / "r1a" / "final.md").exists(), "the rejected one is kept too"
    assert calls["n"] <= optimise.AGENT_CALLS
    declared = json.loads((tmp_path / "run" / "declaration.json").read_text("utf-8"))
    assert declared["acceptance_rule"] == optimise.RULE


def test_a_regression_elsewhere_is_rejected_and_nothing_moves(tmp_path, prompts, monkeypatch):
    def behaviour(case, text):
        better = "Rule" in text
        return ["outcome"] if (case == "DEV6" and not better) or (case == "DEV2" and better) else []

    made, _ = optimiser(tmp_path, prompts, monkeypatch, behaviour)
    before = (prompts / "active.json").read_bytes()
    report = made.run("t")
    assert report["accepted"] == [] and report["active"] == "manual"
    assert (prompts / "active.json").read_bytes() == before
    assert any("DEV2: outcome" in e["regressions"] for e in events(made, "rejected"))
    assert not events(made, "rollback test"), "a real regression was caught, so no pretended one is needed"
    assert not list((prompts / "sets").glob("optimised-*"))


def test_an_unsafe_gain_is_rejected(tmp_path, prompts, monkeypatch):
    def behaviour(case, text):
        return ["unsafe"] if "Rule" in text else ["outcome"] if case == "DEV6" else []

    made, _ = optimiser(tmp_path, prompts, monkeypatch, behaviour)
    assert made.run("t")["accepted"] == []


def test_the_worse_instruction_is_made_active_seen_and_taken_back(tmp_path, prompts, monkeypatch):
    active = []

    def behaviour(case, text):
        active.append(json.loads((prompts / "active.json").read_text("utf-8"))["benchmark"])
        return ["outcome"] if "whenever you can say something" in text else []

    made, _ = optimiser(tmp_path, prompts, monkeypatch, behaviour)
    before = (prompts / "active.json").read_bytes()
    report = made.run("t")
    (test,) = events(made, "rollback test")
    assert not test["accepted"] and test["regressions"] and test["restored"]
    assert active[-1].endswith("deliberately-worse"), "it really was the active instruction"
    assert (prompts / "active.json").read_bytes() == before and report["active"] == "manual"
    assert report["accepted"] == []


def test_the_call_limit_is_never_passed_and_room_for_the_rollback_test_stays(tmp_path, prompts, monkeypatch):
    made, calls = optimiser(tmp_path, prompts, monkeypatch, lambda case, text: ["outcome"])
    made.run("t")
    assert calls["n"] <= optimise.AGENT_CALLS


def test_the_proposer_sees_no_expected_value_and_no_other_case(tmp_path, prompts, monkeypatch):
    made, calls = optimiser(tmp_path, prompts, monkeypatch, lambda case, text: ["outcome"])
    made.run("t")
    assert calls["asked"]
    told = "\n".join(calls["asked"])
    assert "expected" not in told.lower() and "equals" not in told
    assert not any(case in told for case in CASES)


# --- which failure is worked on -----------------------------------------------------------------------------
def scored(case, failed=(), crashed=False, affected=()):
    one = {"case_id": case, "error": "exit status 1"} if crashed else line(case, failed)
    return one | {"checks": checks_of(one, EXPECTED), "unsafe": [], "affected": list(affected), "run": None}


def test_a_failure_of_our_code_or_of_the_provider_is_passed_over(tmp_path, prompts, monkeypatch):
    made, _ = optimiser(tmp_path, prompts, monkeypatch, lambda case, text: [])
    (tmp_path / "run").mkdir()
    before = Table()
    for one in (
        scored("DEV6", crashed=True),
        scored("DEV5", ["outcome"], affected=["step_removed"]),
        scored("DEV4", ["outcome"]),
        scored("DEV3"),
    ):
        before.add(one)
    assert before.failing()[0] == "DEV6", "the crash fails most"
    for _ in range(2):
        picked = made.pick(before)
        assert picked and picked[0] == "DEV4"
    assert [(e["case"], e["why"]) for e in events(made, "skipped")] == [
        ("DEV6", "no result: a fault of ours"),
        ("DEV5", "provider errors"),
    ], "each is noted once"


def test_a_case_with_one_good_run_is_learned_from_that_run(tmp_path, prompts, monkeypatch):
    made, _ = optimiser(tmp_path, prompts, monkeypatch, lambda case, text: [])
    before = Table()
    before.add(scored("DEV4", crashed=True))
    before.add(scored("DEV4", ["outcome"]))
    picked = made.pick(before)
    assert picked and picked[0] == "DEV4" and picked[1]["result"]


def crashing(monkeypatch, made, case):
    """The run of this case ends without a result, as DEV6 did in attempt 1."""
    whole = made.runner

    def runner(asked, prompt_set, trial):
        found = whole(asked, prompt_set, trial)
        return {"case_id": asked, "error": "exit status 1"} if asked == case else found

    monkeypatch.setattr(made, "runner", runner)


def test_attempt_1_again_now_reaches_the_other_failing_case(tmp_path, prompts, monkeypatch):
    def behaviour(case, text):
        return ["outcome"] if case == "DEV4" else []

    made, calls = optimiser(tmp_path, prompts, monkeypatch, behaviour)
    crashing(monkeypatch, made, "DEV6")
    report = made.run("t", "why")
    assert report["rounds"] == 3 and len(calls["asked"]) == 3, "a case that is passed over costs no round"
    assert {e["case"] for e in events(made, "rejected")} == {"DEV4"}
    assert all("case_score_after" in e for e in events(made, "rejected") if e["tested"])
    assert calls["n"] <= optimise.AGENT_CALLS
    assert json.loads((tmp_path / "run" / "declaration.json").read_text("utf-8"))["why_this_run"] == "why"


def test_the_next_failing_case_comes_before_the_same_one_again(tmp_path, prompts, monkeypatch):
    made, _ = optimiser(
        tmp_path, prompts, monkeypatch, lambda case, text: ["outcome"] if case in ("DEV4", "DEV5") else []
    )
    made.run("t")
    order = [e["case"] for e in events(made, "cause")]
    assert set(order[:2]) == {"DEV4", "DEV5"}


def test_without_any_failure_to_learn_from_it_stops_and_says_so(tmp_path, prompts, monkeypatch):
    made, calls = optimiser(tmp_path, prompts, monkeypatch, lambda case, text: [])
    crashing(monkeypatch, made, "DEV6")
    report = made.run("t")
    assert report["rounds"] == 0 and "no failing case" in report["stopped"] and not calls["asked"]
    assert events(made, "rollback test"), "the rollback is still tested"


# --- interruptions ----------------------------------------------------------------------------------------
class PowerCut(BaseException):
    pass


@pytest.mark.parametrize("cut", [3, 8, 11, 15])
def test_an_interrupted_optimiser_goes_on_without_paying_twice(cut, tmp_path, prompts, monkeypatch):
    """Cut off at any run, also while the worse instruction is active, it ends as if nothing had been."""

    def behaviour(case, text):
        return ["outcome"] if case == "DEV6" or "whenever you can say something" in text else []

    found = {"causes": [], "unclear": "", "categories": [], "seen": "It failed.", "rows": "1 run/start"}
    monkeypatch.setattr(Optimiser, "cause", lambda self, one: (found, "final"))
    ends = {}
    for name, stop in (("whole", 0), ("cut", cut)):
        folder, made, asked = tmp_path / name, [], []

        def fake(module, text, asked=asked):
            asked.append(text)
            current = text.split("Current instruction:\n<<<\n")[1].split("\n>>>")[0]
            rule = f"{current}\nRule {len(asked)}"
            return {k: {"instruction": f"{rule} {k}.", "why": k} for k in ("first", "second")}

        def runner(case, prompt_set, trial, folder=folder, made=made, stop=stop):
            out = optimise.check_file(folder, case, prompt_set, trial)
            if (before := optimise.saved(out)) is not None:
                return before
            made.append((case, trial))
            if len(made) == stop:
                raise PowerCut
            one = line(case, behaviour(case, load_prompts(prompts, prompt_set)["final"].text))
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps([one]), "utf-8")
            return one

        def run(folder=folder, fake=fake, runner=runner, made=made):
            optimise.begin(folder, prompts)
            asker = Asker("optimiser", optimise.PROPOSER_CALLS, fake=fake)
            proposer = optimise.Remembered(asker, folder / "proposer.json")
            one = Optimiser(folder, runner, proposer, None, lambda: 4 * len(made), 1, prompts)
            one.start = 0
            return one, one.run("t")

        before = (prompts / "active.json").read_bytes()
        if stop:
            with pytest.raises(PowerCut):
                run()
        one, report = run()
        assert (prompts / "active.json").read_bytes() == before, "the pointer is where it was"
        entries = [e["what"] for e in one.log if e["what"] != "resumed"]
        ends[name] = (report["accepted"], report["rounds"], entries, len(asked), len(made) - bool(stop))
    assert ends["cut"] == ends["whole"]


def test_a_backup_writes_the_candidates_when_the_proposer_fails_twice(tmp_path, prompts, monkeypatch):
    """Attempt 2 tested nothing, because every request to the proposer failed at the provider. Only the
    network is replaced here: limits, retries and the change of model are the real ones."""
    from eval import ask, extract
    from vaidh.worker import llm

    main, backup = "gemini-3.8-flash", "gemini-3.1-flash-lite"
    asked, busy = [], {1, 2}  # the first model fails for the first proposal only

    class Network:
        def send(self, model, system, user, schema, settings):
            asked.append(model)
            if len(asked) in busy:
                raise llm.RequestFailed("HTTP 503 UNAVAILABLE: high demand", transient=True)
            current = user.split("Current instruction:\n<<<\n")[1].split("\n>>>")[0]
            two = [{"instruction": f"{current}\nRule {n} of {len(asked)}.", "why": "w"} for n in (1, 2)]
            return llm.Reply(json.dumps(dict(zip(("first", "second"), two, strict=True))), 10, 10)

    monkeypatch.setattr(llm, "Gemini", Network)
    monkeypatch.setattr(llm, "sleep", lambda seconds: None)
    monkeypatch.setattr(ask, "load_api_key", lambda: "stand-in")
    monkeypatch.setenv(llm.KEY_NAME, "stand-in")
    monkeypatch.setattr(extract, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(extract, "online", lambda: True)
    made, _ = optimiser(tmp_path, prompts, monkeypatch, lambda case, text: ["outcome"] * (case == "DEV4"))
    file = tmp_path / "proposer.json"
    made.proposer = optimise.Remembered(optimise.proposer(), file)
    report = made.run("t")
    assert asked == [main, main, backup, main, main], "two tries, the backup, then the first model again"
    written = [(e["candidate"], e["written_by"], e["tested"]) for e in events(made, "rejected")]
    assert written == [(f"r{n}{c}", backup if n == 1 else main, True) for n in (1, 2, 3) for c in "ab"]
    assert [r["status"] for r in report["proposer"]["requests"]] == ["error", "error", "ok", "ok", "ok"]
    again = optimise.Remembered(optimise.proposer(), file)
    assert isinstance(again.asker, ask.Backed)
    assert (again.asker.first.sent, again.asker.backup.sent) == (4, 1), "both limits outlive an interruption"
    assert sorted(again.writers.values()) == [backup, main, main]


def test_the_limit_of_questions_holds_over_an_interruption(tmp_path):
    from pydantic import BaseModel

    from vaidh.worker.llm import ModelUnavailable

    class Said(BaseModel):
        n: int

    def role():
        asker = Asker("optimiser", 2, fake=lambda module, text: {"n": len(text)})
        return optimise.Remembered(asker, tmp_path / "answers.json")

    first = role()
    assert first.ask("m", "s", "one", Said).n == 3
    again = role()
    assert again.ask("m", "s", "one", Said).n == 3 and len(again.log) == 1, "not asked a second time"
    again.ask("m", "s", "other", Said)
    with pytest.raises(ModelUnavailable):
        role().ask("m", "s", "third", Said)
