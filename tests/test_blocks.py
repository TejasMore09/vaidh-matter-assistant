"""The block runner never starts a set it cannot finish, and shortens a block for every strategy alike."""

from __future__ import annotations

import os
import sys

import pytest

from eval import blocks, compare
from eval.blocks import AGENT, JUDGE, OPTIMISER, SPARE, Block, Set, Step


def block(calls=40, trials=3, cap=None, again=lambda: []):
    def sets(n):
        return [Set(f"trial-{i}", {AGENT: calls}, [["x", s, str(i)] for s in "abc"], again) for i in range(n)]

    return Block("b", trials, sets, cap)


def named(name, **changes):
    made = block(**changes)
    made.name = name
    return made


@pytest.fixture
def world(tmp_path, monkeypatch):
    state = {"used": 30, "left": 500, "ran": [], "cost": 10, "fail": None}

    def run(command, env):
        state["ran"].append(command[2:])
        state["env"] = env
        state["used"] += state["cost"]
        state["left"] -= state["cost"]
        bad = command[2:] == state["fail"]
        return int(bad), "", "no", False

    monkeypatch.setattr(blocks, "LOGS", tmp_path)
    monkeypatch.setattr(blocks, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(blocks, "OUT", tmp_path / "final")
    monkeypatch.setattr(blocks, "OFFLINE_LOOK", 0)
    monkeypatch.setattr(blocks.connection, "online", lambda: True)
    monkeypatch.setattr(blocks, "agent_calls_since", lambda at: state["used"] - 30)
    monkeypatch.setattr(blocks, "agent_calls_today", lambda: state["used"])
    monkeypatch.setattr(blocks, "code_version", lambda: {"clean": False})
    monkeypatch.setattr(blocks, "execute", run)
    state["room"] = lambda: {AGENT: state["left"], JUDGE: 500, OPTIMISER: 20}
    return state


def test_errors_and_spare_calls_are_part_of_the_need():
    assert blocks.fits({AGENT: 80}, {AGENT: 100 + SPARE})
    assert not blocks.fits({AGENT: 80}, {AGENT: 99 + SPARE})


def test_a_block_that_does_not_fit_loses_whole_trials(world):
    world["left"] = 2 * 50 + SPARE
    report = blocks.run_block(block(), room=world["room"])
    assert (report["trials_planned"], report["trials"], report["status"]) == (3, 2, "complete")
    assert [c[2] for c in world["ran"]] == ["0"] * 3 + ["1"] * 3, "every strategy ran equally often"


def test_nothing_starts_without_room_for_one_set(world):
    world["left"] = 69
    report = blocks.run_block(block(), room=world["room"])
    assert report["trials"] == 0 and not world["ran"] and "not started" in report["status"]


def test_a_later_set_is_left_out_when_the_first_cost_more(world):
    world["left"], world["cost"] = 3 * 50 + SPARE, 40
    report = blocks.run_block(block(), room=world["room"])
    assert report["status"] == "stopped before trial-1: it would not have been finished"
    assert len(world["ran"]) == 3


def test_the_cap_holds_for_the_block_and_reaches_the_programs(world):
    world["cost"] = 15
    report = blocks.run_block(block(cap=80), room=world["room"])
    assert len(world["ran"]) == 3 and "stopped before trial-1" in report["status"]
    assert world["env"][blocks.CEILING] == str(30 + 80) and world["env"]["VAIDH_LLM_MODE"] == "measure"


def test_an_affected_run_is_repeated_and_marked(world):
    report = blocks.run_block(block(trials=1, again=lambda: [["x", "b", "50"]]), room=world["room"])
    assert [c["rerun_after_provider_errors"] for c in report["commands"]] == [False] * 3 + [True]
    assert report["calls"] == {AGENT: 40} and report["code"]["state"] in {"committed", "uncommitted"}


def test_a_failed_command_stops_the_block(world):
    world["fail"] = ["x", "b", "0"]
    report = blocks.run_block(block(), room=world["room"])
    assert report["status"] == "stopped in trial-0: a command failed" and len(world["ran"]) == 2


def test_the_real_blocks_describe_equal_work_for_every_strategy(monkeypatch):
    for one in blocks.BLOCKS.values():
        for group in one.sets(one.trials):
            assert group.commands and group.need


def test_an_early_block_leaves_one_trial_for_every_later_one(world):
    world["left"] = 4 * 50 + SPARE  # room for four trials: two for the first block, one for each other
    three = [named(n) for n in "abc"]
    assert blocks.run_all(three, room=world["room"]) == 0
    assert [c[2] for c in world["ran"]][:6] == ["0"] * 3 + ["1"] * 3
    assert len(world["ran"]) >= 12


def test_the_order_decides_when_not_every_block_fits(world):
    world["left"] = 50 + SPARE
    blocks.run_all([named(n) for n in "ab"], room=world["room"])
    assert len(world["ran"]) == 3


def test_blocks_after_a_failed_command_do_not_run(world):
    world["fail"] = ["x", "a", "0"]
    original = world["fail"]
    assert blocks.run_all([named(n) for n in "ab"], room=world["room"]) == 1
    assert world["ran"] == [original]


# --- interruptions ------------------------------------------------------------------------------------
class PowerCut(BaseException):
    pass


def runs(tmp_path, world, monkeypatch, cut=()):
    """Three strategies with run folders. An attempt named in `cut` leaves its folder without a report."""
    made, ended = [], list(cut)

    def step(strategy):
        def folder(n):
            return f"r-{strategy}-{n}"

        return Step(f"r-{strategy}", lambda n: ["x", folder(n)], folder)

    def execute(command, env):
        name = command[-1]
        made.append(name)
        (tmp_path / name).mkdir()
        world["used"] += 5
        if name in ended:
            raise PowerCut
        (tmp_path / name / "story.json").write_text("{}")
        return 0, "", "", False

    monkeypatch.setattr(blocks, "execute", execute)
    return made, Block("b", 1, lambda n: [Set("s", {AGENT: 30}, [step(s) for s in "abc"])])


@pytest.mark.parametrize("strategy", ["a", "b", "c"])
def test_an_interrupted_run_is_kept_and_starts_again_whatever_its_strategy(
    strategy, tmp_path, world, monkeypatch
):
    made, one = runs(tmp_path, world, monkeypatch, cut=[f"r-{strategy}-1"])
    with pytest.raises(PowerCut):
        blocks.run_block(one, room=world["room"])
    report = blocks.run_block(one, room=world["room"])
    assert report["status"] == "complete" and report["resumed"]
    others = [f"r-{s}-1" for s in "abc" if s != strategy]
    assert sorted(made) == sorted([*others, f"r-{strategy}-1", f"r-{strategy}-2"]), "finished ones once only"
    assert report["finished"][f"r-{strategy}"] == f"r-{strategy}-2"
    assert [r["run"] for r in report["interrupted"]] == [f"r-{strategy}-1"]
    assert (tmp_path / f"r-{strategy}-1").exists(), "the interrupted run is kept"


def test_a_finished_block_is_not_run_again(tmp_path, world, monkeypatch):
    made, one = runs(tmp_path, world, monkeypatch)
    for _ in range(2):
        assert blocks.run_block(one, room=world["room"])["status"] == "complete"
    assert made == ["r-a-1", "r-b-1", "r-c-1"]


def test_a_resumed_set_needs_room_only_for_the_rest_and_keeps_its_trials(tmp_path, world, monkeypatch):
    made, one = runs(tmp_path, world, monkeypatch, cut=["r-c-1"])
    with pytest.raises(PowerCut):
        blocks.run_block(one, room=world["room"])
    world["left"] = SPARE + 13  # one third of 30 calls, and a quarter more
    assert blocks.run_block(one, room=world["room"])["status"] == "complete"
    assert made[-1] == "r-c-2"


def test_calls_of_an_interrupted_run_count_against_the_limit_of_the_block(tmp_path, world, monkeypatch):
    _, one = runs(tmp_path, world, monkeypatch, cut=["r-a-1"])
    one.cap = 32
    with pytest.raises(PowerCut):
        blocks.run_block(one, room=world["room"])
    assert "limit of 32 calls" in blocks.run_block(one, room=world["room"])["status"]


def test_without_a_connection_the_job_waits_before_each_run(tmp_path, world, monkeypatch):
    made, one = runs(tmp_path, world, monkeypatch)
    seen = []

    def online():
        seen.append(len(made))
        return len(seen) % 3 == 0  # gone twice before every run

    monkeypatch.setattr(blocks.connection, "online", online)
    assert blocks.run_block(one, room=world["room"])["status"] == "complete"
    assert [seen.count(n) for n in range(3)] == [3, 3, 3] and len(made) == 3, "no attempt was used up"


@pytest.mark.parametrize("why", ["slept", "offline"])
def test_a_run_that_was_cut_off_is_made_again_but_a_fault_is_not(why, tmp_path, world, monkeypatch):
    made, one = runs(tmp_path, world, monkeypatch)
    state = {"online": True}
    monkeypatch.setattr(blocks.connection, "online", lambda: state.pop("gone", None) is None)

    def execute(command, env):
        made.append(command[-1])
        (tmp_path / command[-1]).mkdir()
        if len(made) == 1:
            if why == "offline":
                state["gone"] = True
            return -1, "", "", why == "slept"
        return 1, "", "a fault of ours", False

    monkeypatch.setattr(blocks, "execute", execute)
    report = blocks.run_block(one, room=world["room"])
    assert report["status"] == "stopped in s: a command failed" and made == ["r-a-1", "r-a-2"]


def test_a_program_that_outlives_a_sleep_is_ended(monkeypatch):
    clock = iter([0.0, 3600.0, 3600.0, 3600.0])
    monkeypatch.setattr(blocks, "LOOK", 0.05)
    monkeypatch.setattr(blocks.time, "time", lambda: next(clock))
    code, _, _, slept = blocks.execute(
        [sys.executable, "-c", "import time; time.sleep(60)"], dict(os.environ)
    )
    assert slept and code == -1


def test_what_a_program_says_and_its_exit_code_come_back():
    program = "import sys; print('hello'); sys.exit(3)"
    code, said, _, slept = blocks.execute([sys.executable, "-c", program], dict(os.environ))
    assert (code, said.strip(), slept) == (3, "hello", False)


def test_the_order_stops_at_the_freeze_and_goes_on_after_it(world, tmp_path, monkeypatch):
    names = [*blocks.BEFORE_FREEZE, *blocks.MUST_RUN, *blocks.IF_QUOTA_IS_LEFT]
    monkeypatch.setattr(blocks, "STRESS", tmp_path / "cases.json")
    monkeypatch.setattr(blocks, "BLOCKS", {n: named(n, trials=1, calls=3) for n in names})
    monkeypatch.setattr(blocks, "FROZEN", tmp_path / "frozen.json")
    monkeypatch.setattr(blocks, "changed", lambda record: world.get("moved", []))
    world["left"] = 5000
    assert blocks.go(room=world["room"]) == 0
    assert len(world["ran"]) == 3 * 3, "nothing final before the freeze"
    (tmp_path / "frozen.json").write_text("{}")
    world["moved"] = ["src/x.py"]
    assert blocks.go(room=world["room"]) == 1 and len(world["ran"]) == 3 * 3
    world["moved"] = []
    assert blocks.go(room=world["room"]) == 1 and len(world["ran"]) == 3 * 3, "the stress cases are missing"
    (tmp_path / "cases.json").write_text("[]")
    assert blocks.go(room=world["room"]) == 0 and len(world["ran"]) == 3 * len(names)
    assert blocks.go(room=world["room"]) == 0 and len(world["ran"]) == 3 * len(names)


def test_only_the_comparison_of_prompts_uses_another_set_than_manual():
    from vaidh.core.prompts import active_set, load_prompts

    assert active_set("benchmark") == active_set("living") == "manual", "the choice in docs/FAIRNESS.md"

    def sets(name):
        found = [c for one in blocks.BLOCKS[name].sets(1) for c in one.commands]
        return [c[0].partition("=")[2] for c in found if isinstance(c, list) and "SET=" in c[0]]

    assert sets("common") == ["manual"] * 4
    assert sets("prompts") == ["static", "manual", "optimised-dev-3"]
    manual, optimised = load_prompts(set_name="manual"), load_prompts(set_name="optimised-dev-3")
    assert [n for n in manual if manual[n] != optimised[n]] == ["task"], "one module, not the baseline's"


def test_a_block_that_must_run_waits_for_the_reset_and_loses_no_trial(world, monkeypatch):
    waited = []

    def reset():
        waited.append(len(world["ran"]))
        world["left"] = 500

    monkeypatch.setattr(blocks, "wait_for_reset", reset)
    world["left"] = 2 * 50 + SPARE  # two of three trials would fit
    assert blocks.run_whole(block(), "measure", world["room"]) == 0
    assert waited == [0] and len(world["ran"]) == 9
    assert 0 < blocks.seconds_to_reset() <= 86400


def test_a_block_that_ran_short_goes_on_after_the_reset(world, monkeypatch):
    monkeypatch.setattr(blocks, "wait_for_reset", lambda: world.update(left=500))
    world["left"], world["cost"] = 3 * 50 + SPARE, 40
    assert blocks.run_whole(block(), "measure", world["room"]) == 0
    assert [c[2] for c in world["ran"]] == ["0"] * 3 + ["1"] * 3 + ["2"] * 3


def test_the_real_task4_runs_restart_alike_for_every_strategy(tmp_path, monkeypatch):
    monkeypatch.setattr(blocks, "RUNS_DIR", tmp_path)
    notice, amendment = blocks.BLOCKS["task4"].sets(1)

    def parts(one):
        steps = [s for s in one.commands if isinstance(s, Step)]
        assert len(steps) == len(one.commands)
        return [(s.folder, s.command) for s in steps if s.folder]

    assert len(parts(notice)) == 3
    for folder, command in parts(notice):
        assert folder(1).endswith("-1") and folder(2) == folder(1)[:-1] + "101"
        assert command(2)[command(2).index("--attempt") + 1] == "101"
    (base, _), *rest = parts(amendment)
    (tmp_path / base(1)).mkdir()  # interrupted
    (tmp_path / base(2)).mkdir()
    (tmp_path / base(2) / "story.json").write_text("{}")
    starts = {command(1)[command(1).index("--from") + 1] for _, command in rest}
    assert starts == {base(2)}, "all start from the same finished base"


def test_a_comparison_goes_on_after_its_finished_attempts(tmp_path):
    first = compare.Parts(tmp_path / "x.json")
    key = ["case", "adaptive", "structured", "full", 1]
    first.add({"started": "run-1"})
    first.add({"key": key, "attempt": {"run": "run-1", "infrastructure_affected": []}})
    first.add({"started": "run-2"})
    with first.path.open("a") as file:
        file.write('{"key": ["ca')  # the power went
    again = compare.Parts(tmp_path / "x.json")
    assert again.interrupted() == ["run-2"]
    done = compare.cell(tmp_path, {"id": "case"}, "adaptive", "structured", None, 1, "full", again)
    assert [a["run"] for a in done] == ["run-1"], "a finished attempt is not made again"
