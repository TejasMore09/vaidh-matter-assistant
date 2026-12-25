"""Live runs in blocks, each checked against the real quota before it starts.

    python -m eval.blocks plan                       what each block needs and what is left today
    python -m eval.blocks run task4 [optimiser ...]  run blocks in this order
    python -m eval.blocks run task4 --at 13:31       wait for this local time first

A block is made of sets. A set holds every strategy on the same case or trial, so a set that starts is
finished: before each one, its estimate plus a quarter for provider errors has to fit in what is left, with
20 calls spare. If the whole block does not fit, trials are dropped for every strategy alike. An
infrastructure-affected run is kept and run once more. Everything is logged in runs/blocks/.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from vaidh.core.config import ROOT, RUNS_DIR, load_config
from vaidh.core.version import code_version
from vaidh.supervisor.quota import CEILING, Quota

SPARE, ERRORS = 20, 1.25
AGENT, JUDGE, OPTIMISER = "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash"
LOGS = RUNS_DIR / "blocks"
Need = dict[str, int]
Command = list[str]


@dataclass
class Set:
    """Commands that only count together. `again` names runs to repeat after looking at the results."""

    name: str
    need: Need
    commands: list[Command]
    again: Callable[[], list[Command]] = field(default=lambda: [])


@dataclass
class Block:
    name: str
    trials: int
    sets: Callable[[int], list[Set]]  # the sets for this many trials
    cap: int | None = None  # most agent calls of the whole block
    part: bool = False  # as many whole sets as fit, in their order, instead of whole trials


# --- blocks ------------------------------------------------------------------------------------------
def _task4(trials: int) -> list[Set]:
    from . import task4

    source, base = "m3-story-to-e04", "m4-base-e06"

    def runs(case: str, start: str, trial: int) -> list[Command]:
        flags = ["--from", start, "--attempt", str(trial), "--prefix", "m4"]
        return [["eval.task4", "run", case, "--workflow", w, *flags] for w in task4.STRATEGIES]

    def affected(case: str, start: str, trial: int) -> Callable[[], list[Command]]:
        def look() -> list[Command]:
            found = []
            for command in runs(case, start, trial):
                name = f"m4-{case}-{command[4]}-{trial}"
                if task4.score(RUNS_DIR / name)["infrastructure_affected"]:
                    found.append([str(trial + 50) if x == str(trial) else x for x in command])
            return found

        return look

    sets = []
    for trial in range(1, trials + 1):
        sets.append(Set(f"notice-{trial}", {AGENT: 42}, runs("notice", source, trial),
                        affected("notice", source, trial)))  # fmt: skip
        ready = (RUNS_DIR / base).exists()
        first = (
            [] if ready or trial > 1 else [["eval.task4", "base", base, "--from", source, "--event", "E06"]]
        )
        need = {AGENT: 42 if ready or trial > 1 else 48}
        sets.append(Set(f"amendment-{trial}", need, [*first, *runs("amendment", base, trial)],
                        affected("amendment", base, trial)))  # fmt: skip
    return sets


def _optimiser(trials: int) -> list[Set]:
    # It counts its own calls and stops by itself; 80 with a quarter for errors is its limit of 100.
    need = {AGENT: 80, JUDGE: 6, OPTIMISER: 6}
    return [Set("optimiser", need, [["eval.optimise", "dev-1"]])]


DATA = ROOT / "VAIDH_Agentic_AI_Data_230"
OUT = RUNS_DIR / "final"
HISTORY, LONG, STORY_RUN = "live-story-2", "final-long", "final-story-1"


def _compare(task: str, history: str, cases: list[str], trial: int, name: str) -> Command:
    flags = ["--labels", "2", "--trials", "1", "--first", str(trial), "--cases", *cases]
    return ["eval.compare", task, "--history", history, *flags, "--out", str(OUT / f"{name}.json")]


def _task1(trials: int) -> list[Set]:
    """Three strategies, two cases. compare.py runs an affected attempt once more by itself."""
    cases = ["first-brief", "hearing-reminder"]
    return [
        Set(f"task1-{n}", {AGENT: 38}, [_compare("task1", HISTORY, cases, n, f"task1-{n}")])
        for n in range(1, trials + 1)
    ]


def _task2(trials: int) -> list[Set]:
    """Four memory strategies. A set is one case, so that a short day still ends with whole sets."""
    calls = {"closed-files": 24, "payment-position": 22, "catch-up": 30}
    sets = []
    for n in range(1, trials + 1):
        for case, need in calls.items():
            long = case == "closed-files"
            first = (
                []
                if not long or n > 1 or (RUNS_DIR / LONG).exists()
                else [["eval.long_case", "--name", LONG]]
            )
            name = f"task2-{case}-{n}"
            command = _compare("task2", LONG if long else HISTORY, [case], n, name)
            sets.append(Set(name, {AGENT: need + 45 * len(first)}, [*first, command]))
    return sets


def _check(system: str, name: str, cases: str, prompts: str = "", repeat: int = 1, only: str = "") -> Command:
    folder = DATA / "common" if cases == "common" else ROOT / "eval" / cases
    command = [f"VAIDH_PROMPT_SET={prompts}"] if prompts else []
    command += [str(DATA / "common" / "check.py"), "--cases", str(folder / "cases.json")]
    command += ["--expected", str(folder / "expected.json"), "--output", str(OUT / f"{name}.json")]
    command += ["--repeat", str(repeat)] + (["--only", *only.split()] if only else [])
    return [*command, "--agent", sys.executable, str(ROOT / system)]


def _common(trials: int) -> list[Set]:
    """Exactly the 36 runs of the brief, so an affected run is marked and not run again."""
    whole = [_check(f"{s}.py", f"common-{s}", "common") for s in ("baseline", "agent")]
    repeats = [
        _check(f"{s}.py", f"common3-{s}", "common", repeat=3, only="C10 C12") for s in ("baseline", "agent")
    ]
    return [Set("common-12", {AGENT: 120}, whole), Set("common-repeats", {AGENT: 64}, repeats)]


def _task3(trials: int) -> list[Set]:
    return [
        Set(
            f"task3-{q}-{n}",
            {AGENT: need},
            [["eval.investigate", q, "--out", str(OUT / f"task3-{q}-{n}.json")]],
        )
        for n in range(1, trials + 1)
        for q, need in (("R01", 37), ("R02", 23))
    ]


def _prompts(trials: int) -> list[Set]:
    """The same system and cases with three sets of prompts. Without an accepted change, the optimised
    system is the manual one, and the same thing is not run twice under two names."""
    from vaidh.core.prompts import MANUAL, active_set

    names = list(dict.fromkeys(["static", MANUAL, active_set("benchmark")]))
    return [
        Set(f"prompts-{n}", {AGENT: 12 * len(names)}, [
            _check("agent.py", f"prompts-{name}-{n}", "stress", name) for name in names
        ])
        for n in range(1, trials + 1)
    ]  # fmt: skip


def _variants(trials: int) -> list[Set]:
    """One full system serves as the control of the ablation and of the smaller budget."""
    cases = ["first-brief", "hearing-reminder"]
    return [
        Set(f"variants-{n}", {AGENT: 34}, [_compare("variants", HISTORY, cases, n, f"variants-{n}")])
        for n in range(1, trials + 1)
    ]


def _story(trials: int) -> list[Set]:
    flags = ["--story", str(DATA / "story"), "--workflow", "adaptive", "--name", STORY_RUN]
    return [Set("story", {AGENT: 70}, [["vaidh.cli", "story", "run", *flags]])]


def _evaluators(trials: int) -> list[Set]:
    command = ["eval.evaluators", "run", "--judge", "--readings", "3", "--out", str(OUT / "evaluators.json")]
    return [Set("evaluators", {JUDGE: 36}, [command])]


BLOCKS: dict[str, Block] = {
    "task4": Block("task4", 1, _task4, cap=120),
    "optimiser": Block("optimiser", 1, _optimiser, cap=100),
    "evaluators": Block("evaluators", 1, _evaluators),
    "task1": Block("task1", 3, _task1),
    "task2": Block("task2", 3, _task2, part=True),
    "common": Block("common", 1, _common),
    "task3": Block("task3", 2, _task3),
    "prompts": Block("prompts", 2, _prompts),
    "variants": Block("variants", 2, _variants),
    "story": Block("story", 1, _story),
}


# --- quota --------------------------------------------------------------------------------------------
def left() -> dict[str, int]:
    config = load_config()
    quota = Quota(RUNS_DIR / "llm_limits.sqlite", config.limits)
    return {name: limit.per_day - quota.used_today(name) for name, limit in config.limits.items()}


def with_errors(need: Need) -> Need:
    return {model: math.ceil(calls * ERRORS) for model, calls in need.items()}


def total(sets: list[Set]) -> Need:
    found: Need = {}
    for one in sets:
        for model, calls in one.need.items():
            found[model] = found.get(model, 0) + calls
    return found


def fits(need: Need, room: dict[str, int]) -> bool:
    # The optimiser's model has only 20 calls a day, so the spare calls are kept on the other two.
    return all(
        calls + (0 if model == OPTIMISER else SPARE) <= room[model]
        for model, calls in with_errors(need).items()
        if calls
    )


def affordable(block: Block, room: dict[str, int]) -> int:
    """The most whole trials for all strategies alike, or 0."""
    if block.part:
        return block.trials if fits(block.sets(block.trials)[0].need, room) else 0
    for trials in range(block.trials, 0, -1):
        if fits(total(block.sets(trials)), room):
            return trials
    return 0


def agent_calls_today() -> int:
    quota = Quota(RUNS_DIR / "llm_limits.sqlite", load_config().limits)
    quota.ceiling = 1_000_000  # of this object only, so that it counts
    return 1_000_000 - (quota.left_under_ceiling() or 0)


# --- running -------------------------------------------------------------------------------------------
def run_block(
    block: Block,
    mode: str = "measure",
    room: Callable[[], dict[str, int]] = left,
    most: int | None = None,
) -> dict[str, Any]:
    LOGS.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    log = LOGS / f"{datetime.now():%Y%m%dT%H%M%S}-{block.name}.json"
    code = code_version()
    used_before = agent_calls_today()
    before = room()
    trials = min(affordable(block, before), most or block.trials)
    report: dict[str, Any] = {
        "block": block.name,
        "code": {**code, "state": "committed" if code["clean"] else "uncommitted"},
        "mode": mode,
        "trials_planned": block.trials,
        "trials": trials,
        "left_before": before,
        "commands": [],
        "sets": [],
    }

    def save() -> None:
        log.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")

    if not trials:
        report["status"] = "not started: no complete matched set fits in what is left"
        save()
        return report
    environment = dict(os.environ, VAIDH_LLM_MODE=mode, PYTHONIOENCODING="utf-8")
    if block.cap is not None:
        environment[CEILING] = str(used_before + block.cap)
    report["status"] = "complete"
    for one in block.sets(trials):
        at_start = agent_calls_today()
        spent, agent = at_start - used_before, one.need.get(AGENT, 0)
        if not fits(one.need, room()) or (block.cap is not None and spent + agent > block.cap):
            report["status"] = f"stopped before {one.name}: it would not have been finished"
            break
        commands = [(c, False) for c in one.commands]
        failed = _run(commands, environment, report, save)
        if not failed:
            again = [(c, True) for c in one.again()]
            spent = agent_calls_today() - used_before
            share = math.ceil(agent / max(1, len(one.commands)))
            if block.cap is not None:
                again = again[: max(0, (block.cap - spent) // max(1, share))]
            failed = _run(again, environment, report, save)
        report["sets"].append({"name": one.name, "agent_calls": agent_calls_today() - at_start})
        save()
        if failed:
            report["status"] = f"stopped in {one.name}: a command failed"
            break
    after = room()
    report["left_after"] = after
    report["calls"] = {m: before[m] - after[m] for m in before if before[m] != after[m]}
    save()
    return report


def _run(
    commands: list[tuple[Command, bool]], env: dict[str, str], report: dict[str, Any], save: Callable
) -> bool:
    for command, again in commands:
        started = time.time()
        extra = dict(c.split("=", 1) for c in command[:1] if re.match(r"[A-Z_]+=", c))
        program = command[len(extra) :]
        done = subprocess.run(
            [sys.executable, *([] if program[0].endswith(".py") else ["-m"]), *program],
            cwd=ROOT,
            env=env | extra,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        report["commands"].append(
            {
                "command": " ".join(command),
                "rerun_after_provider_errors": again,
                "seconds": round(time.time() - started, 1),
                "code": done.returncode,
                "said": (done.stdout or "")[-1500:],
                "errors": (done.stderr or "")[-1500:] if done.returncode else "",
            }
        )
        save()
        print(f"{datetime.now():%H:%M:%S} {' '.join(command)} -> {done.returncode}", flush=True)
        if done.returncode:
            print((done.stderr or "")[-600:], flush=True)
            return True
    return False


def wait_until(clock: str) -> None:
    """Looks at the clock every minute, so a computer that slept goes on when it wakes up."""
    hour, minute = map(int, clock.split(":"))
    now = datetime.now()
    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    due += timedelta(days=1) if due < now - timedelta(minutes=5) else timedelta()
    print(f"waiting until {due:%Y-%m-%d %H:%M}", flush=True)
    while datetime.now() < due:
        time.sleep(min(60.0, max(0.5, (due - datetime.now()).total_seconds())))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("action", choices=["plan", "run"])
    parser.add_argument("names", nargs="*")
    parser.add_argument("--at")
    args = parser.parse_args(argv)
    unknown = [n for n in args.names if n not in BLOCKS]
    if unknown:
        raise SystemExit(f"unknown blocks: {', '.join(unknown)}; known: {', '.join(BLOCKS)}")
    if args.action == "plan":
        room = left()
        print("left today:", room)
        for name in args.names or BLOCKS:
            block = BLOCKS[name]
            need = with_errors(total(block.sets(block.trials)))
            print(f"{name}: {block.trials} trials need {need}; {affordable(block, room)} trials fit now")
        return 0
    if args.at:
        wait_until(args.at)
    return run_all([BLOCKS[name] for name in args.names])


def run_all(blocks: list[Block], mode: str = "measure", room: Callable[[], dict[str, int]] = left) -> int:
    """Each block leaves room for one trial of every later block before it takes a second trial itself.
    If even its first trial does not fit then, it may use the room, because the order is the priority."""
    for n, block in enumerate(blocks):
        later = with_errors(total([one for b in blocks[n + 1 :] for one in b.sets(1)]))

        def rest(kept: Need = later) -> dict[str, int]:
            return {model: calls - kept.get(model, 0) for model, calls in room().items()}

        keeps = affordable(block, rest()) > 0
        report = run_block(block, mode, rest if keeps else room, None if keeps else 1)
        print(f"{block.name}: {report['status']}; calls {report.get('calls', {})}", flush=True)
        if "a command failed" in report["status"]:
            return 1  # most likely a fault of ours, and it would spoil the later blocks too
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
