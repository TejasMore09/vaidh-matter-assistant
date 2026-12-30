"""The live runs after the review, in blocks. Post-review: none of these cases is an unseen test.

    python -m eval.post_review plan          what each block may use, and where it stands
    python -m eval.post_review go            start or resume all blocks in their order
    python -m eval.post_review run NAME ...  only these
    python -m eval.post_review status        calls sent, answered and refused so far
    python -m eval.post_review rehearse      all blocks with the scripted model, without a key or calls;
                                             VAIDH_RUNS must name an empty folder

The plan is docs/POST_REVIEW_PLAN.md. The blocks use the runner of eval/blocks.py, so every one can be
stopped and started again with the same command. Nothing starts before the second freeze record is written,
or after a frozen file has changed.

Limits. All blocks together send at most `TOTAL` requests to the agent's model, answered or not. The limit
of one block counts answered requests only: an error of the provider does not use it up. After an error the
runner waits and tests the provider with one short request before it starts the next run.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from collections.abc import Callable
from pathlib import Path

from vaidh.core.config import RUNS_DIR, load_config
from vaidh.core.prompts import PROMPTS_DIR
from vaidh.supervisor.living import RunBusy, exclusive
from vaidh.supervisor.quota import Quota

from . import blocks, task4
from .blocks import AGENT, DATA, ROOT, Block, Command, Set, Step
from .freeze import changed
from .optimise import begin

TOTAL = 450
RECORD = ROOT / "results" / "post-review" / "frozen.json"
OUT = RUNS_DIR / "post-review"
HISTORY, LONG = "live-story-2", "post-long"
START, NIGHT, ROLLBACK = OUT / "began.json", "m3-story-to-e04", "post-rollback"


# --- what was sent -------------------------------------------------------------------------------------
def _quota() -> Quota:
    return Quota(RUNS_DIR / "llm_limits.sqlite", load_config().limits)


def began() -> float:
    """The moment of the first start. Everything sent since then counts."""
    if not START.exists():
        START.parent.mkdir(parents=True, exist_ok=True)
        START.write_text(json.dumps({"at": time.time()}) + "\n", "utf-8", newline="\n")
    return json.loads(START.read_text("utf-8"))["at"]


def may_send() -> int:
    return max(0, TOTAL - _quota().used_since(began()))


def room() -> dict[str, int]:
    left = blocks.left()
    return {**left, AGENT: min(left[AGENT], may_send() + blocks.SPARE)}


# --- the blocks ----------------------------------------------------------------------------------------
def _regression(_: int) -> list[Set]:
    folder = DATA / "common"
    command = ["VAIDH_PROMPT_SET=manual", "eval.checked", "agent.py", "--cases", str(folder / "cases.json")]
    command += ["--expected", str(folder / "expected.json"), "--output", str(OUT / "common-agent.json")]
    return [Set("regression", {AGENT: 72}, [[*command, "--again"]])]


def _lesson(_: int) -> list[Set]:
    return [Set("lesson", {AGENT: 32}, [["eval.lesson_transfer", "post-lesson", "--trials", "2"]])]


def _compare(task: str, history: str, case: str, trial: int, name: str, *strategies: str) -> Command:
    command = ["eval.compare", task, "--history", history, "--labels", "2", "--trials", "1"]
    command += ["--first", str(trial), "--cases", case]
    command += ["--strategies", *strategies] if strategies else []
    return [*command, "--out", str(OUT / f"{name}.json")]


def _memory(_: int) -> list[Set]:
    build = Step("history", lambda _: ["eval.long_case", "--name", LONG, "--tries", "4"])
    ask = Step("closed-files", lambda _: _compare("task2", LONG, "closed-files", 1, "task2-closed-files-1"))
    return [Set("closed-files", {AGENT: 68}, [build, ask])]


def _first_brief(trials: int) -> list[Set]:
    return [
        Set(f"first-brief-{n}", {AGENT: 14}, [
            _compare("task1", HISTORY, "first-brief", n, f"task1-first-brief-{n}", "adaptive")
        ])
        for n in range(1, trials + 1)
    ]  # fmt: skip


def _task4(trial: int) -> Callable[[int], list[Set]]:
    def run(case: str, workflow: str, number: int) -> Step:
        name = f"post-{case}-{workflow}"

        def command(n: int) -> Command:
            flags = ["--from", NIGHT, "--attempt", str(number + 100 * (n - 1)), "--prefix", "post"]
            return ["eval.task4", "run", case, "--workflow", workflow, *flags]

        return Step(f"{name}-{number}", command, lambda n: f"{name}-{number + 100 * (n - 1)}")

    def again(case: str) -> Callable[[], list[Step]]:
        def look() -> list[Step]:
            names = {w: run(case, w, trial).finished() for w in ("proactive", "adaptive")}
            shaped = [
                w for w, n in names.items() if n and task4.score(RUNS_DIR / n)["infrastructure_affected"]
            ]
            return [run(case, w, trial + 50) for w in shaped]

        return look

    def sets(_: int) -> list[Set]:
        return [
            Set(f"{case}-{trial}", {AGENT: need}, [run(case, w, trial) for w in ("proactive", "adaptive")],
                again(case))
            for case, need in (("quiet", 8), ("mixed", 46))
        ]  # fmt: skip

    return sets


def _rollback(_: int) -> list[Set]:
    return [Set("rollback", {AGENT: 32}, [["eval.rollback", ROLLBACK, "--trials", "2"]])]


# The names say the order. Minutes are for a provider that answers normally.
BLOCKS: dict[str, Block] = {
    b.name: b
    for b in (
        Block("a-regression", 1, _regression, cap=90, may_send=may_send),
        Block("b-lesson", 1, _lesson, cap=60, may_send=may_send),
        Block("c-memory", 1, _memory, cap=100, may_send=may_send),
        Block("d-first-brief", 3, _first_brief, cap=60, may_send=may_send),
        Block("e-task4", 1, _task4(1), cap=80, may_send=may_send),
        Block("f-rollback", 1, _rollback, cap=48, may_send=may_send),
        Block("g-task4-again", 1, _task4(2), cap=80, may_send=may_send),
    )
}
MINUTES = {"a-regression": 6, "b-lesson": 6, "c-memory": 12, "d-first-brief": 6, "e-task4": 8,
           "f-rollback": 4, "g-task4-again": 8}  # fmt: skip


def restore_prompts(prompts: Path = PROMPTS_DIR) -> bool:
    """A hard stop during the rollback block leaves the deliberately worse prompt active. Put the pointer
    back before the frozen files are compared. Only for the holder of the lock: no block may be running."""
    folder = RUNS_DIR / "rollback" / ROLLBACK
    if not (folder / "begun.json").exists() or (folder / "report.json").exists():
        return False
    begin(folder, prompts)
    return True


def ready() -> str | None:
    """Why nothing may start, or None."""
    if not RECORD.exists():
        return "Not started: the second freeze record is not written yet. See docs/POST_REVIEW_PLAN.md."
    if moved := changed(RECORD):
        return f"Not started: these files have changed since final-freeze-2: {', '.join(moved[:5])}"
    return None


def plan() -> str:
    done, sent = blocks.progress(), _quota().used_since(began()) if START.exists() else 0
    lines = [
        "| Block | Expected calls | Limit of answered calls | Minutes | State |",
        "|---|---|---|---|---|",
    ]
    total = [0, 0]
    for name, block in BLOCKS.items():
        need = blocks.total(block.sets(block.trials))[AGENT]
        total = [total[0] + need, total[1] + MINUTES[name]]
        state = done.get(name, {}).get("status", "not started")
        lines.append(f"| {name} | {need} | {block.cap} | {MINUTES[name]} | {state} |")
    lines.append(
        f"| all | {total[0]} | {TOTAL} requests in all, errors included | {total[1]} | {sent} sent |"
    )
    return "\n".join(lines)


def status() -> str:
    answered, refused = _quota().ended_since(AGENT, began()) if START.exists() else (0, 0)
    return (
        f"answered {answered}, ended with an error {refused}, may still be sent {TOTAL - answered - refused}"
    )


def run(names: list[str], mode: str = "measure") -> int:
    """In their order. The first block that cannot be finished ends the work, so that no half of a
    comparison is left and no later block takes the calls of an earlier one."""
    blocks.OUT = OUT
    began()
    for name in names:
        block = BLOCKS[name]
        report = blocks.run_block(block, mode, room, block.trials)
        print(f"{name}: {report['status']}", flush=True)
        if report["status"] != "complete":
            print("The same command goes on from here." if report["status"].startswith("stopped in") else "")
            return 1
    print(status())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("action", choices=["plan", "go", "run", "status", "rehearse"])
    parser.add_argument("names", nargs="*")
    args = parser.parse_args(argv)
    if unknown := [n for n in args.names if n not in BLOCKS]:
        raise SystemExit(f"unknown blocks: {', '.join(unknown)}; known: {', '.join(BLOCKS)}")
    if args.action in ("plan", "status"):
        print(plan() if args.action == "plan" else status())
        return 0
    if args.action == "rehearse":
        if not os.environ.get("VAIDH_RUNS"):
            print("Set VAIDH_RUNS to an empty folder first, so that no real run is touched.")
            return 1
        return run(list(args.names or BLOCKS), "fake")
    blocks.keep_awake()
    try:
        with exclusive(blocks.LOGS):
            restore_prompts()
            if why := ready():
                print(why)
                return 1
            return run(list(args.names or BLOCKS) if args.action == "run" else list(BLOCKS))
    except RunBusy:
        print("this job is running already, in another window")
        return 1
    except KeyboardInterrupt:
        print("stopped. The same command goes on from here.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
