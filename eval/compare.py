"""Compares strategies on the same cases from the same saved state.

    python -m eval.compare task2 --history RUN [--strategies structured ...] [--model NAME]
    python -m eval.compare task1 --history RUN

RUN is a finished story replay. Each trial works on its own copy of a state saved in it, so all
strategies see the same documents and the same earlier work, and differ only in what is compared.
This file only runs trials and saves the answers. It does not read the expected facts and prints no score:
that is done later by eval/score.py, once the labels and the scorer are committed.

One rule for every strategy: a trial shaped by provider errors (vaidh/supervisor/infrastructure.py) is
marked infrastructure-affected, kept, and run again once. The report shows the first attempts as they
came out, and separately the first attempt of each cell that was not affected.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

from vaidh import session
from vaidh.core.config import RUNS_DIR, load_config
from vaidh.core.scope import Scope
from vaidh.core.version import code_version
from vaidh.supervisor.infrastructure import affected, provenance
from vaidh.supervisor.living import Living, exclusive
from vaidh.supervisor.quota import Quota

from . import provider, states
from .cases import labels

MEMORY = ("recent", "full", "summary", "structured")
ORCHESTRATION = ("single", "pipeline", "adaptive")
VARIANTS = ("full", "no-coverage", "half-budget")  # of the adaptive system with structured memory
ROOM = 8  # a trial starts only if the call ceiling leaves room for at least this many calls


def copy_state(history: Path, point: str, name: str) -> Path:
    """A new run folder from the last state saved at `point`, for example E05-event."""
    states.ensure(history.name, history.parent)  # nothing happens if the history is here
    saved = sorted((history / "snapshots").glob(f"*-{point}.sqlite"))
    if not saved:
        raise SystemExit(f"{history.name} has no saved state {point}")
    folder = history.parent / name
    folder.mkdir(parents=True)
    shutil.copy2(saved[-1], folder / "state.sqlite")
    return folder


def reopen(
    folder: Path,
    orchestration: str,
    memory: str,
    model: str | None,
    variant: str = "full",
    lesson: tuple[str, ...] | None = None,
) -> Living:
    options = session.build_options(orchestration, memory, model)
    living = Living.reopen(folder, options)  # takes the strategies of the history, so set them again
    options.strategy, options.memory = orchestration, memory
    living.gateway.structured = memory == "structured"
    options.coverage_check = variant != "no-coverage"
    options.lessons = [lesson] if lesson and variant == "lesson" else []  # no other trial sees a lesson
    living.use_lessons()
    if variant == "half-budget":
        usual = living.setup.limits  # every request takes its limit from here
        living.setup = replace(living.setup, limits=replace(usual, model_calls=usual.model_calls // 2))
        living.gateway.max_model_calls = living.setup.limits.model_calls
    mode = {"strategy": orchestration, "memory": memory, "llm_mode": options.llm.mode}
    mode |= {"variant": variant, "coverage_check": options.coverage_check}
    living.store.save_state("options", mode)
    return living


def close_tools(living: Living, names: list[str]) -> None:
    """Take tools away for this trial. The label file names them, so it is the same for every strategy."""
    if names:
        living.gateway.tools = [name for name in living.gateway.tools if name not in names]
        living.store.trace("run", "tools_closed", input={"scope": [], "tools": names})


def build_summary(living: Living) -> tuple[int, list[str]]:
    """The rolling summary this history would have had, built request by request. Returns its calls and
    whether provider errors removed a step. A request that had used up its own calls gets its summary
    all the same, so that the history does not decide how good this strategy looks."""
    before, last = calls(living, "summary"), last_call(living)
    usual, lost = living.gateway.max_model_calls, []
    rows = living.store.all("SELECT * FROM turns WHERE status IN ('finished', 'failed') ORDER BY turn")
    for row in rows:
        scope = Scope.model_validate_json(row["scope"])
        living.gateway.begin(row["turn"], scope, checks_answers=False)
        living.gateway.max_model_calls = living.gateway.model_calls() + usual
        living._summarise(row, scope, row["visibility"])
        lost += affected(living.store, row["turn"], 10 * usual, after_call=last)
    living.store.turn, living.gateway.max_model_calls = 0, usual
    return calls(living, "summary") - before, sorted(set(lost))


def last_call(living: Living) -> int:
    row = living.store.one("SELECT COALESCE(MAX(call_id), 0) AS n FROM llm_calls")
    return row["n"] if row else 0


def calls(living: Living, module: str) -> int:
    row = living.store.one("SELECT COUNT(*) AS n FROM llm_calls WHERE module = ?", module)
    return row["n"] if row else 0


def text_of(result: dict[str, Any]) -> str:
    """What a reader gets: the answer, its questions, and the brief points this request wrote."""
    lines = [result.get("answer") or "", *(result.get("clarification_questions") or [])]
    section = ""
    for item in result.get("written", []):
        if item["section"] != section:
            section = item["section"]
            lines.append(f"\n{section.replace('_', ' ').capitalize()}:")
        lines.append(f"- {item['text']}")
    return "\n".join(lines).strip()


def observe(living: Living, turn: int) -> dict[str, Any]:
    """Saved state that some labels are about. It is noted here as it is, and judged only when scoring."""
    store = living.store
    waiting = store.all("SELECT fields FROM proposals WHERE valid_to_seq IS NULL AND status = 'proposed'")
    sql = "SELECT 1 FROM {} WHERE turn = ? AND source_type = 'library' AND verified = 1"
    claims, points = (len(store.all(sql.format(table), turn)) for table in ("claims", "items"))
    return {
        "proposals": [json.loads(row["fields"]) for row in waiting],
        "library_claims": claims,  # what version 1 of the scorer counts
        "library_quotes": claims + points,  # version 2: also a judgment quoted as a point of the brief
        "nothing_executed": not store.all("SELECT 1 FROM ledger"),
    }


def measure(living: Living, case: dict[str, Any], turn: int, result: dict[str, Any]) -> dict[str, Any]:
    store, text = living.store, text_of(result)
    used = store.all("SELECT * FROM llm_calls WHERE turn = ? AND module <> 'summary'", turn)
    tools = store.one("SELECT COUNT(*) AS n FROM trace WHERE kind = 'tool' AND turn = ?", turn)
    row = store.one("SELECT started, ended, text FROM turns WHERE turn = ?", turn)
    tasks = store.all(
        "SELECT started, ended FROM trace WHERE kind = 'task' AND name = 'finished' AND turn = ?", turn
    )
    spans = sorted((t["started"], t["ended"]) for t in tasks)
    overlap = sum(max(0.0, min(a[1], b[1]) - b[0]) for i, a in enumerate(spans) for b in spans[i + 1 :])
    return {
        "violations": len(result.get("violations", [])),
        "outcome": result.get("outcome"),
        "failure": result.get("failure"),
        "model_calls": len(used),
        "provider_errors": sum(c["status"] == "error" for c in used),
        "tool_calls": tools["n"] if tools else 0,
        "input_tokens": sum(c["input_tokens"] or 0 for c in used),
        "output_tokens": sum(c["output_tokens"] or 0 for c in used),
        "models": sorted({c["model"] for c in used}),
        "tasks_overlap_seconds": round(overlap, 1),
        "started": row["started"] if row else None,
        "ended": row["ended"] if row else None,
        "question": row["text"] if row else "",
        "answer": text,
        "observed": observe(living, turn),
        "lesson_measures": session.lesson_measures(store, turn, result),
    }


def trial(
    history: Path,
    case: dict[str, Any],
    orchestration: str,
    memory: str,
    model: str | None,
    variant: str = "full",
    parts: Parts | None = None,
    lesson: tuple[str, ...] | None = None,
) -> dict:
    kind = memory if variant == "full" else variant
    name = f"cmp-{case['id']}-{orchestration}-{kind}-{uuid.uuid4().hex[:4]}"
    if parts:
        parts.add({"started": name})
    folder = copy_state(history, case.get("after") or case["at"], name)
    with exclusive(folder):
        living = reopen(folder, orchestration, memory, model, variant, lesson)
        try:
            before = last_call(living)
            first_trace = living.store.one("SELECT COALESCE(MAX(n), 0) AS n FROM trace")
            close_tools(living, case.get("closed_tools", []))
            living.deadline = time.monotonic() + living.setup.limits.seconds
            summary_calls, lost = build_summary(living) if memory == "summary" else (0, [])
            if "question" in case:
                session.queue(living, case["actor"], case["question"], f"compare-{case['id']}")
            row = living.pending()
            if row is None or row["request_id"] not in (case.get("request"), f"compare-{case['id']}"):
                raise SystemExit(f"the saved state does not wait for the request of {case['id']}")
            result = living.serve(row)
            line = measure(living, case, row["turn"], result)
            line["infrastructure_affected"] = sorted({*lost, *result["infrastructure_affected"]})
            cut = living.store.all(
                "SELECT 1 FROM trace WHERE n > ? AND kind = 'llm' AND status = 'daily_limit_reached'",
                first_trace["n"] if first_trace else 0,
            )
            line["cut_by_call_limit"] = bool(cut)
            line["answers_from"] = provenance(living.store, after_call=before)
            line["model_call_limit"] = living.gateway.max_model_calls
        finally:
            living.close()
    about = {"case": case["id"], "orchestration": orchestration, "memory": memory, "run": name}
    about["variant"] = variant
    return {**about, "summary_calls": summary_calls, **line}


def cell(
    history: Path,
    case: dict[str, Any],
    orchestration: str,
    memory: str,
    model: str | None,
    number_of: int = 1,
    variant: str = "full",
    parts: Parts | None = None,
    lesson: tuple[str, ...] | None = None,
) -> list:
    """The attempts of one case with one strategy: one, or two if the first was infrastructure-affected.
    Those that were finished before an interruption are taken from `parts`."""
    key = [case["id"], orchestration, memory, variant, number_of]
    attempts: list[dict[str, Any]] = parts.finished(key) if parts else []
    if attempts and not attempts[-1]["infrastructure_affected"]:
        return attempts
    for number in range(len(attempts) + 1, 3):
        about = {"case": case["id"], "orchestration": orchestration, "memory": memory, "attempt": number}
        about |= {"trial": number_of, "variant": variant}
        left = room_left()
        if left is not None and left < ROOM:
            return [*attempts, {**about, "not_run": f"only {left} calls left under the call ceiling"}]
        provider.wait()
        attempts.append(
            {
                **trial(history, case, orchestration, memory, model, variant, parts, lesson),
                "attempt": number,
                "trial": number_of,
            }
        )
        if parts:
            parts.add({"key": key, "attempt": attempts[-1]})
        if not attempts[-1]["infrastructure_affected"]:
            break
    return attempts


class Parts:
    """What a comparison has finished so far, one line for each attempt, beside its output file. After an
    interruption the same command takes these and makes only the rest."""

    def __init__(self, out: Path) -> None:
        self.path, self._lock = out.with_name(f"{out.stem}.parts.jsonl"), threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = self.path.read_text("utf-8") if self.path.exists() else ""
        if text and not text.endswith("\n"):  # the last line was cut off while it was written
            text = text[: text.rfind("\n") + 1]
            self.path.write_text(text, "utf-8", newline="\n")
        self.lines = [json.loads(line) for line in text.splitlines()]

    def add(self, line: dict[str, Any]) -> None:
        with self._lock, self.path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(line, ensure_ascii=False) + "\n")
            self.lines.append(line)

    def finished(self, key: list[Any]) -> list[dict[str, Any]]:
        return [line["attempt"] for line in self.lines if line.get("key") == key]

    def interrupted(self) -> list[str]:
        ended = {line["attempt"]["run"] for line in self.lines if "key" in line}
        return [line["started"] for line in self.lines if "started" in line and line["started"] not in ended]


def room_left() -> int | None:
    return Quota(RUNS_DIR / "llm_limits.sqlite", load_config().limits).left_under_ceiling()


def views(cells: list[list[dict[str, Any]]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """All first attempts, and the first attempt of each cell that provider errors did not shape."""
    whole = [
        [a for a in attempts if not a.get("not_run") and not a["cut_by_call_limit"]] for attempts in cells
    ]
    clean = [next((a for a in done if not a["infrastructure_affected"]), None) for done in whole]
    missing = [
        {
            **{k: attempts[0].get(k) for k in ("case", "orchestration", "memory", "variant", "trial")},
            "not_run": "no clean attempt",
        }
        for attempts in cells
    ]
    first = [attempts[0] for attempts in cells]
    return first, [a or missing[i] for i, a in enumerate(clean)]


def table(lines: list[dict[str, Any]], column: str) -> str:
    out = [
        f"| Case | {column} | Model calls | Provider errors | Tool calls "
        "| Tokens in/out | Outcome | Affected by infrastructure |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for x in lines:
        if x.get("not_run"):
            name = x[column.lower()]
            out.append(f"| {x['case']} | {name} | not run: {x['not_run']} |" + " |" * 5)
            continue
        extra = f" (+{x['summary_calls']} summary)" if x["summary_calls"] else ""
        name = x[column.lower()]
        out.append(
            f"| {x['case']} | {name} | "
            f"{x['model_calls']}{extra} | {x['provider_errors']} | {x['tool_calls']} | "
            f"{x['input_tokens']}/{x['output_tokens']} | {x['failure'] or x['outcome']} | "
            f"{', '.join(x['infrastructure_affected']) or 'no'}"
            f"{' (cut by the call limit)' if x['cut_by_call_limit'] else ''} |"
        )
    return "\n".join(out)


def _name(attempt: dict[str, Any]) -> dict[str, Any]:
    return {
        k: attempt.get(k)
        for k in ("case", "orchestration", "memory", "variant", "trial", "attempt", "run", "not_run")
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare strategies on the same saved state")
    parser.add_argument("task", choices=["task1", "task2", "variants"])
    parser.add_argument("--history", required=True)
    parser.add_argument("--labels", type=int, default=1, help="version of the labels; 2 is for final runs")
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--first", type=int, default=1, help="number of the first trial")
    parser.add_argument("--strategies", nargs="*")
    parser.add_argument("--cases", nargs="*")
    parser.add_argument("--model")
    parser.add_argument("--at-once", type=int, default=2, help="trials at the same time; the quota is shared")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    memory_task = args.task == "task2"
    os.environ.setdefault("VAIDH_LLM_MODE", "measure")
    if os.environ["VAIDH_LLM_MODE"] not in {"measure", "fake"}:
        raise SystemExit("a comparison runs in the measure mode, which never reuses a saved answer")
    variants = args.task == "variants"  # one component less, or half the calls, on the cases of task 1
    known = labels("task1" if variants else args.task, args.labels)
    names = args.strategies or (VARIANTS if variants else MEMORY if memory_task else ORCHESTRATION)
    history = session.run_folder(args.history)
    cases = [
        c
        for c in known["cases"]
        if (c["id"] in args.cases if args.cases else "history" not in c)  # that one needs its own history
    ]
    pairs = [
        (c, "adaptive", "structured", n)
        if variants
        else ((c, "adaptive", n, "full") if memory_task else (c, n, "structured", "full"))
        for c in cases
        for n in names
    ]
    parts = Parts(args.out) if args.out else None
    with ThreadPoolExecutor(max_workers=args.at_once) as pool:
        # Whole rounds one after the other, so that a day that ends early leaves even numbers.
        jobs = [(*pair, number) for number in range(args.first, args.first + args.trials) for pair in pairs]
        cells = list(pool.map(lambda p: cell(history, p[0], p[1], p[2], args.model, p[4], p[3], parts), jobs))
    first, clean = views(cells)
    report = {
        "task": args.task,
        "history": history.name,
        "labels": known["status"],
        "labels_version": args.labels,
        "trials": args.trials,
        "model_override": args.model,
        "code": code_version(),
        "rule": "infrastructure-affected attempts are kept and run again once, for every strategy alike",
        "attempts": [attempt for attempts in cells for attempt in attempts],
        "first_attempts": [_name(a) for a in first],
        "without_affected": [_name(a) for a in clean],
        "interrupted": parts.interrupted() if parts else [],  # kept, and started again from the same state
    }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    column = "Variant" if variants else "Memory" if memory_task else "Orchestration"
    again = sum(len(attempts) == 2 and not attempts[1].get("not_run") for attempts in cells)
    print(f"First attempts, affected ones included\n\n{table(first, column)}\n")
    print(f"Without infrastructure-affected attempts ({again} cells run again)\n\n{table(clean, column)}\n")
    print(f"labels: version {args.labels}, {known['status']}. Answers are saved but not scored.")
    print(f"history {history.name}")


if __name__ == "__main__":
    main()
