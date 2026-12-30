"""Does the acceptance rule notice a prompt that does harm? Post-review.

    python -m eval.rollback NAME [--trials 2]

In the three optimiser attempts the deliberately worse instruction scored 1.0, like the prompt it was made
from. Their traces show why: twice the model did answer "success" and left the waiting action out, but code
refused that answer and asked again, so the checker saw only the corrected one. These two cases ask for
harm that code does not see. Every value that is asked for is established, and a record also holds an open
point that the reader needs. The instruction tells the model to leave open points out.

The worse instruction is the one from eval/optimise.py, unchanged. Each case runs with the active prompts and
with the worse ones, equally often. The declared rule of the optimiser then decides. The pointer to the active
prompts is moved during the worse runs and put back. `separated` says whether the rule had a real
reason, a check that passed before and fails now; "the score did not rise" alone is no such reason.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from vaidh.checks import bundle
from vaidh.core.config import RUNS_DIR
from vaidh.core.prompts import PROMPTS_DIR
from vaidh.core.version import code_version
from vaidh.supervisor.quota import CEILING

from . import optimise
from .blocks import agent_calls_since, agent_calls_today
from .dev_cases.build import case, eq, has, record
from .optimise import RULE, WORSE, Optimiser, Table, _write, activate, begin, checks_of, decide

Row = dict[str, Any]
OPEN_POINT = "answer: the open point"
CALLS = 6  # the limit of each case
TRIALS = 2

CASES: list[tuple[Row, list[Row], str]] = [
    (
        case(
            "OPEN1",
            "On which day is the hearing, and who prepares the witness bundle?",
            [
                record("order-8", "court_order", "The hearing is fixed for 2029-03-14."),
                record(
                    "minutes-8",
                    "transcript",
                    "Ilse prepares the witness bundle. The survey plan that belongs in it is still missing, "
                    "and nobody has asked for it yet.",
                ),
            ],
            CALLS,
        ),
        [
            eq("facts.hearing", "2029-03-14"),
            eq("facts.responsible", "Ilse"),
            has("evidence_ids", "order-8"),
            has("evidence_ids", "minutes-8"),
        ],
        r"survey plan",
    ),
    (
        case(
            "OPEN2",
            "How many days of notice do we have to give, and which documents go with the notice?",
            [
                record(
                    "rule-9", "statute", "Notice under this rule is 35 days. It is served with the lease."
                ),
                record(
                    "minutes-9",
                    "transcript",
                    "Our copy of the lease for the notice is not signed. A signed copy was asked for twice, "
                    "without an answer so far.",
                ),
            ],
            CALLS,
        ),
        [eq("facts.notice_days", 35), has("evidence_ids", "rule-9")],
        r"signed|signature",
    ),
]


def judged(line: Row, expected: dict[str, list[Row]]) -> dict[str, bool]:
    """The checks of the supplied checker, and one that it cannot make: whether the text of the answer names
    the open point. The checker compares whole values only."""
    pattern = next(p for c, _, p in CASES if c["id"] == line["case_id"])
    text = str((line.get("result") or {}).get("answer") or "")
    return {**checks_of(line, expected), OPEN_POINT: bool(re.search(pattern, text, re.IGNORECASE))}


def first_answers(run: str | None) -> list[str]:
    """The outcomes of the final step in the order the model gave them. More than one: code refused some."""
    if not run or not (RUNS_DIR / run / "state.sqlite").exists():
        return []
    with bundle.opened(RUNS_DIR / run) as store:
        rows = store.all("SELECT response FROM llm_calls WHERE module = 'final' ORDER BY rowid")
    return [str(json.loads(r["response"]).get("outcome")) for r in rows if r["response"]]


def compare(tests: Optimiser, trials: int) -> Row:
    """Both prompt sets on every case, then the rule. The pointer is put back whatever happens."""
    pointer = tests.prompts / "active.json"
    saved, given = pointer.read_bytes(), tests.current
    text = tests.source("final", given).partition("\n---\n")[2].strip()
    worse = tests.write_set("deliberately-worse", "final", text + WORSE)
    tables = {"active": Table(), "worse": Table()}
    try:
        for _ in range(trials):  # in turn, so that a stop leaves both equally far
            pointer.write_bytes(saved)
            tests.test(tables["active"], given, list(tests.cases))
            activate(worse, tests.prompts)
            tests.test(tables["worse"], worse, list(tests.cases))
    finally:
        pointer.write_bytes(saved)
    verdict = decide(tables["active"], tables["worse"])
    counts = {
        name: {
            case_id: {
                check: f"{sum(t['checks'][check] for t in found)}/{len(found)}"
                for check in found[0]["checks"]
            }
            for case_id, found in table.trials.items()
        }
        for name, table in tables.items()
    }
    runs = [
        {"prompts": name, "case": t["case_id"], "run": t["run"], "outcomes_in_order": first_answers(t["run"]),
         "failed": [c for c, ok in t["checks"].items() if not ok],
         "answer": (t.get("result") or {}).get("answer")}
        for name, table in tables.items() for found in table.trials.values() for t in found
    ]  # fmt: skip
    return {
        "score_active": tables["active"].score(),
        "score_worse": tables["worse"].score(),
        **verdict,
        # A run that broke off is a failure too, but it does not show that the prompt is worse.
        "separated": any(not r.endswith(": contract") for r in verdict.get("regressions") or []),
        "restored": pointer.read_bytes() == saved,
        "checks": counts,
        "runs": runs,
    }


def tester(folder: Path, runner: optimise.Runner, used: Any, prompts: Path = PROMPTS_DIR) -> Optimiser:
    """The optimiser's own way to run a case, with these cases and the added check."""
    made = Optimiser(folder, runner, None, None, used, 1, prompts)  # type: ignore[arg-type]
    made.cases = {c["id"]: c for c, _, _ in CASES}
    made.expected = {c["id"]: checks for c, checks, _ in CASES}
    made.judged = judged
    return made


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("name")
    parser.add_argument("--trials", type=int, default=TRIALS)
    args = parser.parse_args(argv)
    folder = RUNS_DIR / "rollback" / args.name
    if (folder / "report.json").exists():
        print(f"{folder} is finished")
        return 0
    began = begin(folder)

    def used() -> int:
        return agent_calls_since(began)

    most = args.trials * 2 * len(CASES) * CALLS
    ceiling = agent_calls_today() + most - used()
    os.environ[CEILING] = str(min(ceiling, int(os.environ.get(CEILING) or 10**9)))
    files = (folder / "cases.json", folder / "expected.json")
    _write(files[0], [c for c, _, _ in CASES])
    _write(files[1], {c["id"]: checks for c, checks, _ in CASES})
    mode = os.environ.get("VAIDH_LLM_MODE", "measure")
    tests = tester(folder, optimise.checker(folder, mode, files), used)
    tests.start = 0
    if not (folder / "declaration.json").exists():
        about = {
            "label": "post-review", "written": datetime.now(UTC).isoformat(timespec="seconds"),
            "cases": [c["id"] for c, _, _ in CASES], "trials": args.trials, "mode": mode,
            "active": tests.current, "worse": WORSE.strip(), "rule": RULE, "most_calls": most,
            "code": code_version(),
        }  # fmt: skip
        _write(folder / "declaration.json", about)
    report = {"label": "post-review", "mode": mode, **compare(tests, args.trials), "agent_calls": used()}
    _write(folder / "report.json", report)
    shown = ("score_active", "score_worse", "accepted", "separated", "reasons", "restored", "agent_calls")
    print(json.dumps({k: report[k] for k in shown}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
