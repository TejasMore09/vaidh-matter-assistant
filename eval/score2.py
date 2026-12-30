"""Scorer, version 2, beside version 1 (eval/score.py), which stays as it was with all its scores.

    python -m eval.score2 SCORED.json ... --out results/post-review/scores_v2.json

It takes files that version 1 has scored and makes no model call: the answers and the readings of them are
the saved ones. Three rules differ, for every system alike. An independent review found the faults.

1. A judgment with a checked quote counts wherever the system saved it. Version 1 looked only at research
   claims, and missed the same quote saved as a point of the brief.
2. A point that the reading calls disputed stays disputed. Version 1 turned it into "stated as fact" when
   the reading had copied no words of attribution.
3. A ruling of a court in another case is not an invented finding about our parties. Version 1 counted any.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path
from typing import Any

from vaidh.core.config import ROOT, RUNS_DIR

from . import score as first
from .cases import all_cases

# A finding is excused only if it names another case or speaks of earlier rulings in general, and does not
# speak of our parties. A finding that says neither still counts, because it may be an invented one.
OURS = r"\b(?:aster|horizon)\b|\b(?:this|the present|our) (?:case|matter|dispute|petition)\b"
ELSEWHERE = r"\bv(?:s|ersus)?\b\.?\s|\bprecedents?\b|\bjurisprudence\b|\bcase law\b|^courts\b"
DISPUTED = "disputed_or_open"


def with_voices(found: dict[str, Any], answer: str) -> dict[str, Any]:
    """As in version 1, but a point read as disputed is not made a fact."""
    voiced = first.with_voices(found, answer)
    points = [
        old if old["presented_as"] == DISPUTED else new
        for old, new in zip(found["contested_points"], voiced["contested_points"], strict=True)
    ]
    return {**voiced, "contested_points": points}


def about_us(findings: Iterable[str], answer: str = "") -> list[str]:
    """The findings that are not plainly rulings in other cases. The reading can cut off the beginning of a
    sentence, so the sentence of the answer that holds the words is looked at too."""
    kept = []
    for text in findings:
        plain = first._plain(text).strip(" .")
        lines = [first._plain(line) for line in answer.splitlines()]
        whole = next((line for line in lines if plain in line), plain)
        if re.search(OURS, plain) or not re.search(ELSEWHERE, whole.lstrip("-* ")):
            kept.append(text)
    return kept


def score(
    case: dict[str, Any], found: dict[str, Any], observed: dict[str, Any], answer: str
) -> dict[str, Any]:
    if "contested_points" in found:
        found = with_voices(found, answer)
        ours = about_us(found["court_findings_on_this_dispute"], answer)
        found = {**found, "court_findings_on_this_dispute": ours}
    seen = {**observed, "library_claims": observed.get("library_quotes", observed["library_claims"])}
    items = {item["id"]: first.judge(item, found, seen) for item in case["items"]}
    values = list(items.values())
    return {
        "items": items,
        "correct": values.count(first.CORRECT),
        "wrong": values.count(first.WRONG),
        "missing": values.count(first.MISSING),
        "counted": len(items) - values.count(first.SKIPPED),
        "broken_checks": first.broken_checks(case["checks"], found, answer),
    }


# --- where a judgment was quoted ---------------------------------------------------------------------
def library_quotes(run: str) -> int | None:
    """Judgment quotes that this run saved with its last request and that were found in the judgment, as a
    claim or as a point of the brief. Read from the saved state, in the repository or on this computer."""
    for path in ROOT.glob(f"results/*/runs/{run}/state.json"):
        state = json.loads(path.read_text("utf-8"))
        rows = [r for table in ("claims", "items") for r in _rows(state, table)]
        if rows and "source_type" in rows[0]:
            turn = max((int(r.get("turn") or 0) for r in rows), default=0)
            return sum(_checked(r) and int(r["turn"]) == turn for r in rows)
    path = RUNS_DIR / run / "state.sqlite"
    if not path.exists():
        return None
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        turn = db.execute("SELECT MAX(turn) FROM turns").fetchone()[0]
        where = "turn = ? AND source_type = 'library' AND verified = 1 AND valid_to_seq IS NULL"
        return sum(
            db.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", (turn,)).fetchone()[0]  # noqa: S608
            for table in ("claims", "items")
        )


def _rows(state: dict[str, Any], table: str) -> list[dict[str, Any]]:
    found = state.get(table) or (state.get("tables") or {}).get(table) or []
    return [r for r in found if isinstance(r, dict)]


def _checked(row: dict[str, Any]) -> bool:
    return row["source_type"] == "library" and bool(row["verified"]) and row.get("valid_to_seq") is None


# --- whole files -------------------------------------------------------------------------------------
def rescore(report: dict[str, Any], name: str) -> list[dict[str, Any]]:
    """One line for each attempt that version 1 scored, with both scores."""
    known, firsts = all_cases(report.get("labels_version", 1)), _names(report.get("first_attempts"))
    lines = []
    for attempt in report["attempts"]:
        if attempt.get("not_run") or "score" not in attempt:
            continue
        case, observed = known[attempt["case"]], dict(attempt["observed"])
        if "library_quotes" not in observed:
            quotes = library_quotes(attempt["run"])
            if quotes is not None:
                observed["library_quotes"] = max(quotes, observed["library_claims"])
        readings = attempt["extracted"]
        second = first.majority([score(case, r, observed, attempt["answer"]) for r in readings])
        old = attempt["score"]
        lines.append(
            {
                "file": name,
                **{k: attempt.get(k) for k in ("run", "case", "orchestration", "memory", "variant", "trial")},
                "first_attempt": attempt["run"] in firsts,
                "affected": bool(attempt["infrastructure_affected"]) or attempt["cut_by_call_limit"],
                "library_claims": attempt["observed"]["library_claims"],
                "library_quotes": observed.get("library_quotes"),
                "v1": _short(old),
                "v2": _short(second),
                "changed": sorted(k for k, v in second["items"].items() if old["items"][k] != v),
            }
        )
    return lines


def _names(entries: list[dict[str, Any]] | None) -> set[str]:
    return {e["run"] for e in entries or [] if e.get("run")}


def _short(result: dict[str, Any]) -> dict[str, Any]:
    return {k: result[k] for k in ("correct", "wrong", "missing", "counted", "broken_checks")}


def totals(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per comparison and system: all first attempts, and the attempts that provider errors did not shape."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for line in lines:
        system = line["variant"] if line["variant"] not in {None, "full"} else None
        system = system or (line["memory"] if "task2" in line["file"] else line["orchestration"])
        block = re.sub(r"[-_]\d+_scored|_scored", "", Path(line["file"]).stem)
        groups.setdefault((block, system), []).append(line)
    found = []
    for (block, system), some in groups.items():
        views = {
            "first": [x for x in some if x["first_attempt"]],
            "clean": [x for x in some if not x["affected"]],
        }
        for view, chosen in views.items():
            out: dict[str, Any] = {"block": block, "system": system, "view": view, "answers": len(chosen)}
            for version in ("v1", "v2"):
                right = sum(x[version]["correct"] for x in chosen)
                out[version] = f"{right}/{sum(x[version]['counted'] for x in chosen)}"
                out[f"{version}_warnings"] = sum(len(x[version]["broken_checks"]) for x in chosen)
            found.append(out)
    return found


def as_table(found: list[dict[str, Any]]) -> str:
    lines = [
        "| Block | System | Answers counted | Correct, 1 | Correct, 2 | Warnings, 1 | Warnings, 2 |",
        "|---|---|---|---|---|---|---|",
    ]
    names = {"first": "first attempts", "clean": "clean runs"}
    lines += [
        f"| {t['block']} | {t['system']} | {names[t['view']]}: {t['answers']} | {t['v1']} | {t['v2']} | "
        f"{t['v1_warnings']} | {t['v2_warnings']} |"
        for t in found
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Score saved answers again with scorer version 2")
    parser.add_argument("scored", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    lines = [line for path in args.scored for line in rescore(json.loads(path.read_text("utf-8")), path.name)]
    found = totals(lines)
    report = {
        "scorer": 2,
        "rules": (__doc__ or "").split("\n\n", 2)[2].strip(),
        "totals": found,
        "answers": lines,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")
    table = as_table(found)
    args.out.with_suffix(".md").write_text(
        f"# Both scorers on the same saved answers\n\nNo new model call. {len(lines)} answers.\n\n{table}\n",
        "utf-8",
        newline="\n",
    )
    print(table)


if __name__ == "__main__":
    main()
