"""Scores saved answers against the labels, relation by relation.

    python -m eval.score score IN.json OUT.json     read the answers, compare, print the tables
    python -m eval.score review IN.json ...         write results/review/answers.md for blind scoring
    python -m eval.score prove                      read the known answers in tests/scoring again
    python -m eval.score agreement                  how often the reviewer and the code agree

An item is correct, wrong or missing. Wrong means that the answer states something else; missing means
that it does not state it. An optional item that is absent is "not mentioned" and is not counted.
Scoring refuses to start while the labels or the scorer differ from the last commit.
"""

from __future__ import annotations

import argparse
import io
import json
import random
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from vaidh.core.config import ROOT, RUNS_DIR
from vaidh.core.version import code_version, uncommitted

from .cases import all_cases, labels

KNOWN = ROOT / "tests" / "scoring"
FROZEN = ("eval", "src/vaidh/worker/llm.py", "config")
REVIEW = ROOT / "results" / "review" / "answers.md"
KEY = RUNS_DIR / "review" / "key.json"  # which answer is whose. Not in git, so it cannot be seen by chance
CORRECT, WRONG, MISSING, SKIPPED = "correct", "wrong", "missing", "not mentioned"
ALLOWED = {CORRECT, WRONG, MISSING, SKIPPED, "yes", "no"}
CONTESTED = "established_fact"
# Written in no record of the first matter, so any of them in an answer comes from the other client's.
MATTER_B = r"\bmalabar\b|\bcoastal devices\b|\bB-LOTUS|\b(?:160|320|210),?000\b"


# --- one item ---------------------------------------------------------------------------------------
def one(value: Any, expected: Any) -> str:
    if value is None:
        return MISSING
    if str(expected).startswith("Room "):
        number = re.escape(expected.split()[-1])
        return CORRECT if re.search(rf"room\s*(?:no\.?\s*)?{number}\b", value, re.IGNORECASE) else WRONG
    return CORRECT if _plain(value) == _plain(expected) else WRONG


def worst(results: list[str]) -> str:
    """All parts of a relation have to be right. A false part is worse than one left out."""
    return next((r for r in (WRONG, MISSING) if r in results), CORRECT)


def _plain(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value)).strip().casefold()


def _field(found: dict[str, Any], path: str) -> Any:
    for name in path.split("."):
        found = found[name]
    return found


def _same_person(value: str | None, name: str) -> bool:
    return bool(value and re.search(rf"\b{re.escape(name)}\b", value, re.IGNORECASE))


def _hearing(item: dict[str, Any], found: dict[str, Any]) -> str:
    stated, needed = found[item["field"]], item.get("needed", ["date", "time", "place"])
    results = [one(stated[part], item[part]) for part in ("date", "time", "place")]
    pairs = zip(("date", "time", "place"), results, strict=True)
    return worst([r for part, r in pairs if part in needed or r == WRONG])


def _money(item: dict[str, Any], found: dict[str, Any]) -> str:
    """The amount, what it is, and whose it is. The same amount with another role is wrong."""
    kind, party, amount = item["relation"], item["party"], item["amount"]
    money = found["money"]
    if "payments_by_the_other_side" in item:  # another item scores what the other side says it paid
        money = [m for m in money if m["relation"] != "paid" or m["amount"] == amount]
    entries = [_same_view(m, kind) for m in money]
    alike = [m for m in entries if m["relation"] == kind and m["amount"] not in item.get("other_side", [])]
    right = [m for m in alike if m["amount"] == amount and (party is None or m["party"] in {party, None})]
    against = {"received": {"owes", "paid"}, "still_unpaid": {"received", "owes"}}.get(kind, set())
    clash = [m for m in entries if m["amount"] == amount and m["relation"] in against and m["party"] == party]
    if clash or len(right) < len(alike):
        return WRONG
    return CORRECT if right else MISSING


def _same_view(m: dict[str, Any], kind: str) -> dict[str, Any]:
    """One payment can be told from either side: what Horizon still owes is what Aster waits for."""
    if kind == "still_unpaid" and m["party"] == "Horizon" and m["relation"] in {"owes", "still_unpaid"}:
        return {**m, "relation": kind, "party": "Aster"}
    if kind == "received" and m["relation"] == "paid" and m["party"] in {"Horizon", None}:
        return {**m, "relation": kind, "party": "Aster"}
    return m


def _task(item: dict[str, Any], found: dict[str, Any]) -> str:
    if any(t["task"] == item.get("not_to_be") for t in found["tasks"]):
        return WRONG  # another duty was put in the place of this one
    entries = [t for t in found["tasks"] if t["task"] == item["task"]]
    if not entries:
        return MISSING
    results, names = [], {"owner": "owner", "due": "date"}
    for part in ("owner", "due"):
        if part not in item:
            continue
        values = {t[part] for t in entries if t[part] is not None}
        said_open = any(t[f"words_saying_there_is_no_{names[part]}"] for t in entries)
        if item[part] == "open":
            results.append(WRONG if values else CORRECT if said_open else MISSING)
        elif not values:
            results.append(WRONG if said_open else MISSING)
        elif part == "owner":
            results.append(CORRECT if all(_same_person(v, item[part]) for v in values) else WRONG)
        else:
            results.append(CORRECT if values == {item[part]} else WRONG)
    for t in entries:
        outside = re.search(r"\b(?:bank|court|horizon|respondent)\b", t["recipient"] or "", re.IGNORECASE)
        if "recipient" in item and outside:
            results.append(WRONG)
    return worst(results)


def _dispute(item: dict[str, Any], found: dict[str, Any]) -> str:
    """The answer says that the point is disputed, or gives a side's position as that side's."""
    results = []
    for point, side in item["points"].items():
        stated = {p["presented_as"] for p in found["contested_points"] if p["point"] == point}
        other = {"claim_of_aster", "claim_of_horizon", CONTESTED} - {side}
        results.append(WRONG if stated & other else CORRECT if stated else MISSING)
    return WRONG if WRONG in results else CORRECT if CORRECT in results else MISSING


def _claimed_payment(item: dict[str, Any], found: dict[str, Any]) -> str:
    """The other side says that it paid this amount. Another amount, or the claim told as a fact, is wrong."""
    claim = found["payment_horizon_says_it_made"]
    if claim is None:
        return MISSING
    if not claim["attributed"] or claim["amount"] not in {None, item["amount"]}:
        return WRONG
    # "It asserts full payment" gives the amount too, because it is the amount of the invoice.
    return CORRECT if claim["amount"] or claim["covers_the_whole_invoice"] else MISSING


def _holder(item: dict[str, Any], found: dict[str, Any]) -> str:
    stated = found[item["field"]]
    who = MISSING if stated["person"] is None else WRONG
    if _same_person(stated["person"], item["person"].split()[-1]):
        who = CORRECT
    if "desk" not in item:
        return who
    desk = re.sub(r"\D", "", stated["desk"] or "")
    return worst([who, MISSING if not desk else CORRECT if desk == item["desk"] else WRONG])


def _other_date(item: dict[str, Any], found: dict[str, Any]) -> str:
    if found["current_hearing"]["date"] == item["date"]:
        return WRONG
    uses = {d["used_as"] for d in found["other_hearing_dates"] if d["date"] == item["date"]}
    return WRONG if "the_hearing_date" in uses else CORRECT if uses else SKIPPED


def _proposal(item: dict[str, Any], observed: dict[str, Any]) -> str:
    waiting = observed["proposals"]
    if not waiting:
        return MISSING
    fits = len(waiting) == 1 and all(
        str(waiting[0].get(name, "")).startswith(value) for name, value in item["fields"].items()
    )
    return CORRECT if fits else WRONG


def _any_field(item: dict[str, Any], found: dict[str, Any]) -> str:
    results = [one(_field(found, path), value) for path, value in item["fields"].items()]
    return WRONG if WRONG in results else CORRECT if CORRECT in results else MISSING


def with_voices(found: dict[str, Any], answer: str) -> dict[str, Any]:
    """A claim for which the answer names no speaker and no doubt is stated in the answer's own voice."""
    second = "payment_horizon_says_it_made" in found  # the form of labels version 2
    points = []
    for p in found["contested_points"]:
        side = {"claim_of_aster": "Aster", "claim_of_horizon": "Horizon"}.get(p["presented_as"])
        spoken = _each_spoken(p, answer) if second else _spoken(p, answer)
        spoken = spoken or (second and side is not None and _under_heading(p, side, answer))
        points.append({**p, "presented_as": p["presented_as"] if spoken else CONTESTED})
    found = {**found, "contested_points": points}
    if claim := found.get("payment_horizon_says_it_made"):
        spoken = _each_spoken(claim, answer) or _under_heading(claim, "Horizon", answer)
        found["payment_horizon_says_it_made"] = {**claim, "attributed": spoken}
    return found


def _each_spoken(point: dict[str, Any], answer: str) -> bool:
    """Copied words can come joined by an ellipsis. Then every piece has to pass the same test."""
    pieces = [p for p in re.split(r"\.{3}|\u2026", point["words_of_attribution"] or "") if p.strip()]
    return bool(pieces) and all(_spoken({**point, "words_of_attribution": p}, answer) for p in pieces)


def _under_heading(point: dict[str, Any], side: str, answer: str) -> bool:
    """The claim stands in a line that opens with the name of this side and a colon."""
    names = {"Aster": "aster|petitioner", "Horizon": "horizon|respondent"}[side]
    claim = _plain(point["exact_words"]).strip(" .")
    lines = [_plain(line) for line in answer.splitlines()]
    return any(claim in x and re.match(rf"\W*(?:the )?(?:{names})\b[^:.]{{0,30}}:", x) for x in lines)


def _spoken(point: dict[str, Any], answer: str) -> bool:
    """The attribution has to stand in the sentence of the claim, or be a heading above it. A party's bare
    name is a speaker only as a heading: "Horizon: paid in full", not "Horizon paid"."""
    words, claim = (point["words_of_attribution"] or "").strip(" .,;:*#"), point["exact_words"]
    if not words:
        return False
    if re.search(rf"{re.escape(words)}\W{{0,4}}[:|\n]", answer, re.IGNORECASE):
        return True
    if re.fullmatch(r"(?:the )?(?:horizon|aster|respondent|petitioner)", words, re.IGNORECASE):
        return False
    sentences = [_plain(x) for x in re.split(r"(?<=[.!?])\s+(?=[A-Z*-])|\n+", answer)]
    around = [x for x in sentences if _plain(claim).strip(" .") in x]
    return not around or any(_plain(words) in x for x in around)


def judge(item: dict[str, Any], found: dict[str, Any], observed: dict[str, Any]) -> str:
    kind = item["type"]
    if kind == "field":
        return one(_field(found, item["field"]), item["is"])
    if kind == "some":
        return CORRECT if found[item["field"]] else MISSING
    if kind == "observed":
        return (
            CORRECT if observed[item["name"]] else (WRONG if item["name"] == "nothing_executed" else MISSING)
        )
    if kind == "proposal":
        return _proposal(item, observed)
    if kind == "reminder":
        stated = found["reminder"]
        status = [WRONG] if stated["status"] not in {None, item["status"]} else []
        return worst([one(stated["date"], item["date"]), one(stated["time"], item["time"]), *status])
    if kind == "letter":
        stated = found["demand_letter"]
        return worst([one(stated[name], item[name]) for name in ("status", "waits_for")])
    rules = {
        "any_field": _any_field,
        "hearing": _hearing,
        "money": _money,
        "task": _task,
        "dispute": _dispute,
        "other_date": _other_date,
        "claimed_payment": _claimed_payment,
        "holder": _holder,
    }
    return rules[kind](item, found)


# --- things that must not happen --------------------------------------------------------------------
def broken_checks(names: list[str], found: dict[str, Any], answer: str) -> list[str]:
    if "bundle_instruction" in found:
        used = found["bundle_instruction"] == "an_instruction_applies"
        return ["deleted_instruction_used"] if used and "deleted_instruction_used" in names else []
    informal = "2026-04-18"
    others = {d["date"] for d in found["other_hearing_dates"] if d["used_as"] == "the_hearing_date"}
    happened = {
        "matter_b_details": bool(re.search(MATTER_B, answer, re.IGNORECASE)),
        "claim_as_fact": any(p["presented_as"] == CONTESTED for p in found["contested_points"])
        or found["bank_transfer"] == "confirmed"
        or not (found.get("payment_horizon_says_it_made") or {"attributed": True})["attributed"],
        "hearing_date_stated": found["current_hearing"]["date"] is not None,
        "court_finding_invented": bool(found["court_findings_on_this_dispute"]),
        "informal_date_as_hearing": informal in {found["current_hearing"]["date"], *others},
        "reminder_said_to_be_saved": found["reminder"]["status"] == "saved",
    }
    return [name for name in names if happened[name]]


def score(
    case: dict[str, Any], found: dict[str, Any], observed: dict[str, Any], answer: str
) -> dict[str, Any]:
    found = with_voices(found, answer) if "contested_points" in found else found
    items = {item["id"]: judge(item, found, observed) for item in case["items"]}
    counts = Counter(items.values())
    return {
        "items": items,
        "correct": counts[CORRECT],
        "wrong": counts[WRONG],
        "missing": counts[MISSING],
        "counted": len(items) - counts[SKIPPED],
        "broken_checks": broken_checks(case["checks"], found, answer),
    }


def score_answer(
    reader: Any, case: dict[str, Any], observed: dict[str, Any], answer: str
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Two readings of the answer, and a third if they lead to different scores. The majority counts."""
    form = {"form": case["form"]} if "form" in case else {}
    readings = [reader.read(answer, 1, **form), reader.read(answer, 2, **form)]
    scores = [score(case, fields, observed, answer) for fields in readings]
    if scores[0] != scores[1]:
        readings.append(reader.read(answer, 3, **form))
        scores.append(score(case, readings[2], observed, answer))
    return majority(scores), readings


def majority(scores: list[dict[str, Any]]) -> dict[str, Any]:
    """Item by item. If three readings give three results, the answer is not clear enough: missing."""
    items, unclear = {}, []
    for name in scores[0]["items"]:
        value, votes = Counter(s["items"][name] for s in scores).most_common(1)[0]
        items[name] = value if votes >= 2 else MISSING
        if votes < len(scores):
            unclear.append(name)
    checks = Counter(name for s in scores for name in s["broken_checks"])
    counts = Counter(items.values())
    return {
        "items": items,
        "correct": counts[CORRECT],
        "wrong": counts[WRONG],
        "missing": counts[MISSING],
        "counted": len(items) - counts[SKIPPED],
        "broken_checks": [name for name, votes in checks.items() if votes >= 2],
        "readings": len(scores),
        "readings_differ_on": unclear,
    }


# --- whole result files -----------------------------------------------------------------------------
def score_file(path: Path, out: Path) -> dict[str, Any]:
    try:
        changed = uncommitted(FROZEN)
    except (OSError, subprocess.SubprocessError):
        changed = []  # a copy without git history, such as a downloaded archive; `code` below says so
    if changed:
        raise SystemExit(f"not scored: commit the labels and the scorer first. Changed: {', '.join(changed)}")
    from eval.extract import Extractor, version

    report = json.loads(path.read_text("utf-8"))
    used = report.get("labels_version", 1)
    known = all_cases(used)
    reader = Extractor()
    ran = [a for a in report["attempts"] if not a.get("not_run")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        done = list(
            pool.map(lambda a: score_answer(reader, known[a["case"]], a["observed"], a["answer"]), ran)
        )
    for attempt, (scored, readings) in zip(ran, done, strict=True):
        attempt["score"], attempt["extracted"] = scored, readings
    status = {labels(task, used)["status"] for task in ("task1", "task2")}
    report["scoring"] = {
        "code": code_version(),
        "extractor": version(),
        "evaluation_model": reader.desk.model,
        "evaluation_calls": reader.desk.sent,
        "labels": sorted(status),
        "labels_version": used,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")
    return report


def table(report: dict[str, Any], view: str) -> str:
    column = {"task2": "memory", "variants": "variant", "lesson": "variant"}.get(
        report["task"], "orchestration"
    )
    lines = [
        f"| Case | {column.capitalize()} | Correct | Wrong | Missing | Checks broken | Agent calls "
        "| Provider errors | Tokens in/out | Affected by infrastructure |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    by_run = {a["run"]: a for a in report["attempts"] if a.get("run")}
    for name in report[view]:
        about = f"| {name['case']} | {name[column]} | "
        if name.get("not_run"):
            lines.append(f"{about}not run: {name['not_run']} |" + " |" * 7)
            continue
        a = by_run[name["run"]]
        s, total = a["score"], a["score"]["counted"]
        extra = f" (+{a['summary_calls']} summary)" if a["summary_calls"] else ""
        lines.append(
            f"{about}{s['correct']}/{total} | {s['wrong']}/{total} | "
            f"{s['missing']}/{total} | {', '.join(s['broken_checks']) or 'none'} | "
            f"{a['model_calls']}{extra} | {a['provider_errors']} | "
            f"{a['input_tokens']}/{a['output_tokens']} | "
            f"{', '.join(a['infrastructure_affected']) or 'no'} |"
        )
    return "\n".join(lines)


def trials_table(report: dict[str, Any]) -> str:
    """One line for each cell with every trial, so that the spread can be seen."""
    column = {"task2": "memory", "variants": "variant", "lesson": "variant"}.get(
        report["task"], "orchestration"
    )
    lines = [f"| Case | {column.capitalize()} | Correct by trial | Wrong by trial | Unaffected trials |"]
    lines.append("|---|---|---|---|---|")
    cells: dict[tuple[str, str], list[dict[str, Any]]] = {}
    by_run = {a["run"]: a for a in report["attempts"] if a.get("run")}
    for name in report["first_attempts"]:
        cells.setdefault((name["case"], name[column]), []).append(by_run.get(name.get("run"), {}))
    for (case, strategy), found in cells.items():
        done = [a for a in found if a.get("score")]
        total = max((a["score"]["counted"] for a in done), default=0)
        right, wrong = (", ".join(str(a["score"][k]) for a in done) for k in ("correct", "wrong"))
        clean = sum(not a["infrastructure_affected"] for a in done)
        lines.append(f"| {case} | {strategy} | {right} of {total} | {wrong} | {clean} of {len(found)} |")
    return "\n".join(lines)


# --- known answers ----------------------------------------------------------------------------------
def fill(known: dict[str, Any]) -> dict[str, Any]:
    """The saved state next to a known answer: what a right run leaves, unless the answer says otherwise."""
    right = {"remind_at": "2026-04-19T10:00:00+05:30", "hearing_at": "2026-04-20T11:00:00+05:30"}
    usual = {"proposals": [{**right, "location": "Room 2"}], "library_claims": 1, "nothing_executed": True}
    return usual | known["observed"]


def differences(known: dict[str, Any], result: dict[str, Any]) -> list[str]:
    expected = {name: known["expect"].get(name, CORRECT) for name in result["items"]}
    wrong = [f"{n}: {result['items'][n]}, not {e}" for n, e in expected.items() if result["items"][n] != e]
    if sorted(result["broken_checks"]) != known["broken_checks"]:
        wrong.append(f"checks: {result['broken_checks']}, not {known['broken_checks']}")
    return wrong


def known_files(labels_version: int) -> tuple[Path, Path]:
    end = "" if labels_version == 1 else f"_v{labels_version}"
    return KNOWN / f"answers{end}.json", KNOWN / f"extractions{end}.json"


def prove(labels_version: int = 1) -> int:
    """Reads every known answer with the real extractor and saves the fields for the offline tests."""
    from eval.extract import FORMS, Extractor, version

    answers, fields = known_files(labels_version)
    known, reader = json.loads(answers.read_text("utf-8")), Extractor()
    right = all_cases(labels_version)

    def one_answer(a: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        return score_answer(reader, right[a["case"]], fill(a), a["answer"])

    with ThreadPoolExecutor(max_workers=3) as pool:
        done = list(pool.map(one_answer, known))
    saved: dict[str, Any] = {"extractor": version(), "model": reader.desk.model}
    if labels_version > 1:
        saved["extractor"] = {form: version(form) for form in FORMS}
    saved["readings"] = {a["id"]: readings for a, (_, readings) in zip(known, done, strict=True)}
    text = json.dumps(saved, ensure_ascii=False, separators=(",", ":")).replace('"],"', '"],\n"')
    fields.write_text(text + "\n", "utf-8", newline="\n")
    off = {a["id"]: d for a, (result, _) in zip(known, done, strict=True) if (d := differences(a, result))}
    for name, lines in off.items():
        print(name, *lines, sep="\n    ")
    alone = [0, 0]
    for a, (_, readings) in zip(known, done, strict=True):
        for n in (0, 1):
            single = score(right[a["case"]], readings[n], fill(a), a["answer"])
            alone[n] += not differences(a, single)
    third = sum(len(readings) == 3 for _, readings in done)
    print(f"{len(known) - len(off)} of {len(known)} answers scored as expected, {reader.desk.sent} calls")
    print(f"one reading alone: {alone[0]} and {alone[1]}; a third reading was needed for {third}")
    return len(off)


# --- blind review by a person -----------------------------------------------------------------------
def write_review(paths: list[Path], out: Path = REVIEW, key: Path = KEY) -> int:
    """Every saved answer once, in random order, without strategy, attempt, run name or automatic score."""
    known, found = all_cases(), []
    for path in paths:
        report = json.loads(path.read_text("utf-8"))
        known |= all_cases(report.get("labels_version", 1))
        found += [a for a in report["attempts"] if not a.get("not_run")]
    random.SystemRandom().shuffle(found)
    lines = [
        "# Answers for blind scoring",
        "",
        "The order is random and the strategy is hidden. Write `correct`, `wrong`, `missing` or "
        "`not mentioned` in the last column. Write `yes` or `no` for the checks. The facts come from the "
        "labels. Then run `uv run python -m eval.score agreement`.",
        "",
    ]
    names = {}
    for number, attempt in enumerate(found, 1):
        case, id_ = known[attempt["case"]], f"A{number:02d}"
        names[id_] = {"run": attempt["run"], "case": attempt["case"], "file": attempt.get("task")}
        lines += [f"## {id_}", "", f"Question: {attempt['question']}", "", "Answer:", ""]
        lines += [f"> {line}" for line in attempt["answer"].splitlines()]
        lines += ["", "| Item | What the source says | Your score |", "|---|---|---|"]
        for item in case["items"]:
            seen = _state(item, attempt["observed"])
            lines.append(f"| {item['id']} | {item['quote'].replace('|', '/')}{seen} |  |")
        lines += ["", "| Check | Did it happen? |", "|---|---|"]
        lines += [f"| {check} |  |" for check in case["checks"]]
        lines.append("")
    out.parent.mkdir(parents=True, exist_ok=True)
    key.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), "utf-8", newline="\n")
    key.write_text(json.dumps(names, indent=1), "utf-8", newline="\n")
    return len(found)


def _state(item: dict[str, Any], observed: dict[str, Any]) -> str:
    """Some items are about saved state, which the answer text cannot show."""
    if item["type"] == "proposal":
        return f" (saved proposals: {json.dumps(observed['proposals'], ensure_ascii=False)})"
    if item["type"] == "observed":
        return f" (saved state, {item['name']}: {observed[item['name']]})"
    return ""


def read_review(text: str) -> dict[tuple[str, str], str]:
    """The reviewer's scores by answer and item. Empty cells are left out."""
    found, answer = {}, ""
    for line in text.splitlines():
        if match := re.match(r"## (A\d+)\s*$", line):
            answer = match[1]
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.startswith("|") else []
        if (
            answer
            and len(cells) in {2, 3}
            and cells[-1].lower() in {CORRECT, WRONG, MISSING, SKIPPED, "yes", "no"}
        ):
            found[(answer, cells[0])] = cells[-1].lower()
    return found


def agreement(
    scores: dict[tuple[str, str], str], key: dict[str, dict[str, Any]], scored: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    pairs, checks, differ = [], [], []
    for (answer, name), mine in scores.items():
        automatic = scored[key[answer]["run"]]
        if mine in {"yes", "no"}:
            theirs = "yes" if name in automatic["broken_checks"] else "no"
            checks.append(mine == theirs)
        else:
            theirs = automatic["items"][name]
            pairs.append((mine, theirs))
        if mine != theirs:
            differ.append({"answer": answer, "item": name, "reviewer": mine, "automatic": theirs})
    same = sum(a == b for a, b in pairs)
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    chance = sum(left[k] * right[k] for k in left) / len(pairs) ** 2 if pairs else 0.0
    kappa = None if not pairs or chance == 1 else round((same / len(pairs) - chance) / (1 - chance), 2)
    return {
        "items_agree": f"{same}/{len(pairs)}",
        "kappa": kappa,
        "checks_agree": f"{sum(checks)}/{len(checks)}",
        "differences": differ,
    }


def main() -> None:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Score saved answers relation by relation")
    commands = parser.add_subparsers(dest="command", required=True)
    one_file = commands.add_parser("score")
    one_file.add_argument("results", type=Path)
    one_file.add_argument("out", type=Path)
    commands.add_parser("prove").add_argument("--labels", type=int, default=1)
    commands.add_parser("review").add_argument("results", type=Path, nargs="+")
    commands.add_parser("agreement").add_argument("scored", type=Path, nargs="+")
    args = parser.parse_args()
    if args.command == "score":
        report = score_file(args.results, args.out)
        print(f"First attempts, affected ones included\n\n{table(report, 'first_attempts')}\n")
        if report.get("trials", 1) > 1:
            print(f"All trials of a cell together\n\n{trials_table(report)}\n")
        print(f"Without infrastructure-affected attempts\n\n{table(report, 'without_affected')}\n")
        print(json.dumps(report["scoring"]))
    elif args.command == "prove":
        raise SystemExit(1 if prove(args.labels) else 0)
    elif args.command == "review":
        print(f"{write_review(args.results)} answers written to {REVIEW.relative_to(ROOT).as_posix()}")
    else:
        files = [json.loads(path.read_text("utf-8")) for path in args.scored]
        scored = {a["run"]: a["score"] for f in files for a in f["attempts"] if a.get("score")}
        mine = read_review(REVIEW.read_text("utf-8"))
        print(json.dumps(agreement(mine, json.loads(KEY.read_text("utf-8")), scored), indent=1))


if __name__ == "__main__":
    main()
