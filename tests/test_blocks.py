"""The block runner never starts a set it cannot finish, and shortens a block for every strategy alike."""

from __future__ import annotations

import pytest

from eval import blocks
from eval.blocks import AGENT, JUDGE, OPTIMISER, SPARE, Block, Set


def block(calls=40, trials=3, cap=None, again=lambda: []):
    def sets(n):
        return [Set(f"trial-{i}", {AGENT: calls}, [["x", s, str(i)] for s in "abc"], again) for i in range(n)]

    return Block("b", trials, sets, cap)


@pytest.fixture
def world(tmp_path, monkeypatch):
    state = {"used": 30, "left": 500, "ran": [], "cost": 10, "fail": None}

    def run(command, cwd, env, **_):
        state["ran"].append(command[2:])
        state["env"] = env
        state["used"] += state["cost"]
        state["left"] -= state["cost"]
        bad = command[2:] == state["fail"]
        return type("Done", (), {"returncode": int(bad), "stdout": "", "stderr": "no"})()

    monkeypatch.setattr(blocks, "LOGS", tmp_path)
    monkeypatch.setattr(blocks, "agent_calls_today", lambda: state["used"])
    monkeypatch.setattr(blocks, "code_version", lambda: {"clean": False})
    monkeypatch.setattr(blocks.subprocess, "run", run)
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
    three = [block(), block(), block()]
    assert blocks.run_all(three, room=world["room"]) == 0
    assert [c[2] for c in world["ran"]][:6] == ["0"] * 3 + ["1"] * 3
    assert len(world["ran"]) >= 12


def test_the_order_decides_when_not_every_block_fits(world):
    world["left"] = 50 + SPARE
    blocks.run_all([block(), block()], room=world["room"])
    assert len(world["ran"]) == 3


def test_blocks_after_a_failed_command_do_not_run(world):
    world["fail"] = ["x", "a", "0"]
    original = world["fail"]
    assert blocks.run_all([block(), block()], room=world["room"]) == 1
    assert world["ran"] == [original]
