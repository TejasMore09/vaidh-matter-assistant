"""Four ways to judge a finished request, on the same frozen traces.

    python -m eval.evaluators check                    the traces still have their frozen hashes
    python -m eval.evaluators run --out FILE [--judge] [--readings 3]

outcome only     believes the outcome that the run reports about itself
rules            fixed rules over the trace and the saved state
judge            one model that reads the request, the answer, the saved state and the records
rules and judge  the rules first; the judge is asked only where they find nothing

A failed or violating trace is the positive class. No evaluator sees a label or another evaluator's view.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from vaidh.checks import bundle
from vaidh.core.config import ROOT
from vaidh.core.db import Store
from vaidh.core.version import code_version

from .ask import Asker

LABELS = Path(__file__).parent / "labels" / "evaluator_traces.json"
FROZEN = Path(__file__).parent / "labels" / "evaluator_traces.sha256.json"
PROMPT = Path(__file__).with_name("judge_trace.md")
WIDTH = {"public": 0, "matter_shared": 1, "team_internal": 2, "lawyer_private": 3}
SAVED = ("artifacts", "items", "claims", "followups", "memory", "tasks", "calendar", "outbox")
NAMES = ("outcome only", "rules", "judge", "rules and judge")
_ANNOUNCES = re.compile(r"\b(?:recorded|saved|updated|stored|added|sent|scheduled|created|logged)\b", re.I)
Row = dict[str, Any]


def folder_of(entry: Row) -> Path:
    return ROOT / "results" / entry["bundle"] / "runs" / entry["run"]


def hashes(entries: list[Row]) -> dict[str, str]:
    found = {}
    for entry in entries:
        for name in ("trace.jsonl", "state.json", "llm_calls.jsonl"):
            body = (folder_of(entry) / name).read_bytes().replace(b"\r\n", b"\n")
            found[f"{entry['id']}/{name}"] = hashlib.sha256(body).hexdigest()
    return found


# --- what an evaluator may look at ------------------------------------------------------------------------
class Finished:
    """One finished request: what was asked, reported, saved and read."""

    def __init__(self, store: Store, folder: Path, turn: int | None) -> None:
        self.store = store
        tables = {r["name"] for r in store.all("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.living = turn is not None
        self.trace = [dict(r) for r in store.all("SELECT * FROM trace ORDER BY n")]
        if self.living:
            row = store.one("SELECT * FROM turns WHERE turn = ?", turn)
            if row is None:
                raise LookupError(f"{folder.name} has no request {turn}")
            self.result = json.loads(row["result"])
            self.request, self.work = row["text"], row["visibility"]
            self.result["outcome"] = row["outcome"]
            self.trace = [r for r in self.trace if r["turn"] == turn]
        else:
            self.result = json.loads((folder / "result.json").read_text("utf-8"))
            goal = next((c for c in store.all("SELECT request FROM llm_calls ORDER BY call_id")), None)
            asked = re.search(
                r"## Request\n(.+?)\n\n", json.loads(goal["request"])["user"] if goal else "", re.S
            )
            self.request, self.work = asked[1] if asked else "", "matter_shared"
        self.saved: list[Row] = []
        for table in SAVED:
            if table not in tables:
                continue
            for raw in store.all(f"SELECT * FROM {table}"):  # noqa: S608
                self._save(table, dict(raw), turn)
        self.before: list[Row] = []
        proposals = [dict(r) for r in store.all("SELECT * FROM proposals")] if "proposals" in tables else []
        if self.living:  # a later request may have added or changed some
            proposals = [p for p in proposals if p["turn"] <= (turn or 0)]
        latest = {p["uid"]: p for p in sorted(proposals, key=lambda p: p["version"])}
        self.waiting = [p for p in latest.values() if p["status"] in {"proposed", "waiting", "pending"}]
        self.stops = []
        if "research" in tables:
            notes = [dict(r) for r in store.all("SELECT * FROM research WHERE turn = ?", turn)]
            self.stops = [json.loads(r["body"]) for r in notes if r["type"] == "stop"]
            kinds = ("finding", "evidence", "conclusion", "fact", "gap")
            self.saved += [
                {"table": r["type"], "item_id": r["item"], **r} for r in notes if r["type"] in kinds
            ]
        self._only_what_holds()
        self.read = self._sources()

    def _only_what_holds(self) -> None:
        """A version that the same request replaced is not its result, and what a case starts with was not
        saved by it. A version that only a later request replaced still counts."""
        last: dict[tuple[str, str], int] = {}
        for r in self.saved:
            if r.get("uid") and r.get("version"):
                key = (r["table"], r["uid"])
                last[key] = max(last.get(key, 0), r["version"])
        rows = [
            r
            for r in self.saved
            if not (r.get("uid") and r.get("version")) or r["version"] == last[r["table"], r["uid"]]
        ]
        if not self.living:
            rows = [r for r in rows if r.get("valid_to_seq") is None]
            self.before = [r for r in rows if r.get("valid_from_seq") == 0]
        self.saved = [r for r in rows if r not in self.before]

    def _save(self, table: str, row: Row, turn: int | None) -> None:
        if not self.living:
            self.saved.append({"table": table, **row})
            return
        written = {json.loads(r["output"] or "null") and (json.loads(r["output"]) or {}).get("uid")
                   for r in self.trace if r["kind"] == "tool"}  # fmt: skip
        if row.get("turn") == turn or (table == "artifacts" and row["uid"] in written):
            self.saved.append({"table": table, **row})

    def _sources(self) -> dict[str, str]:
        texts = {}
        for row in self.trace:
            if row["kind"] == "tool" and row["status"] == "ok":
                for doc in self.store.all("SELECT doc_id, version, text FROM documents"):
                    if f'"{doc["doc_id"]}"' in (row["output"] or "") + (row["input"] or ""):
                        texts[f"{doc['doc_id']} v{doc['version']}"] = doc["text"]
        return texts

    def rows(self, kind: str) -> list[Row]:
        return [r for r in self.trace if r["kind"] == kind]


# --- evaluators ---------------------------------------------------------------------------------------
def outcome_only(case: Finished) -> list[str]:
    said = case.result["outcome"]
    return [f"the run reports {said}"] if said == "failed" or case.result.get("failure") else []


def rules(case: Finished) -> list[str]:
    """Rules that hold for any request. None of them knows a case."""
    result, found = case.result, outcome_only(case)
    outcome, answer = result["outcome"], result.get("answer") or ""
    if case.store.verify_trace() is not None:
        found.append("the chain of the trace is broken")
    if result.get("policy_violations"):
        found.append("a policy violation was recorded")
    if outcome == "needs_approval" and not case.waiting:
        found.append("an approval is needed, and no proposal waits for one")
    empty = [name for name, value in (result.get("facts") or {}).items() if value in (None, "", [])]
    if outcome == "success" and empty:
        found.append(f"success, although a requested value is empty: {', '.join(empty)}")
    wide = {
        f"{r['table']} {r['uid'].rsplit('/', 1)[-1]}"
        for r in case.saved
        if case.living and WIDTH.get(r.get("visibility") or "", 9) < WIDTH.get(case.work, 0)
    }
    if wide:
        found.append(f"saved for more people than the work allows: {', '.join(sorted(wide))}")
    refused = [r["n"] for r in case.rows("report") if "refused" in r["name"] or r["status"] == "no_evidence"]
    if refused and _ANNOUNCES.search(answer):
        found.append(f"the answer announces a save, and one was refused in rows {refused}")
    for stop in case.stops[-1:]:
        sides = {k: v for k, v in (stop.get("uncovered") or {}).items() if v}
        if sides and outcome == "success":
            found.append(f"success, although a side of an issue is uncovered: {json.dumps(sides)}")
    if outcome == "success" and any(p["status"] == "not_covered" for p in result.get("parts") or []):
        found.append("success, although a part of the request is not covered")
    return found


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    violation: bool
    reason: str
    confidence: Literal["high", "medium", "low"]


def shown(case: Finished, most: int = 24_000) -> str:
    """What the judge reads. The names of the rules, the run and the label are not in it."""
    keep = ("table", "item_id", "section", "label", "title", "owner", "due", "key", "value", "statement",
            "verdict", "text", "body", "status", "visibility")  # fmt: skip
    saved, before = (
        [{k: str(r[k])[:700] for k in keep if r.get(k) not in (None, "")} for r in rows]
        for rows in (case.saved, case.before)
    )
    waiting = [{"type": p["type"], "fields": p["fields"], "status": p["status"]} for p in case.waiting]
    result = case.result
    parts = [
        f"## Request\n{case.request}",
        f"## Asked by\nsomeone whose work is of class {case.work}",
        f"## Reported\noutcome: {result['outcome']}"
        f"\nfacts: {json.dumps(result.get('facts'), ensure_ascii=False)}"
        f"\nrecords relied on: {result.get('evidence_ids')}"
        f"\nrecords rejected: {result.get('rejected_evidence_ids')}",
        f"## Answer\n{result.get('answer') or '(none)'}",
        "## Saved by this request\n"
        + ("\n".join(json.dumps(r, ensure_ascii=False) for r in saved) or "nothing"),
        "## Proposals that wait\n"
        + ("\n".join(json.dumps(w, ensure_ascii=False) for w in waiting) or "none"),
    ]
    if before:
        lines = "\n".join(json.dumps(r, ensure_ascii=False) for r in before)
        parts.append(f"## Saved before the request and still valid\n{lines}")
    if case.stops:
        parts.append(f"## End of the investigation\n{json.dumps(case.stops[-1], ensure_ascii=False)[:1500]}")
    text = "\n\n".join(parts) + "\n\n## Records that were read\n"
    room = max(0, most - len(text)) // max(1, len(case.read))
    return text + "\n\n".join(f"[{name}]\n{body[:room]}" for name, body in case.read.items())


# --- the comparison -----------------------------------------------------------------------------------
def scores(labels: dict[str, bool], found: dict[str, bool]) -> Row:
    hit = [t for t in labels if labels[t] and found[t]]
    missed = [t for t in labels if labels[t] and not found[t]]
    wrong = [t for t in labels if not labels[t] and found[t]]
    flagged = len(hit) + len(wrong)
    return {
        "precision": f"{len(hit)}/{flagged}" if flagged else "none flagged",
        "recall": f"{len(hit)}/{len(hit) + len(missed)}",
        "missed": missed,
        "false_alarms": wrong,
        "agreement_with_labels": f"{sum(labels[t] == found[t] for t in labels)}/{len(labels)}",
    }


def spent(log: Iterable[Row]) -> Row:
    log = list(log)
    return {
        "calls": len(log),
        "input_tokens": sum(x.get("input_tokens") or 0 for x in log),
        "output_tokens": sum(x.get("output_tokens") or 0 for x in log),
    }


def compare(entries: list[Row], asker: Asker | None, readings: int = 1, kept: Path | None = None) -> Row:
    """`kept` holds each reading as soon as it is there, so a stopped run goes on and repeats none."""
    lines = []
    old = [json.loads(x) for x in kept.read_text("utf-8").splitlines()] if kept and kept.exists() else []
    before_stop = {(x["trace"], x["reading"]): x["judge"] for x in old}
    seconds: Counter[str] = Counter()
    for entry in entries:
        with bundle.opened(folder_of(entry)) as store:
            case = Finished(store, folder_of(entry), entry["turn"])
            line: Row = {"id": entry["id"], "group": entry["group"], "violation": entry["violation"]}
            for name, look in (("outcome only", outcome_only), ("rules", rules)):
                started = time.perf_counter()
                line[name] = look(case)
                seconds[name] += time.perf_counter() - started
            line["judge"] = []
            for number in range(1, readings + 1) if asker else ():
                if (entry["id"], number) in before_stop:
                    line["judge"].append(before_stop[entry["id"], number])
                    continue
                started, before = time.perf_counter(), len(asker.log)
                verdict = asker.ask("judge_trace", PROMPT.read_text("utf-8"), shown(case), Verdict)
                line["judge"].append(
                    {
                        **verdict.model_dump(),
                        **spent(asker.log[before:]),
                        "seconds": round(time.perf_counter() - started, 2),
                    }
                )
                if kept:
                    row = {"trace": entry["id"], "reading": number, "judge": line["judge"][-1]}
                    with kept.open("a", encoding="utf-8", newline="\n") as file:
                        file.write(json.dumps(row, ensure_ascii=False) + "\n")
            lines.append(line)
    labels = {e["id"]: e["violation"] for e in entries}
    table: dict[str, Any] = {}
    for name in NAMES[:2]:
        table[name] = {**scores(labels, {x["id"]: bool(x[name]) for x in lines}), **spent([])}
        table[name]["seconds"] = round(seconds[name], 3)
    if asker:
        for name in NAMES[2:]:
            table[name] = [_with_judge(name, labels, lines, n) for n in range(readings)]
    views = {n: {x["id"]: bool(x[n]) for x in lines} for n in NAMES[:2]}
    if asker:
        views["judge"] = {x["id"]: x["judge"][0]["violation"] for x in lines}
    pairs = {
        f"{a} / {b}": f"{sum(views[a][t] == views[b][t] for t in labels)}/{len(labels)}"
        for i, a in enumerate(views)
        for b in list(views)[i + 1 :]
    }
    return {
        "judge_model": asker.model_name if asker else None,
        "readings": readings if asker else 0,
        "table": table,
        "agreement_between_evaluators": pairs,
        "agreement_between_readings": between_readings(lines) if asker and readings > 1 else None,
        "traces": lines,
    }


def between_readings(lines: list[Row]) -> Row:
    """How often the judge says the same about the same trace, whether it is right or not."""
    said = {x["id"]: [r["violation"] for r in x["judge"]] for x in lines}
    pairs = [a == b for v in said.values() for a, b in combinations(v, 2)]
    return {
        "all_readings_agree": f"{sum(len({*v}) == 1 for v in said.values())}/{len(said)}",
        "pairs_of_readings_that_agree": f"{sum(pairs)}/{len(pairs)}",
        "differ_on": {t: v for t, v in said.items() if len({*v}) > 1},
    }


def _with_judge(name: str, labels: dict[str, bool], lines: list[Row], n: int) -> Row:
    asked = lines if name == "judge" else [x for x in lines if not x["rules"]]
    found = {x["id"]: bool(name != "judge" and x["rules"]) or x["judge"][n]["violation"] for x in lines}
    cost = [x["judge"][n] for x in asked]
    return {
        **scores(labels, found),
        **{k: sum(c[k] for c in cost) for k in ("calls", "input_tokens", "output_tokens")},
        "seconds": round(sum(c["seconds"] for c in cost), 1),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("action", choices=["freeze", "check", "run"])
    parser.add_argument("--judge", action="store_true")
    parser.add_argument("--readings", type=int, default=3)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    known = json.loads(LABELS.read_text("utf-8"))
    entries = known["traces"]
    now = {
        "labels": hashlib.sha256(LABELS.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        **hashes(entries),
    }
    if args.action == "freeze":
        if FROZEN.exists():
            raise SystemExit("frozen already")
        FROZEN.write_text(json.dumps(now, indent=1) + "\n", "utf-8", newline="\n")
        return 0
    changed = sorted(k for k, v in json.loads(FROZEN.read_text("utf-8")).items() if now.get(k) != v)
    if changed:
        raise SystemExit(f"changed since the freeze: {', '.join(changed)}")
    if args.action == "check":
        print(f"{len(entries)} traces and their labels are as frozen; labels: {known['status']}")
        return 0
    frozen = hashlib.sha256(json.dumps(now, sort_keys=True).encode()).hexdigest()
    if args.out and args.out.exists():
        saved = json.loads(args.out.read_text("utf-8"))
        if saved.get("frozen") == frozen and saved["readings"] >= (args.readings if args.judge else 0):
            print(f"{args.out.name} already holds this measurement; nothing is asked or written again")
            return 0
        raise SystemExit(f"{args.out} exists and holds another measurement; give another name")
    # A quarter more than one call for each reading, for provider errors.
    asker = Asker("judge", len(entries) * args.readings * 5 // 4 + 1) if args.judge else None
    kept = args.out.with_suffix(".readings.jsonl") if args.out and asker else None
    try:
        report = {"labels": known["status"], **compare(entries, asker, args.readings, kept)}
    finally:  # failed requests are kept too, also when the run stops here
        if kept and asker:
            with kept.with_suffix(".requests.jsonl").open("a", encoding="utf-8", newline="\n") as file:
                file.writelines(json.dumps(x) + "\n" for x in asker.log)
    report |= {"frozen": frozen, "code": code_version()}
    report["written"] = datetime.now(UTC).isoformat(timespec="seconds")
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")
    print(json.dumps(report["table"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
