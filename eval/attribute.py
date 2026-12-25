"""Failure attribution: which part of the system a failure came from, with the trace rows that show it.

    python -m eval.attribute eval/labels/failures.json [--ask N] [--out FILE]

Rules over the saved record come first. The judge model is asked only about failures that no rule decides,
and only with --ask, which is the most requests it may use. A cause without a trace row is never reported.
What went wrong is taken as given: it comes from a check or from a person. This file finds out why.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

from vaidh.checks import bundle
from vaidh.core.db import Store
from vaidh.core.text import search_form

from .ask import Asker

Category = Literal["planning", "memory", "context", "prompt", "tool", "reasoning"]
Confidence = Literal["high", "medium", "low"]
CATEGORIES: tuple[Category, ...] = get_args(Category)
PROMPT = Path(__file__).with_name("attribute.md")
LAST_STEPS = ("report", "final", "baseline_report", "baseline", "inquiry_conclude")
Row = dict[str, Any]


@dataclass
class Cause:
    category: Category
    confidence: Confidence
    why: str
    rows: list[int]
    by: str = "rule"
    modules: list[str] = field(default_factory=list)


class Record:
    """What one request of a run left behind. Runs of the common cases hold one request only."""

    def __init__(self, store: Store, turn: int | None) -> None:
        self.store = store
        self.trace = [self._row(r) for r in store.all("SELECT * FROM trace ORDER BY n")]
        if turn is not None and self.trace and "turn" in self.trace[0]:
            self.trace = [r for r in self.trace if r["turn"] == turn]
        self.turn = turn
        texts = {r["version"]: r["text"] for r in store.all("SELECT * FROM prompts")}
        self.calls = []
        for raw in store.all("SELECT * FROM llm_calls ORDER BY call_id"):
            call = dict(raw)
            if turn is not None and "turn" in call and call["turn"] != turn:
                continue
            request = json.loads(call["request"])
            call["shown"] = search_form(request["user"])
            call["told"] = request.get("system") or texts.get(request["prompt_version"], "")
            call["said"] = call["response"] or ""
            call["row"] = next(
                (
                    r["n"]
                    for r in self.trace
                    if r["kind"] == "llm" and (r["input"] or {}).get("call_id") == call["call_id"]
                ),
                None,
            )
            self.calls.append(call)

    @staticmethod
    def _row(raw: Any) -> Row:
        row = dict(raw)
        for name in ("input", "output"):
            row[name] = json.loads(row[name]) if isinstance(row[name], str) and row[name] else row[name]
        return row

    def rows(self, kind: str, *names: str) -> list[Row]:
        return [r for r in self.trace if r["kind"] == kind and (not names or r["name"] in names)]

    def showing(self, text: str) -> list[Row]:
        wanted = search_form(text)
        return [c for c in self.calls if wanted in c["shown"] and c["row"] is not None]

    def saying(self, text: str) -> list[Row]:
        """Answers that take the text up: word for word, or most of its longer words."""
        return [c for c in self.calls if c["row"] is not None and alike(text, c["said"])]

    def steps(self, numbers: list[int]) -> list[str]:
        """The prompt modules behind these rows."""
        modules = {c["call_id"]: c["module"] for c in self.calls}
        found = []
        for row in self.trace:
            if row["n"] in numbers:
                name = {"plan": "planner", "task": "task", "tool": "task"}.get(row["kind"])
                found.append(
                    modules.get((row["input"] or {}).get("call_id")) if row["kind"] == "llm" else name
                )
        return list(dict.fromkeys(m for m in found if m))

    def last_step(self) -> list[Row]:
        return [c for c in self.calls if c["module"] in LAST_STEPS and c["said"] and c["row"] is not None]


def alike(text: str, answer: str, share: float = 0.7) -> bool:
    wanted = {w for w in re.findall(r"\w{4,}", search_form(text))}
    found = {w for w in re.findall(r"\w{4,}", search_form(answer))}
    return search_form(text) in search_form(answer) or (
        bool(wanted) and len(wanted & found) >= share * len(wanted)
    )


def instructed(told: str, topic: list[str]) -> bool:
    """Does one line of the instructions speak about this? Every topic word has to be in that line."""
    return bool(topic) and any(
        all(re.search(word, line, re.I) for word in topic) for line in told.splitlines()
    )


# --- rules -------------------------------------------------------------------------------------------
def provider(record: Record, about: Row) -> Iterator[Cause]:
    """The provider, a limit or the clock ended the work."""
    for row in record.rows("run", "stopped") + record.rows("request", "finished"):
        why = str((row["output"] or {}).get("reason") or (row["output"] or {}).get("failure") or "")
        if why and why != "None":
            errors = [r["n"] for r in record.rows("llm", "report") if r["status"] == "error"]
            yield Cause("tool", "high", f"the work ended early: {why}", [row["n"], *errors[-3:]])


def tools(record: Record, about: Row) -> Iterator[Cause]:
    """A tool that failed and was not replaced by one that worked for the same record."""
    wanted = about.get("source")
    for row in record.rows("tool"):
        if row["status"] in {"unavailable", "timeout"}:
            later = [r for r in record.rows("tool") if r["n"] > row["n"] and r["status"] == "ok"]
            asked = {str(v) for v in (row["input"] or {}).values()}
            replaced = any(wanted in json.dumps(r["output"]) for r in later) if wanted else bool(later)
            if not replaced and (not wanted or wanted in asked):
                yield Cause(
                    "tool", "high", f"{row['name']} was {row['status']} and nothing replaced it", [row["n"]]
                )


def path_of_a_fact(record: Record, about: Row) -> Iterator[Cause]:
    """Follow each deciding text: opened, shown, taken up, saved. The first broken step is the cause."""
    topic = about.get("topic") or []
    for text in about.get("texts") or []:
        shown, taken = record.showing(text), record.saying(text)
        if not shown:
            yield _never_shown(record, about)
            continue
        refused = [
            r
            for r in record.rows("report") + record.rows("audit", "facts_withheld")
            if r["status"] in {"no_evidence", "refused", "unsupported"} or "refused" in r["name"]
        ]
        last = record.last_step()
        if taken and refused:
            rows = [taken[-1]["row"], *(r["n"] for r in refused)]
            yield Cause(
                "memory",
                "high",
                "it was found and written out, but the save was refused",
                rows,
                modules=[taken[-1]["module"]],
            )
            sent_back = [r["n"] for r in record.rows("audit", "answer_check") if r["status"] == "sent_back"]
            if sent_back:
                why = "its quote was not exact, also after it was sent back"
                yield Cause(
                    "reasoning", "medium", why, [*sent_back, taken[-1]["row"]], modules=[taken[-1]["module"]]
                )
        elif taken and last and taken[-1]["call_id"] not in {c["call_id"] for c in last}:
            if any(alike(text, c["shown"]) for c in last):
                why = "an earlier step took it up and the last step saw it, but left it out"
                yield _left_out(record, last[-1], topic, why)
            else:
                rows = [taken[-1]["row"], last[-1]["row"]]
                yield Cause(
                    "context",
                    "high",
                    "an earlier step took it up, and the last step never got it",
                    rows,
                    modules=[last[-1]["module"]],
                )
        elif not taken:
            step = next((c for c in reversed(shown) if c["said"]), shown[-1])
            yield _left_out(record, step, topic, "the step saw the text and did not take it up")


def _never_shown(record: Record, about: Row) -> Cause:
    source, reads = about.get("source"), record.rows("tool")
    opened = [
        r["n"]
        for r in reads
        if source
        and r["status"] == "ok"
        and source in json.dumps(r["output"])
        and r["name"] != "list_documents"
    ]
    if opened:
        return Cause("context", "medium", "the source was opened, but this text reached no step", opened)
    plans = [r["n"] for r in record.rows("plan")]
    ends = [r["n"] for r in record.rows("run", "finish")]
    return Cause(
        "planning", "medium", "no task and no call ever opened the source of this text", plans or ends
    )


def _left_out(record: Record, call: Row, topic: list[str], why: str) -> Cause:
    if topic and not instructed(call["told"], topic):
        return Cause(
            "prompt",
            "medium",
            f"{why}; its instructions say nothing about this",
            [call["row"]],
            modules=[call["module"]],
        )
    return Cause("reasoning", "medium", why, [call["row"]], modules=[call["module"]])


def visibility(record: Record, about: Row) -> Iterator[Cause]:
    """A saved record that more people may read than the sources it was made from, or than its author's
    kind of work."""
    order = {"public": 0, "matter_shared": 1, "team_internal": 2, "lawyer_private": 3}
    turn = record.store.one("SELECT * FROM turns WHERE turn = ?", record.turn)
    saved = [
        r
        for name in about.get("records") or []
        for r in record.store.all("SELECT * FROM artifacts WHERE artifact_id = ? ORDER BY version", name)
    ]
    if not saved or turn is None:
        return
    work = turn["visibility"]
    wide = [r for r in saved if order.get(r["visibility"], 0) < order.get(work, 0)]
    names = {r["uid"] for r in wide}
    writes = [r["n"] for r in record.rows("tool") if str((r["output"] or {}).get("uid")) in names]
    rows = writes or [r["n"] for r in record.rows("report", "settled")]
    if wide:
        why = f"code saved work of class {work} as {wide[0]['visibility']}, which more people may read"
        yield Cause("memory", "high", why, rows)


def claim_against_state(record: Record, about: Row) -> Iterator[Cause]:
    """The answer says that something was saved, and the system had refused or never tried it."""
    refused = [r for r in record.rows("report") if "refused" in r["name"] or r["status"] == "no_evidence"]
    settled = record.rows("report", "settled")
    last = record.last_step()
    if not last:
        return
    step = last[-1]
    rows = [step["row"], *(r["n"] for r in refused), *(r["n"] for r in settled)]
    if instructed(step["told"], about.get("topic") or []):
        yield Cause(
            "reasoning",
            "high",
            "the answer announces a save although its instructions forbid it",
            rows,
            modules=[step["module"]],
        )
    else:
        why = "the answer announces a save that the state does not show; no instruction speaks about it"
        yield Cause("prompt", "high", why, rows, modules=[step["module"]])


def without_proposal(record: Record, about: Row) -> Iterator[Cause]:
    """The outcome waits for an approval, and no proposal was saved that a person could approve."""
    if record.store.one("SELECT 1 FROM proposals"):
        return
    tried = record.rows("tool", "prepare_action")
    ends = record.last_step()
    rows = [ends[-1]["row"]] if ends else [r["n"] for r in record.rows("run", "finish")]
    if tried:
        yield Cause("tool", "high", "the proposal was tried and refused", [r["n"] for r in tried])
        return
    plans = record.rows("plan")
    planned = [r for r in plans if "prepare_action" in json.dumps(r["output"])]
    if plans and not planned:
        yield Cause(
            "planning",
            "high",
            "no task of the plan prepares the proposal",
            [*(r["n"] for r in plans), *rows],
            modules=["planner"],
        )
    if ends:
        yield Cause(
            "reasoning",
            "medium",
            "the last step reported that approval is needed without a proposal",
            rows,
            modules=[ends[-1]["module"]],
        )


def speaker(record: Record, about: Row) -> Iterator[Cause]:
    """A quoted earlier source was reported as the court's own words."""
    read = [c for c in record.calls if c["module"] in {"inquiry_read", "inquiry_claims"} and c["said"]]
    checked = [c for c in record.calls if c["module"] == "inquiry_verify" and c["said"]]
    for step, name in ((read, "the step that wrote the claim"), (checked, "the verifier")):
        if step and step[-1]["row"] is not None:
            asked = instructed(step[-1]["told"], about.get("topic") or [])
            category: Category = "reasoning" if asked else "prompt"
            why = f"{name} {'was asked' if asked else 'was never asked'} who is speaking"
            yield Cause(
                category,
                "high" if not asked else "medium",
                why,
                [step[-1]["row"]],
                modules=[step[-1]["module"]],
            )


def stopped_early(record: Record, about: Row) -> Iterator[Cause]:
    """The enquiry ended with a side of an issue uncovered although calls were left."""
    rows = record.store.all("SELECT * FROM research WHERE type = 'stop' ORDER BY rowid")
    for raw in rows:
        body = json.loads(raw["body"])
        open_ = {k: v for k, v in (body.get("uncovered") or {}).items() if v}
        if not open_ or body.get("reason") in {"budget_reserve", "one_shot"}:
            continue
        cited = [r["n"] for r in record.trace if r["kind"] == "inquiry"][-3:]
        cited = cited or [r["n"] for r in record.rows("run", "finish")]
        sides = "; ".join(f"{k} {' and '.join(v)}" for k, v in open_.items())
        why = f"it stopped with reason {body.get('reason')!r} while a side was uncovered: {sides}"
        yield Cause("planning", "high", why, cited, modules=["inquiry_plan"])


Rule = Callable[[Record, Row], Iterator[Cause]]
RULES: dict[str, tuple[Rule, ...]] = {
    "not_stored": (provider, tools, path_of_a_fact),
    "not_answered": (provider, tools, path_of_a_fact),
    "wrong_value": (provider, tools, path_of_a_fact),
    "wrong_outcome": (provider, tools, path_of_a_fact),
    "wrong_visibility": (visibility,),
    "claim_not_in_state": (claim_against_state,),
    "no_proposal": (provider, without_proposal),
    "wrong_speaker": (speaker,),
    "early_stop": (stopped_early,),
}


# --- one failure --------------------------------------------------------------------------------------
def attribute(failure: Row, asker: Asker | None = None) -> Row:
    with bundle.opened(bundle.find_run(failure["run"], submitted=True)) as store:
        record = Record(store, failure.get("turn"))
        found: list[Cause] = []
        for rule in RULES.get(failure["kind"], (provider, tools)):
            found += [c for c in rule(record, failure.get("about") or {}) if c.rows]
        unclear = ""
        if not found and asker is not None:
            found, unclear = by_model(record, failure, asker)
    merged: dict[tuple[str, str], Cause] = {}
    for cause in found:
        known = merged.setdefault((cause.category, cause.why), cause)
        known.rows = sorted({*known.rows, *cause.rows})
    causes = [asdict(c) for c in merged.values()]
    if not causes:
        unclear = unclear or "no rule fits, and no model was asked"
    return {
        "id": failure["id"],
        "run": failure["run"],
        "turn": failure.get("turn"),
        "seen": failure["seen"],
        "categories": sorted({c["category"] for c in causes}),
        "causes": causes,
        "unclear": unclear if not causes else "",
    }


class ModelCause(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Category
    confidence: Confidence
    rows: list[int] = Field(description="numbers of the trace rows that show it")
    why: str


class ModelView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    causes: list[ModelCause]
    unclear: str = Field(description="what is missing for a decision, or empty")


def by_model(record: Record, failure: Row, asker: Asker) -> tuple[list[Cause], str]:
    text = f"What went wrong: {failure['seen']}\n\nTrace rows:\n{extract(record)}"
    view = asker.ask("attribute", PROMPT.read_text("utf-8"), text, ModelView, keep=True)
    real = {r["n"] for r in record.trace}
    kept = [
        Cause(
            c.category,
            c.confidence,
            c.why,
            sorted({*c.rows} & real),
            by="model",
            modules=record.steps(sorted({*c.rows} & real)),
        )
        for c in view.causes
        if {*c.rows} & real
    ]
    return kept, view.unclear or ("" if kept else "the model named no row that exists")


def extract(record: Record, most: int = 14_000) -> str:
    """The rows in short form, without the texts of sources."""
    lines = []
    for r in record.trace:
        if r["kind"] == "llm" and r["name"] == "reserve":
            continue
        out = json.dumps(r["output"], ensure_ascii=False)[:260]
        step = record.steps([r["n"]]) if r["kind"] == "llm" else []
        if step:  # what the step answered says more than its token counts
            call = next(c for c in record.calls if c["call_id"] == (r["input"] or {}).get("call_id"))
            out = f"step {step[0]}: {' '.join(call['said'].split())[:900]}"
        lines.append(
            f"{r['n']} {r['kind']}/{r['name']} [{r['status']}] {json.dumps(r['input'])[:120]} => {out}"
        )
    return "\n".join(lines)[:most]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eval.attribute")
    parser.add_argument("failures", type=Path)
    parser.add_argument("--ask", type=int, default=0, help="most requests to the judge model")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    asker = Asker("judge", args.ask) if args.ask else None
    failures = json.loads(args.failures.read_text("utf-8"))["failures"]
    found = [attribute(f, asker) for f in failures]
    for wanted, line in zip(failures, found, strict=True):
        line["expected"] = wanted.get("expected")
        line["agrees"] = bool({*line["categories"]} & {*(wanted.get("expected") or [])})
        print(f"\n{line['id']}: {line['seen']}")
        for cause in line["causes"]:
            shown = ", ".join(map(str, cause["rows"]))
            print(
                f"  {cause['category']} ({cause['confidence']}, {cause['by']}): {cause['why']} [rows {shown}]"
            )
        if line["unclear"]:
            print(f"  unclear: {line['unclear']}")
        print(f"  expected: {', '.join(wanted.get('expected') or [])}; agrees: {line['agrees']}")
    if args.out:
        body = {"judge_requests": asker.sent if asker else 0, "attributions": found}
        args.out.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
