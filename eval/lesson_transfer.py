"""Does a lesson from one failed request help with another one? Post-review.

    python -m eval.lesson_transfer NAME [--trials 2]

1. The model reads the log of a real run that failed, `SOURCE`, and writes at most three lessons. The log has
   the names and results of the steps only. Code refuses a lesson with facts of the matter in it.
2. The lesson is tried on the first of `TARGETS` whose words fit its trigger. Code picks it, before any trial.
   If no lesson fits any of them, the model is asked again, at most `ASKS` times in all.
3. Each trial starts from the same saved state, without and with the lesson in turn.
4. The rule in src/vaidh/lessons.py keeps the lesson or removes it. It sees no label. Whether the answers are
   right is scored afterwards from the saved output, like in every other comparison.

Every finished step is saved, so the same command goes on after an interruption.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from vaidh import lessons, session
from vaidh.core.config import RUNS_DIR
from vaidh.core.version import code_version
from vaidh.storyformat import load_story

from . import provider, states
from .cases import labels
from .compare import Parts, _name, cell, views

SOURCE = (
    "cmp-first-brief-adaptive-structured-ce86"  # failed: sent back for parts not named, then no calls left
)
HISTORY = "live-story-2"
TARGETS = (("task2", "payment-position"), ("task2", "catch-up"), ("task1", "hearing-reminder"))
ASKS = 3
SIDES = ("full", "lesson")
Row = dict[str, Any]


def targets() -> list[Row]:
    found = []
    for task, name in TARGETS:
        case = next(c for c in labels(task, 2)["cases"] if c["id"] == name)
        if "question" not in case:  # a request of the story
            requests = load_story(session.DATA_DIR / "story").requests
            case = {**case, "goal": requests[case["request"]].text}
        found.append({"goal": case.get("question", ""), **case})
    return found


def choose(known: list[Row], cases: list[Row]) -> tuple[int, Row, list[str]] | None:
    """The first case that a waiting lesson fits, by the same words that decide whether a run sees it."""
    waiting = [
        (n, x) for n, x in enumerate(known) if x["status"] == "candidate" and x["source_run"] == SOURCE
    ]
    for case in cases:
        rows = [{"n": n, **x} for n, x in waiting]
        for row, words in lessons.fitting(rows, case["goal"]):
            return row["n"], case, words
    return None


def learn(folder: Path, cases: list[Row]) -> Row:
    """The lesson and the case for it, chosen once and kept."""
    path = folder / "choice.json"
    if path.exists():
        return json.loads(path.read_text("utf-8"))
    states.ensure(SOURCE)
    asked = folder / "asked.json"
    answers: list[Any] = json.loads(asked.read_text("utf-8")) if asked.exists() else []
    while (found := choose(lessons.load(), cases)) is None and len(answers) < ASKS:
        provider.wait()
        answers.append(session.extract_lessons(SOURCE, session.build_options()))
        _write(asked, answers)
    if found is None:
        choice: Row = {"tested": False, "why": f"no lesson of {len(answers)} requests fits another case"}
    else:
        number, case, words = found
        lesson = lessons.load()[number]
        choice = {"tested": True, "number": number, "case": case["id"], "fits_by": words}
        choice |= {k: lesson[k] for k in ("text", "trigger", "reason", "source_run", "source_requests")}
    _write(path, choice)
    return choice


def _write(path: Path, body: Any) -> None:
    path.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("name")
    parser.add_argument("--trials", type=int, default=2)
    args = parser.parse_args(argv)
    os.environ.setdefault("VAIDH_LLM_MODE", "measure")
    folder = RUNS_DIR / "lesson-transfer" / args.name
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "report.json"
    if out.exists():
        print(f"{folder} is finished")
        return 0
    cases = targets()
    choice = learn(folder, cases)
    report: Row = {
        "label": "post-review", "task": "lesson", "history": HISTORY, "labels": "unreviewed",
        "labels_version": 2, "trials": args.trials, "code": code_version(), "lesson": choice,
    }  # fmt: skip
    if choice["tested"]:
        case = next(c for c in cases if c["id"] == choice["case"])
        lesson, parts = lessons.given(lessons.load()[choice["number"]]), Parts(out)
        cells = [
            cell(session.run_folder(HISTORY), case, "adaptive", "structured", None, n, side, parts, lesson)
            for n in range(1, args.trials + 1)
            for side in SIDES
        ]
        attempts = [a for attempts in cells for a in attempts]
        last = [attempts[-1] for attempts in cells]
        first, clean = views(cells)
        report |= {
            "attempts": attempts,
            "first_attempts": [_name(a) for a in first],
            "without_affected": [_name(a) for a in clean],
            "interrupted": parts.interrupted(),
        }
        shaped = [a.get("run") for a in last if a.get("not_run") or a["infrastructure_affected"]]
        if shaped:  # nothing is decided from runs that the provider spoiled
            report["decision"] = {"status": "not decided", "reasons": [f"no clean run: {shaped}"]}
        else:
            sides = [[a["lesson_measures"] for a in last if a["variant"] == side] for side in SIDES]
            runs = [{"run": a["run"], "request": case["id"], "with": a["variant"] == "lesson"} for a in last]
            decided = session.decide_lesson(choice["number"], sides[0], sides[1], runs)
            report["decision"] = {k: decided[k] for k in ("status", "reasons", "trials")}
    _write(out, report)
    shown = {"lesson": choice.get("text"), "case": choice.get("case"), "decision": report.get("decision")}
    print(json.dumps(shown, ensure_ascii=False)[:1500])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
