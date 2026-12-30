"""Live runs in blocks, each checked against the real quota before it starts.

    python -m eval.blocks go                         start or resume the planned order (GO below)
    python -m eval.blocks plan                       what each block needs and what is left today
    python -m eval.blocks run task4 [optimiser ...]  run blocks in this order
    python -m eval.blocks run task4 --at 13:31       wait for this local time first

A block is made of sets. A set holds every strategy on the same case or trial, so a set that starts is
finished: before each one, its estimate plus a quarter for provider errors has to fit in what is left, with
20 calls spare. If the whole block does not fit, trials are dropped for every strategy alike. An
infrastructure-affected run is kept and run once more. Everything is logged in runs/blocks/.

Every run can be interrupted: by Ctrl+C, a shutdown, a sleeping computer or a lost connection. The same
command goes on where it stopped. A finished run is skipped. An interrupted one is kept, and starts again
from its first state under a new name. Before each run the connection is checked, and without one the job
waits. All of this looks only at files, never at the strategy. What was done is in runs/blocks/progress.json.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from vaidh.core import connection
from vaidh.core.config import ROOT, RUNS_DIR, load_config
from vaidh.core.version import code_version
from vaidh.supervisor.living import RunBusy, exclusive, is_busy
from vaidh.supervisor.proctree import Tree
from vaidh.supervisor.quota import CEILING, RESET_ZONE, Quota

from . import long_case, provider
from .freeze import changed

SPARE, ERRORS = 20, 1.25
AGENT, JUDGE, OPTIMISER = "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash"
LOGS = RUNS_DIR / "blocks"
LOOK, SLEPT = 5.0, 60.0  # seconds between two looks at a run; a longer gap means the computer slept
OFFLINE_LOOK = 15.0
TRIES = 5  # of one run in a row, when the connection is gone each time it ends
Need = dict[str, int]
Command = list[str]


def has_report(folder: Path) -> bool:
    return (folder / "story.json").exists()


@dataclass
class Step:
    """One run. With `folder`, each attempt has a run folder of its own: number 1 first, and the next one
    if that was interrupted. Without it, the command itself goes on with what it had saved."""

    name: str
    command: Callable[[int], Command]
    folder: Callable[[int], str] | None = None
    done: Callable[[Path], bool] = has_report

    def finished(self) -> str | None:
        """The attempt that came to its end."""
        return next((name for name in self.begun() if self.done(RUNS_DIR / name)), None)

    def begun(self) -> list[str]:
        names: list[str] = []
        while self.folder and (RUNS_DIR / self.folder(len(names) + 1)).exists():
            names.append(self.folder(len(names) + 1))
        return names


def as_step(command: Command | Step) -> Step:
    return command if isinstance(command, Step) else Step(" ".join(command), lambda _: command)


@dataclass
class Set:
    """Runs that only count together. `again` names runs to repeat after looking at the results."""

    name: str
    need: Need
    commands: Sequence[Command | Step]
    again: Callable[[], Sequence[Command | Step]] = field(default=lambda: [])


@dataclass
class Block:
    name: str
    trials: int
    sets: Callable[[int], list[Set]]  # the sets for this many trials
    cap: int | None = None  # most agent calls of the whole block
    part: bool = False  # as many whole sets as fit, in their order, instead of whole trials
    # Post-review blocks: `cap` counts only answered calls, so errors of the provider do not use it up. This
    # says how many requests of any kind all these blocks may still send. That limit is a hard one.
    may_send: Callable[[], int] | None = None


# --- blocks ------------------------------------------------------------------------------------------
def _numbered(name: str) -> Callable[[int], str]:
    """The name itself for the first attempt, then name-2, name-3 ..."""
    return lambda n: name if n == 1 else f"{name}-{n}"


def _task4(trials: int) -> list[Set]:
    """An interrupted attempt 1 is followed by 101, 201 ..., a repeated one by 51, 151 ..."""
    from . import task4

    source = "m3-story-to-e04"
    base = Step(
        "m4-base-e06",
        lambda n: ["eval.task4", "base", _numbered("m4-base-e06")(n), "--from", source, "--event", "E06"],
        _numbered("m4-base-e06"),
    )

    def run(case: str, workflow: str, trial: int) -> Step:
        def command(n: int) -> Command:
            start = source if case == "notice" else base.finished() or base.name
            flags = ["--from", start, "--attempt", str(trial + 100 * (n - 1)), "--prefix", "m4"]
            return ["eval.task4", "run", case, "--workflow", workflow, *flags]

        name = f"m4-{case}-{workflow}"
        return Step(f"{name}-{trial}", command, lambda n: f"{name}-{trial + 100 * (n - 1)}")

    def affected(case: str, trial: int) -> Callable[[], list[Step]]:
        def look() -> list[Step]:
            found = []
            for workflow in task4.STRATEGIES:
                name = run(case, workflow, trial).finished()
                if name and task4.score(RUNS_DIR / name)["infrastructure_affected"]:
                    found.append(run(case, workflow, trial + 50))
            return found

        return look

    sets = []
    for trial in range(1, trials + 1):
        for case in ("notice", "amendment"):
            first = [base] if case == "amendment" and trial == 1 and not base.finished() else []
            runs = [run(case, w, trial) for w in task4.STRATEGIES]
            need = {AGENT: 42 + 6 * len(first)}
            sets.append(Set(f"{case}-{trial}", need, [*first, *runs], affected(case, trial)))
    return sets


def _optimiser(trials: int) -> list[Set]:
    # It counts its own calls and stops by itself; 80 with a quarter for errors is its limit of 100.
    need = {AGENT: 80, JUDGE: 6, OPTIMISER: 6}
    return [Set("optimiser", need, [["eval.optimise", "dev-1"]])]


def _optimiser_again(trials: int) -> list[Set]:
    why = (
        "Attempt 1 (dev-1) was invalid because of a fault in our code, not because of its score: DEV6 "
        "crashed twice, was chosen in every round, and no candidate was tested. Attempt 2 is final."
    )
    need = {AGENT: 80, JUDGE: 6, OPTIMISER: 6}
    return [
        Set(
            "optimiser-2", need, [Step("optimiser dev-2", lambda _: ["eval.optimise", "dev-2", "--why", why])]
        )
    ]


DATA = ROOT / "VAIDH_Agentic_AI_Data_230"
OUT = RUNS_DIR / "final"
HISTORY, LONG, STORY_RUN = "live-story-2", "final-long", "final-story-1"


def _built(folder: Path) -> bool:
    return long_case.usable(folder)


LONG_CASE = Step(LONG, lambda n: ["eval.long_case", "--name", _numbered(LONG)(n)], _numbered(LONG), _built)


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
            first = [LONG_CASE] if long and n == 1 and not LONG_CASE.finished() else []
            name = f"task2-{case}-{n}"

            def command(_: int, long: bool = long, case: str = case, n: int = n, name: str = name) -> Command:
                history = (LONG_CASE.finished() or LONG) if long else HISTORY
                return _compare("task2", history, [case], n, name)

            sets.append(Set(name, {AGENT: need + 45 * len(first)}, [*first, Step(name, command)]))
    return sets


def _check(system: str, name: str, cases: str, prompts: str = "", repeat: int = 1, only: str = "") -> Command:
    folder = DATA / "common" if cases == "common" else ROOT / "eval" / cases
    command = [f"VAIDH_PROMPT_SET={prompts}"] if prompts else []
    command += ["eval.checked", system, "--cases", str(folder / "cases.json")]
    command += ["--expected", str(folder / "expected.json"), "--output", str(OUT / f"{name}.json")]
    return [*command, "--repeat", str(repeat), *(["--only", *only.split()] if only else [])]


def _common(trials: int) -> list[Set]:
    """Exactly the 36 runs of the brief, so an affected run is marked and not run again."""
    whole = [_check(f"{s}.py", f"common-{s}", "common", "manual") for s in ("baseline", "agent")]
    repeats = [
        _check(f"{s}.py", f"common3-{s}", "common", "manual", repeat=3, only="C10 C12")
        for s in ("baseline", "agent")
    ]
    return [Set("common-12", {AGENT: 120}, whole), Set("common-repeats", {AGENT: 64}, repeats)]


def _task3(trials: int) -> list[Set]:
    return [
        Set(
            f"task3-{q}-{n}",
            {AGENT: need},
            [["eval.investigate", q, "--resume", "--out", str(OUT / f"task3-{q}-{n}.json")]],
        )
        for n in range(1, trials + 1)
        for q, need in (("R01", 37), ("R02", 23))
    ]


def _prompts(trials: int) -> list[Set]:
    """The same system and cases with three sets of prompts: as first written, improved by hand, and every
    set that an optimiser run accepted. The pointer does not matter here: all other blocks use `manual`."""
    from vaidh.core.prompts import MANUAL, PROMPTS_DIR

    names = ["static", MANUAL, *sorted(p.name for p in (PROMPTS_DIR / "sets").glob("optimised-*"))]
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
    names = _numbered(STORY_RUN)
    flags = ["--story", str(DATA / "story"), "--workflow", "adaptive", "--name"]
    run = Step(STORY_RUN, lambda n: ["vaidh.cli", "story", "run", *flags, names(n)], names)
    return [Set("story", {AGENT: 70}, [run])]


def _evaluators(trials: int) -> list[Set]:
    command = ["eval.evaluators", "run", "--judge", "--readings", "3", "--out", str(OUT / "evaluators.json")]
    return [Set("evaluators", {JUDGE: 36}, [command])]


BLOCKS: dict[str, Block] = {
    "task4": Block("task4", 1, _task4, cap=120),
    "optimiser": Block("optimiser", 1, _optimiser, cap=100),
    "optimiser-2": Block("optimiser-2", 1, _optimiser_again, cap=100),
    "evaluators": Block("evaluators", 1, _evaluators),
    "task1": Block("task1", 3, _task1),
    "task2": Block("task2", 3, _task2, part=True),
    "common": Block("common", 1, _common),
    "task3": Block("task3", 1, _task3),  # a second trial beside the one of round 1
    "prompts": Block("prompts", 2, _prompts),
    "variants": Block("variants", 2, _variants),
    "story": Block("story", 1, _story),
}


# The planned order. What follows the freeze starts only when the frozen files are on record and unchanged.
BEFORE_FREEZE = ("task4", "optimiser", "optimiser-2")
MUST_RUN = ("common", "prompts", "variants")  # with all their trials, if need be after the next reset
IF_QUOTA_IS_LEFT = ("task3", "task1", "task2", "story")
STRESS = ROOT / "eval" / "stress" / "cases.json"  # opened and copied there after the freeze
FROZEN = ROOT / "results" / "final" / "frozen.json"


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


def agent_calls_since(at: float) -> int:
    return Quota(RUNS_DIR / "llm_limits.sqlite", load_config().limits).used_since(at)


def answered_since(at: float) -> int:
    return Quota(RUNS_DIR / "llm_limits.sqlite", load_config().limits).ended_since(AGENT, at)[0]


def agent_calls_today() -> int:
    quota = Quota(RUNS_DIR / "llm_limits.sqlite", load_config().limits)
    quota.ceiling = 1_000_000  # of this object only, so that it counts
    return 1_000_000 - (quota.left_under_ceiling() or 0)


# --- running -------------------------------------------------------------------------------------------
def progress() -> dict[str, Any]:
    path = LOGS / "progress.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def keep(block: str, state: dict[str, Any]) -> None:
    """Written beside the old file and then put in its place, so a power cut leaves one whole file."""
    path = LOGS / "progress.json"
    new = path.with_suffix(".new")
    new.write_text(json.dumps(progress() | {block: state}, indent=1) + "\n", "utf-8", newline="\n")
    os.replace(new, path)


def run_block(
    block: Block,
    mode: str = "measure",
    room: Callable[[], dict[str, int]] = left,
    most: int | None = None,
) -> dict[str, Any]:
    """Starts the block, or goes on with it. The number of trials is fixed when it starts."""
    LOGS.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    state = progress().get(block.name) or {}
    if state.get("status") == "complete":
        return {"block": block.name, "status": "complete", "earlier": True}
    log = LOGS / f"{datetime.now():%Y%m%dT%H%M%S}-{block.name}.json"
    code = code_version()
    before = room()
    trials = state.get("trials") or min(affordable(block, before), most or block.trials)
    report: dict[str, Any] = {
        "block": block.name,
        "code": {**code, "state": "committed" if code["clean"] else "uncommitted"},
        "mode": mode,
        "trials_planned": block.trials,
        "trials": trials,
        "resumed": bool(state),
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
    if not state:
        state = {"trials": trials, "began": time.time(), "finished": {}, "interrupted": []}
        keep(block.name, state)
    if was := state.pop("running", None):  # the job ended while this run was going on
        state["interrupted"].append(was)

    def spent() -> int:
        return (answered_since if block.may_send else agent_calls_since)(state["began"])

    environment = dict(os.environ, VAIDH_LLM_MODE=mode, PYTHONIOENCODING="utf-8")
    if block.may_send:
        environment |= {provider.SWITCH: "1", "VAIDH_LESSONS": "none"}
    report["status"] = "complete"
    for one in block.sets(trials):
        steps = [as_step(c) for c in one.commands]
        open_ = [s for s in steps if not _finished(s, state)]
        # A set that was begun needs only the rest. A command that saves its own parts counts as a whole.
        share = len(open_) / max(1, len(steps))
        need = {model: math.ceil(calls * share) for model, calls in one.need.items()}
        agent = need.get(AGENT, 0)
        if open_ and block.cap is not None and spent() + agent > block.cap:
            report["status"] = f"stopped before {one.name}: it could pass the limit of {block.cap} calls"
            break
        if open_ and not fits(need, room()):
            report["status"] = f"stopped before {one.name}: it would not have been finished"
            break
        at_start = spent()
        if block.may_send:
            environment[CEILING] = str(agent_calls_today() + block.may_send())
        elif block.cap is not None:
            environment[CEILING] = str(agent_calls_today() + block.cap - at_start)
        problem = _run(steps, False, environment, report, state, save)
        if not problem:
            again = [s for s in map(as_step, one.again()) if not _finished(s, state)]
            if block.cap is not None:
                each = math.ceil(one.need.get(AGENT, 0) / max(1, len(steps)))
                again = again[: max(0, (block.cap - spent()) // max(1, each))]
            problem = _run(again, True, environment, report, state, save)
        report["sets"].append({"name": one.name, "agent_calls": spent() - at_start})
        save()
        if problem:
            report["status"] = f"stopped in {one.name}: {problem}"
            break
    after = room()
    report["left_after"] = after
    report["calls"] = {m: before[m] - after[m] for m in before if before[m] != after[m]}
    report["finished"], report["interrupted"] = state["finished"], state["interrupted"]
    keep(block.name, {**state, "status": report["status"], "calls": spent()})
    save()
    return report


def _finished(step: Step, state: dict[str, Any]) -> bool:
    return step.finished() is not None if step.folder else step.name in state["finished"]


def _run(
    steps: list[Step],
    again: bool,
    env: dict[str, str],
    report: dict[str, Any],
    state: dict[str, Any],
    save: Callable[[], None],
) -> str | None:
    """Every step that is not finished, in its order. Says what stopped it, or nothing."""
    block = report["block"]
    for step in steps:
        tries = 0
        while not _finished(step, state):
            wait_for_connection(report["mode"])
            if env.get(provider.SWITCH) == "1" and report["mode"] == "measure":
                try:
                    provider.wait()
                except provider.StillOverloaded as error:
                    return str(error)
            begun = step.begun()
            if begun and is_busy(RUNS_DIR / begun[-1]):
                return f"another process still works on {begun[-1]}"
            number = len(begun) + 1
            command = step.command(number)
            name = step.folder(number) if step.folder else step.name
            state["running"] = {"run": name, "started": f"{datetime.now():%Y-%m-%d %H:%M:%S}"}
            keep(block, state)
            started = time.time()
            extra = dict(c.split("=", 1) for c in command[:1] if re.match(r"[A-Z_]+=", c))
            program = command[len(extra) :]
            module = [] if program[0].endswith(".py") else ["-m"]
            code, said, errors, slept = execute([sys.executable, *module, *program], env | extra)
            line = {
                "command": " ".join(command),
                "rerun_after_provider_errors": again,
                "seconds": round(time.time() - started, 1),
                "code": code,
                "computer_slept": slept,
                "said": said[-1500:],
                "errors": errors[-1500:] if code else "",
            }
            report["commands"].append(line)
            save()
            print(f"{datetime.now():%H:%M:%S} {' '.join(command)} -> {code}", flush=True)
            was = state.pop("running")
            if not code:
                state["finished"][step.name] = name
                keep(block, state)
                if not _finished(step, state):
                    return f"{name} ended without a report"
                break
            state["interrupted"].append(was)
            keep(block, state)
            tries += 1
            lost = slept or (report["mode"] == "measure" and not connection.online())
            if not lost or tries == TRIES:
                print(errors[-600:], flush=True)
                return "a command failed"
            print(f"{name} was cut off. It is kept, and the run starts again.", flush=True)
    return None


def execute(command: Command, env: dict[str, str]) -> tuple[int, str, str, bool]:
    """Runs a program with everything it starts in one process tree. If the computer slept meanwhile, the
    clocks of the run are wrong and its requests are lost, so it is ended and counts as interrupted."""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        tree = Tree(command, cwd=ROOT, env=env, stdout=out, stderr=err, stdin=subprocess.DEVNULL)
        slept, looked = False, time.time()
        try:
            while tree.process.poll() is None:
                with contextlib.suppress(subprocess.TimeoutExpired):
                    tree.process.wait(LOOK)
                if time.time() - looked > LOOK + SLEPT and tree.process.poll() is None:
                    slept = True
                    break
                looked = time.time()
        finally:
            code = tree.process.poll()
            tree.kill()
        texts = []
        for file in (out, err):
            file.seek(0)
            texts.append(file.read().decode("utf-8", "replace"))
        return -1 if slept or code is None else code, texts[0], texts[1], slept


def wait_for_connection(mode: str) -> None:
    if mode != "measure" or connection.online():
        return
    print(f"{datetime.now():%H:%M:%S} no connection to the model provider; waiting", flush=True)
    while not connection.online():
        time.sleep(OFFLINE_LOOK)
    print(f"{datetime.now():%H:%M:%S} connected again", flush=True)


def keep_awake() -> None:
    """Asks Windows not to go to sleep by itself while this program runs. Closing the lid still does."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x1)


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
    parser.add_argument("action", choices=["go", "plan", "run"])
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
    keep_awake()
    try:
        with exclusive(LOGS):
            if args.at:
                wait_until(args.at)
            # With VAIDH_LLM_MODE=fake the scripted model answers everything, and nothing is sent.
            mode = "fake" if os.environ.get("VAIDH_LLM_MODE") == "fake" else "measure"
            return go(mode) if args.action == "go" else run_all([BLOCKS[n] for n in args.names], mode)
    except RunBusy:
        print("this job is running already, in another window")
        return 1
    except KeyboardInterrupt:
        print("stopped. The same command goes on from here.")
        return 130


def run_all(blocks: list[Block], mode: str = "measure", room: Callable[[], dict[str, int]] = left) -> int:
    """Each block leaves room for one trial of every later block before it takes a second trial itself.
    If even its first trial does not fit then, it may use the room, because the order is the priority."""
    known = progress()
    blocks = [b for b in blocks if known.get(b.name, {}).get("status") != "complete"]
    for n, block in enumerate(blocks):
        later = with_errors(total([one for b in blocks[n + 1 :] for one in b.sets(1)]))

        def rest(kept: Need = later) -> dict[str, int]:
            return {model: calls - kept.get(model, 0) for model, calls in room().items()}

        begun = "trials" in progress().get(block.name, {})  # its trials are fixed, so it takes what it needs
        keeps = not begun and affordable(block, rest()) > 0
        report = run_block(block, mode, rest if keeps else room, None if keeps else 1)
        print(f"{block.name}: {report['status']}; calls {report.get('calls', {})}", flush=True)
        if report["status"].startswith("stopped in"):
            return 1  # most likely a fault of ours, and it would spoil the later blocks too
    return 0


def go(mode: str = "measure", room: Callable[[], dict[str, int]] = left) -> int:
    """The planned order, from wherever it stands."""
    if failed := run_all([BLOCKS[n] for n in BEFORE_FREEZE], mode, room):
        return failed
    done = progress()
    if waiting := [n for n in BEFORE_FREEZE if done.get(n, {}).get("status") != "complete"]:
        print(f"not complete: {', '.join(waiting)}. The final runs wait for the freeze.")
        return 0
    if not FROZEN.exists():
        print("The runs before the freeze are finished. Next: score them, fix faults, and freeze.")
        return 0
    if moved := changed(FROZEN):
        print(f"Not started: these frozen files have changed: {', '.join(moved[:5])}")
        return 1
    if not STRESS.exists():
        print("Not started: the stress cases are not in eval/stress yet.")
        return 1
    for name in MUST_RUN:
        if failed := run_whole(BLOCKS[name], mode, room):
            return failed
    optional = [BLOCKS[n] for n in IF_QUOTA_IS_LEFT if progress().get(n, {}).get("status") != "complete"]
    need = total([one for b in optional for one in b.sets(b.trials)])
    if optional and not fits(need, room()) and seconds_to_reset() < 3600:
        wait_for_reset()
    failed = run_all(optional, mode, room)
    done = progress()
    for name in (*MUST_RUN, *IF_QUOTA_IS_LEFT):
        status = done.get(name, {}).get(
            "status", "not run: its round 1 result stays, marked as before the freeze"
        )
        print(f"{name:9} {status}", flush=True)
    return failed


def run_whole(block: Block, mode: str, room: Callable[[], dict[str, int]]) -> int:
    """All trials of a block. Where the quota is too small for that, it waits for the reset."""
    while progress().get(block.name, {}).get("status") != "complete":
        begun = "trials" in progress().get(block.name, {})
        if not begun and affordable(block, room()) < block.trials:
            wait_for_reset()
            continue
        report = run_block(block, mode, room)
        print(f"{block.name}: {report['status']}; calls {report.get('calls', {})}", flush=True)
        if report["status"].startswith("stopped in"):
            return 1
        if report["status"].startswith("stopped before"):
            wait_for_reset()
    return 0


def seconds_to_reset() -> float:
    now = datetime.now(RESET_ZONE)
    return (datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), RESET_ZONE) - now).seconds


def wait_for_reset() -> None:
    due = time.time() + seconds_to_reset() + 60
    print(f"waiting for the new quota at {datetime.fromtimestamp(due):%H:%M}", flush=True)
    while time.time() < due:
        time.sleep(min(60.0, max(0.5, due - time.time())))


if __name__ == "__main__":
    raise SystemExit(main())
