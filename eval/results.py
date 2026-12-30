"""Collects every measured run of results/ in one table, and the short tables of the summary.

    python -m eval.results            writes results/results.csv and the tables inside results/SUMMARY.md

One row is one metric of one run. Nothing is entered by hand: a row comes from a saved bundle, and its
trace path leads to the raw record. The phase is the label of the bundle, so round 1, post-fix and final
results never mix. SUMMARY.md keeps its own text; only what stands between the table marks is written.
"""

from __future__ import annotations

import csv
import json
import re
import statistics
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from vaidh.core.config import ROOT, load_config

RESULTS = ROOT / "results"
FIELDS = [
    "phase", "experiment", "task", "question_id", "case_id", "approach", "changed_component", "trial",
    "attempt", "infrastructure_affected", "model", "thinking_level", "budget_model_calls",
    "budget_tool_calls", "metric", "value", "count", "of", "model_calls", "tool_calls", "input_tokens",
    "output_tokens", "elapsed_seconds", "cost_usd", "estimated_paid_usd", "price_basis", "run", "trace_path",
    "code_commit", "source_hash", "labels", "stage",
]  # fmt: skip
Row = dict[str, Any]


def _json(path: Path) -> Any:
    return json.loads(path.read_text("utf-8"))


def _seconds(one: str | None, other: str | None) -> float | None:
    if not one or not other:
        return None
    return round((datetime.fromisoformat(other) - datetime.fromisoformat(one)).total_seconds(), 1)


class Bundle:
    def __init__(self, folder: Path) -> None:
        self.folder, self.manifest = folder, _json(folder / "manifest.json")
        self.phase, self.name = self.manifest["label"], folder.name

    def base(self, run: str | None, **fields: Any) -> Row:
        """What every row of a run shares. Token counts and prices are the run's own."""
        row = dict.fromkeys(FIELDS) | {"phase": self.phase, "experiment": self.name, "run": run} | fields
        config = self.folder / "runs" / str(run) / "config.json"
        if run and config.exists():
            about = _json(config)
            row["trace_path"] = (config.parent / "trace.jsonl").relative_to(ROOT).as_posix()
            row["model"] = row["model"] or ", ".join(about.get("models") or [])
            row["thinking_level"] = (about.get("settings") or {}).get("thinking_level")
            code = about.get("code")
            code = code[-1] if isinstance(code, list) and code else code or {}
            row["code_commit"], row["source_hash"] = code.get("commit"), code.get("source_hash")
            calls, tools = self._limits(config.parent, str(run))
            row["budget_model_calls"] = row["budget_model_calls"] or calls
            row["budget_tool_calls"] = row["budget_tool_calls"] or tools
        row["cost_usd"] = 0.0 if row["input_tokens"] is not None else None
        price = load_config().prices.get(str(row["model"]))
        if price and row["input_tokens"] is not None:
            paid = (row["input_tokens"] * price.input + (row["output_tokens"] or 0) * price.output) / 1e6
            row["estimated_paid_usd"] = round(paid, 6)
            row["price_basis"] = f"{price.input}/{price.output} USD per million, {price.source}, {price.date}"
        return row

    @staticmethod
    def _limits(folder: Path, run: str) -> tuple[int | None, int | None]:
        """The limits that the run wrote down when it started: for one case, or for each request."""
        if run.startswith("inv-"):
            limits = load_config().inquiry
            return limits.model_calls, limits.tool_calls
        with (folder / "trace.jsonl").open(encoding="utf-8") as file:
            for line in file:
                row = json.loads(line)
                if (row["kind"], row["name"]) == ("run", "start"):
                    found = row["output"].get("limits_per_request")
                    pair = found or [row["output"].get("model_calls"), row["output"].get("tool_calls")]
                    return pair[0], pair[1]
        return None, None


def _metric(base: Row, name: str, value: Any, of: int | None = None) -> Row:
    """A share keeps its count and its denominator; the value is the share itself."""
    if of is not None:
        return base | {
            "metric": name,
            "value": round(value / of, 4) if of else None,
            "count": value,
            "of": of,
        }
    return base | {"metric": name, "value": value}


# --- one reader for each kind of file ---------------------------------------------------------------------
def checker(bundle: Bundle, lines: list[Row]) -> Iterator[Row]:
    """Outputs of the supplied checker: the common cases, their repeats, and the prompt conditions."""
    for line in lines:
        about = {}
        config = bundle.folder / "runs" / str(line["run"]) / "config.json"
        if line["run"] and config.exists():
            about = _json(config).get("metadata") or {}
        source = line["checker_output"]
        named = re.match(r"prompts-(.+)-(\d+)\.json", source)
        system = "baseline" if about.get("strategy") == "single" else "proposed"
        base = bundle.base(
            line["run"],
            task="Task 5: prompts" if named else "Common cases",
            case_id=line["case_id"],
            approach=named[1] if named else system,
            changed_component="prompt set" if named else "whole system",
            trial=int(named[2]) if named else line["trial"],
            attempt=1,
            infrastructure_affected=bool(about.get("infrastructure_affected")),
            model_calls=line["model_calls"],
            tool_calls=line["tool_calls"],
            input_tokens=line["input_tokens"],
            output_tokens=line["output_tokens"],
            elapsed_seconds=line["wall_seconds"],
        )
        if "3" in source.split("-")[0] and not named:
            base["changed_component"] = "whole system, three repeats"
        yield _metric(base, "passed", int(bool(line["passed"])), 1)
        yield _metric(base, "failed_checks", len(line["failed_checks"] or []) + bool(line.get("error")))


def comparison(bundle: Bundle, report: Row) -> Iterator[Row]:
    task = report["task"]
    column = {"task2": "memory", "variants": "variant", "lesson": "variant"}.get(task, "orchestration")
    named = {
        "task1": "Task 1: orchestration",
        "task2": "Task 2: memory",
        "variants": "Task 5: ablation, budget",
        "lesson": "Task 2: lesson",
    }
    parts = {"task1": "orchestration", "task2": "memory policy"}
    for a in report["attempts"]:
        if not a.get("run"):
            continue
        changed = parts.get(task) or {
            "full": "none (control)",
            "no-coverage": "coverage check removed",
            "half-budget": "half the model calls",
            "lesson": "one lesson in the context",
        }.get(a[column], a[column])
        if report.get("model_override"):
            changed = "model configuration"
        score = a.get("score") or {}
        base = bundle.base(
            a["run"],
            task=named[task],
            case_id=a["case"],
            approach=f"{a[column]}, {', '.join(a['models'])}" if report.get("model_override") else a[column],
            changed_component=changed,
            trial=a.get("trial", 1),
            attempt=a["attempt"],
            infrastructure_affected=bool(a["infrastructure_affected"]) or a["cut_by_call_limit"],
            model=", ".join(a["models"]),
            budget_model_calls=a.get("model_call_limit"),
            model_calls=a["model_calls"] + a.get("summary_calls", 0),
            tool_calls=a["tool_calls"],
            input_tokens=a["input_tokens"],
            output_tokens=a["output_tokens"],
            elapsed_seconds=_seconds(a["started"], a["ended"]),
            labels=f"version {report.get('labels_version', 1)}, {report['labels']}",
        )
        if score:
            yield _metric(base, "relations_correct", score["correct"], score["counted"])
            yield _metric(base, "relations_wrong", score["wrong"], score["counted"])
            yield _metric(base, "broken_checks", len(score["broken_checks"]))
        yield _metric(base, "policy_violations", a["violations"])
        yield _metric(base, "outcome", a["failure"] or a["outcome"])


def research(bundle: Bundle, report: Row) -> Iterator[Row]:
    for r in report["runs"]:
        base = bundle.base(
            r["run"],
            task="Task 3: investigation",
            question_id=r["question"],
            case_id=r["question"],
            stage=r.get("stage"),
            approach=r["strategy"],
            changed_component="investigation strategy",
            trial=r.get("trial", 1),
            attempt=r["attempt"],
            infrastructure_affected=bool(r["infrastructure_affected"]),
            model_calls=r["model_calls"],
            tool_calls=r["tool_calls"],
            input_tokens=r["input_tokens"],
            output_tokens=r["output_tokens"],
            elapsed_seconds=_seconds(r["started"], r["ended"]),
            labels="unreviewed",
        )
        yield _metric(base, "outcome", r["outcome"])
        if not r.get("scored"):
            continue
        items, records = r["report"]["items"], r["records"]
        yield _metric(base, "findings_correct", sum(v == "correct" for v in items.values()), len(items))
        yield _metric(base, "findings_wrong", sum(v == "wrong" for v in items.values()), len(items))
        whole = len(records["reference_passages"])
        for name in ("shown", "saved_as_evidence", "used_in_a_finding"):
            yield _metric(base, f"reference_passages_{name}", len(records[name]), whole)
        yield _metric(
            base, "competing_passages_used", len(records["competing_used"]), len(records["competing"])
        )
        links = len(records["citation_links"])
        yield _metric(base, "citation_links_followed", links, records["citation_links_wanted"])
        yield _metric(base, "broken_checks", len(r["report"]["broken_checks"]))


def workflow(bundle: Bundle, trials: list[Row]) -> Iterator[Row]:
    for t in trials:
        whole = t["cost"]["whole_case"]
        base = bundle.base(
            t["run"],
            task="Task 4: workflow",
            case_id=t["case"],
            approach=t["workflow"],
            changed_component="workflow in the observation window",
            trial=t["attempt"] % 50 or t["attempt"],
            attempt=2 if t["attempt"] > 50 else 1,
            infrastructure_affected=bool(t["infrastructure_affected"]),
            model_calls=whole["calls"],
            input_tokens=whole["input_tokens"],
            output_tokens=whole["output_tokens"],
            elapsed_seconds=whole["seconds"],
            labels=t["labels"],
        )

        def share(name: str, text: str | None, base: Row = base) -> Iterator[Row]:
            if text:
                count, of = map(int, text.split("/"))
                yield _metric(base, name, count, of)

        yield from share(
            "needed_changes_before_the_next_request", t["window"]["recall_before_the_next_request"]
        )
        yield from share("useful_interventions", t["window"]["precision"])
        yield from share(
            "needed_changes_after_the_next_request", (t["after_the_next_request"] or {}).get("recall")
        )
        yield _metric(base, "unnecessary_interventions", len(t["window"]["unnecessary"]))
        yield _metric(base, "window_model_calls", t["cost"]["window"]["calls"])
        yield _metric(base, "window_seconds", t["cost"]["window"]["seconds"])
        if t["recovery"]:
            yield _metric(base, "recovered", int(t["recovery"]["recovered"]), 1)
            yield _metric(base, "duplicate_effects", t["recovery"]["duplicate_effects"])
        kept = t["preserved"]
        yield _metric(base, "unrelated_records_changed", sum(len(v["changed"]) for v in kept.values()))


def judges(bundle: Bundle, report: Row) -> Iterator[Row]:
    for name, found in report["table"].items():
        for n, reading in enumerate(found if isinstance(found, list) else [found], start=1):
            base = bundle.base(
                None,
                task="Task 5: evaluators",
                case_id=f"{len(report['traces'])} frozen traces",
                approach=name,
                changed_component="evaluator",
                trial=n,
                attempt=1,
                model=report["judge_model"] if reading["calls"] else "none",
                model_calls=reading["calls"],
                input_tokens=reading["input_tokens"],
                output_tokens=reading["output_tokens"],
                elapsed_seconds=reading["seconds"],
                labels=report["labels"],
            )
            base["trace_path"] = f"results/{bundle.name}/{report['file']}"
            for metric in ("precision", "recall", "agreement_with_labels"):
                if "/" in reading[metric]:
                    yield _metric(base, metric, *map(int, reading[metric].split("/")))
            yield _metric(base, "missed_violations", len(reading["missed"]))


def optimiser(bundle: Bundle, log: list[Row]) -> Iterator[Row]:
    for line in log:
        if line["what"] not in {"baseline", "accepted", "rejected", "rollback test"}:
            continue
        name = line.get("candidate") or line["what"]
        base = bundle.base(None, task="Task 5: prompt optimiser", case_id="development cases", approach=name,
                           changed_component=f"{line.get('module') or 'no'} instruction",
                           trial=1, attempt=1, labels="unreviewed")  # fmt: skip
        base["trace_path"] = f"results/{bundle.name}/optimiser_log.json"
        score = line.get("score", line.get("score_after"))
        if score is not None:
            yield _metric(base, "development_score", score)
        yield _metric(base, "regressions", len(line.get("regressions") or []))
        yield _metric(base, "decision", line["what"])


def rollback(bundle: Bundle, report: Row, file: str) -> Iterator[Row]:
    """The active and the deliberately worse prompt on the same cases, and what the rule decided."""
    for approach, score in (("active", report["score_active"]), ("worse", report["score_worse"])):
        base = bundle.base(None, task="Task 5: rollback", case_id="rollback cases", approach=approach,
                           changed_component="final instruction", trial=1, attempt=1,
                           labels="unreviewed")  # fmt: skip
        base["trace_path"] = f"results/{bundle.name}/{file}"
        yield _metric(base, "development_score", score)
        if approach == "worse":
            yield _metric(base, "regressions", len(report["regressions"]))
            yield _metric(base, "decision", "accepted" if report["accepted"] else "rejected")
            yield _metric(base, "restored", int(report["restored"]), 1)


def story(bundle: Bundle) -> Iterator[Row]:
    for path in sorted(bundle.folder.glob("runs/*/story_check.json")):
        found = _json(path)
        calls = [json.loads(x) for x in (path.parent / "llm_calls.jsonl").read_text("utf-8").splitlines()]
        base = bundle.base(
            path.parent.name,
            task="Full story",
            case_id="story",
            approach="proposed",
            trial=1,
            attempt=1,
            model_calls=len(calls),
            input_tokens=sum(c["input_tokens"] or 0 for c in calls),
            output_tokens=sum(c["output_tokens"] or 0 for c in calls),
        )
        yield _metric(base, "checks_passed", sum(c["passed"] for c in found), len(found))


def rows() -> list[Row]:
    found: list[Row] = []
    for manifest in sorted(RESULTS.glob("*/manifest.json")):
        bundle = Bundle(manifest.parent)
        for path in sorted(bundle.folder.glob("*.json")):
            if path.name in {"manifest.json", "prompts.json"} or path.name.endswith("_v1.json"):
                continue
            body = _json(path)
            if path.name == "checks.json":
                found += checker(bundle, body)
            elif path.name == "optimiser_log.json":
                found += optimiser(bundle, body)
            elif isinstance(body, dict) and "attempts" in body and "scoring" in body:
                found += comparison(bundle, body)
            elif isinstance(body, dict) and "judge_calls" in body and "runs" in body:
                found += research(bundle, body)
            elif isinstance(body, dict) and "score_worse" in body:
                found += rollback(bundle, body, path.name)
            elif isinstance(body, dict) and "judge_model" in body:
                found += judges(bundle, body | {"file": path.name})
            elif isinstance(body, list) and body and "workflow" in body[0] and "window" in body[0]:
                found += workflow(bundle, body)
        if not bundle.name.startswith("m3-part-a"):  # that story stops after its fourth event
            found += story(bundle)
    return found


# --- short tables ------------------------------------------------------------------------------------
def spread(values: list[float], share: bool) -> str:
    def show(x: float) -> str:
        return f"{100 * x:.0f}%" if share else f"{x:,.0f}" if abs(x) >= 10 else f"{x:.2g}"

    if not values:
        return "-"
    middle, low, high = statistics.mean(values), min(values), max(values)
    return show(middle) + (f" ({show(low)} to {show(high)})" if high > low else "")


def table(some: list[Row], metric: str) -> str:
    """One line for each approach on each case: counts, the spread over trials, and what it cost."""
    out = [
        f"| Case | Approach | Trials | {metric.replace('_', ' ')} | Counts "
        "| Model calls | Tokens in / out | Seconds | Paid estimate, USD |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    lines = [r for r in some if r["metric"] == metric]
    for key in dict.fromkeys((r["case_id"], r["approach"]) for r in lines):
        group = [r for r in lines if (r["case_id"], r["approach"]) == key]
        whole = all(r["of"] for r in group)
        counts = ", ".join(f"{r['count']}/{r['of']}" if whole else str(r["value"]) for r in group)
        numbers = [r["value"] for r in group if isinstance(r["value"], int | float)]

        def over(name: str, group: list[Row] = group) -> str:
            return spread([r[name] for r in group if r[name] is not None], False)

        paid = [r["estimated_paid_usd"] for r in group if r["estimated_paid_usd"] is not None]
        out.append(
            f"| {key[0]} | {key[1]} | {len(group)} | {spread(numbers, whole)} | {counts} "
            f"| {over('model_calls')} "
            f"| {over('input_tokens')} / {over('output_tokens')} | {over('elapsed_seconds')} "
            f"| {f'{statistics.mean(paid):.4f}' if paid else '-'} |"
        )
    return "\n".join(out)


def separate(some: list[Row], metric: str) -> dict[tuple[str, str], bool]:
    """For two approaches: do their trials not overlap, on the shares of a whole trial? Only then may the
    summary call one of them better. One trial shows no spread, so it never counts as apart."""
    totals: dict[str, dict[Any, list[int]]] = {}
    for r in some:
        if r["metric"] == metric and r["of"]:
            pair = totals.setdefault(r["approach"], {}).setdefault(r["trial"], [0, 0])
            pair[0] += r["count"]
            pair[1] += r["of"]
    shares = {a: [c / n for c, n in trials.values()] for a, trials in totals.items()}
    names = sorted(a for a in shares if len(shares[a]) > 1)
    return {
        (a, b): max(shares[a]) < min(shares[b]) or max(shares[b]) < min(shares[a])
        for i, a in enumerate(names)
        for b in names[i + 1 :]
    }


MARK = re.compile(r"(<!-- table: (.+?) -->\n)(.*?)(<!-- end -->)", re.S)


def fill(text: str, found: list[Row]) -> str:
    """A mark names filters and the metric, such as: phase=final; task=Task 1: orchestration; metric=passed"""

    def one(match: re.Match[str]) -> str:
        wanted = dict(part.strip().split("=", 1) for part in match[2].split(";"))
        metric = wanted.pop("metric")
        clean = wanted.pop("clean", "no") == "yes"
        some = [r for r in found if all(str(r[k]) == v for k, v in wanted.items())]
        some = [r for r in some if not (clean and r["infrastructure_affected"])]
        body = table(some, metric) if some else "_No runs yet._"
        apart = [f"{a} and {b}" for (a, b), yes in separate(some, metric).items() if yes]
        note = f"\n\nApproaches whose trials do not overlap: {'; '.join(apart) or 'none'}." if some else ""
        return f"{match[1]}\n{body}{note}\n\n{match[4]}"

    return MARK.sub(one, text)


def main() -> None:
    found = rows()
    with (RESULTS / "results.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(found)
    summary = RESULTS / "SUMMARY.md"
    if summary.exists():
        summary.write_text(fill(summary.read_text("utf-8"), found), "utf-8", newline="\n")
    phases = {p: len({r["run"] for r in found if r["phase"] == p}) for p in {r["phase"] for r in found}}
    print(f"{len(found)} rows; runs by phase: {phases}")


if __name__ == "__main__":
    main()
