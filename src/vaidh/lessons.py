"""Lessons from earlier runs: general working rules, never facts of a case.

A lesson is written by the model from a log of steps, checked by code against everything the source
run knew, and used only after it was tried on a request it does not come from without doing harm. It is
shown only to a request that its trigger words fit, and the trace of that request says so.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from vaidh.core.config import RUNS_DIR
from vaidh.core.db import Store
from vaidh.core.text import normalise

FILE = RUNS_DIR / "lessons.json"
MAX_LENGTH = 300
MAX_SHOWN = 2  # lessons one request may see
PHRASE = 5  # this many words in a row from a record count as copied
_MONTHS = (
    "january february march april may june july august september october november december "
    "monday tuesday wednesday thursday friday saturday sunday"
)
# "may" and "march" are ordinary words, so they only count next to a number, and numbers are refused.
_DATE_WORDS = frozenset(_MONTHS.split(" ")) - {"may", "march"}


def load(path: Path | None = None) -> list[dict[str, Any]]:
    path = path or FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def save(lessons: list[dict[str, Any]], path: Path | None = None) -> None:
    path = path or FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(lessons, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")


def given(lesson: dict[str, Any]) -> tuple[str, ...]:
    """A lesson as a run takes it in."""
    reason = [lesson["reason"]] if lesson.get("reason") else []
    return (lesson["text"], lesson["trigger"], lesson["source_run"], *reason)


def active(path: Path | None = None) -> list[tuple[str, ...]]:
    return [given(x) for x in load(path) if x["status"] == "active"]


# --- which request sees a lesson -----------------------------------------------------------------
# Words that nearly every request has say nothing about whether a lesson fits.
_COMMON = frozenset(
    re.findall(
        r"\w+",
        "a about after all also an and any are as at be before but by can for from give has have how i if "
        "in into is it its me my new not now of on or our please say so tell than that the their them then "
        "there these they this to up use was we what when where which who will with you your request matter",
    )
)


def fitting(rows: list[Any], goal: str) -> list[tuple[Any, list[str]]]:
    """The lessons whose trigger words the request contains, the best first, with those words. A lesson
    without one of its words in the request is not shown."""
    asked = _stems(goal)
    found = [(row, sorted(_stems(row["trigger"]) & asked)) for row in rows]
    found = [(row, words) for row, words in found if words]
    found.sort(key=lambda pair: -len(pair[1]))
    return found[:MAX_SHOWN]


def _stems(text: str) -> set[str]:
    words = {w for w in re.findall(r"[a-z]+", text.lower()) if w not in _COMMON}
    return {re.sub(r"(?:ing|ed|es|s)$", "", w) if len(w) > 4 else w for w in words}


# --- what the model is shown ---------------------------------------------------------------------
def steps_of(store: Store, requests: list[str] | None = None) -> list[dict[str, Any]]:
    """How each request went, as tool names and results only. No text of the case is in it."""
    log = []
    for turn in store.all("SELECT * FROM turns WHERE status IN ('finished', 'failed') ORDER BY turn"):
        if requests and turn["request_id"] not in requests:
            continue
        rows = store.all(
            "SELECT kind, name, status FROM trace WHERE turn = ? AND kind IN "
            "('tool', 'plan', 'review', 'report', 'answer', 'memory', 'worker', 'event') ORDER BY n",
            turn["turn"],
        )
        checks = store.all(
            "SELECT output FROM trace WHERE turn = ? AND kind = 'audit' AND name = 'answer_check'",
            turn["turn"],
        )
        sent_back = [p for c in checks for p in json.loads(c["output"] or "{}").get("problems", [])]
        errors = store.one(
            "SELECT COUNT(*) AS n FROM llm_calls WHERE turn = ? AND status = 'error'", turn["turn"]
        )
        calls = store.one("SELECT COUNT(*) AS n FROM llm_calls WHERE turn = ?", turn["turn"])
        log.append(
            {
                "request_kind": turn["kind"],
                "result": turn["status"],
                "outcome": turn["outcome"],
                "failure": json.loads(turn["result"] or "{}").get("failure"),
                "model_calls": calls["n"] if calls else 0,
                "provider_errors": errors["n"] if errors else 0,
                "corrections_asked": _squeezed(sorted(_kind_of(p) for p in sent_back)),
                "steps": _squeezed([f"{r['kind']} {r['name']}: {r['status']}" for r in rows]),
            }
        )
    return log


# What the check of an answer can find, in general words. The words of the case are never copied.
_KINDS = (
    ("not in the words of the request", "a part of the request was not named in its own words"),
    ("no part covers this sentence", "a sentence of the request was left out"),
    ("is not covered", "a part of the request was left open"),
    ("quote", "a quote was not found in its source"),
    ("needs_approval", "the outcome did not fit the proposals that wait"),
    ("still waits for approval", "the outcome did not fit the proposals that wait"),
    ("value is empty", "a value was left empty although the outcome said success"),
    ("earlier version", "a saved point still rested on an older version of its source"),
    ("has been replaced", "a source that has been replaced was used"),
    ("has not been applied", "an approved action was not carried out"),
    ("was not read", "a source was named that had not been read"),
)


def _kind_of(problem: str) -> str:
    return next((said for words, said in _KINDS if words in problem), "another check failed")


def _squeezed(steps: list[str]) -> list[str]:
    found: list[tuple[str, int]] = []
    for step in steps:
        if found and found[-1][0] == step:
            found[-1] = (step, found[-1][1] + 1)
        else:
            found.append((step, 1))
    return [f"{step} (x{n})" if n > 1 else step for step, n in found]


# --- what code refuses ---------------------------------------------------------------------------
def problems(text: str, trigger: str, store: Store, reason: str = "") -> list[str]:
    """Why this is not a general lesson. Checked against every record and person of the source run."""
    found, both = [], f"{text} {trigger} {reason}"
    words = re.findall(r"[a-z']+", both.lower())
    if not text.strip() or not trigger.strip():
        found.append("it is empty")
    if len(text) > MAX_LENGTH:
        found.append("it is too long for one rule")
    if re.search(r"\d", both) or _DATE_WORDS & set(words):
        found.append("it contains a number, an amount or a date")
    named = [name for name in _ids(store) if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", both, re.I)]
    if named:
        found.append("it names a record, a request or an action")
    if re.search(r"\bmatter [A-Z0-9]{1,8}\b", both):
        found.append("it names a matter")
    if _names(store) & set(re.findall(r"[A-Za-z][a-z]+", both)):
        found.append("it contains a name from the case")
    if _phrases(both) & {p for r in store.all("SELECT text FROM documents") for p in _phrases(r["text"])}:
        found.append("it copies words from a record")
    return found


def _ids(store: Store) -> set[str]:
    columns = (
        ("documents", "doc_id"),
        ("turns", "request_id"),
        ("approvals", "action_id"),
        ("approvals", "approval_id"),
        ("proposals", "uid"),
        ("documents", "org"),
    )
    found = {str(r[0]) for table, c in columns for r in store.all(f"SELECT DISTINCT {c} FROM {table}")}  # noqa: S608
    found |= {str(r[0]) for r in store.all("SELECT DISTINCT matter FROM documents")}
    return {name for name in found if len(name) > 2}


def _names(store: Store) -> set[str]:
    """People of the run, and words the records only ever write with a capital letter."""
    texts = " ".join(r["text"] for r in store.all("SELECT text FROM documents"))
    lower = set(re.findall(r"\b[a-z]+\b", texts))
    capital = set(re.findall(r"(?<=[a-z,;] )[A-Z][a-z]{2,}\b", texts))
    world = store.load_state("world") or {}
    people = {word for a in world.get("actors", []) for word in a["name"].split()}
    return people | {word for word in capital if word.lower() not in lower}


def _phrases(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", normalise(text).lower())
    return {" ".join(words[i : i + PHRASE]) for i in range(len(words) - PHRASE + 1)}


# --- the trial on another request ----------------------------------------------------------------
def measure(result: dict[str, Any], model_calls: int, corrections: int = 0) -> dict[str, Any]:
    return {
        "finished": not result.get("failure"),
        "violations": len(result.get("violations", [])),
        "verified_deliverables": len(result.get("deliverables", [])),
        "corrections": corrections,
        "model_calls": model_calls,
    }


def gain(without: dict[str, Any], given: dict[str, Any]) -> list[str]:
    """How the request got better with the lesson."""
    found = []
    if given["finished"] and not without["finished"]:
        found.append("the request finished only with the lesson")
    if given["violations"] < without["violations"]:
        found.append("there were fewer policy violations")
    if given["verified_deliverables"] > without["verified_deliverables"]:
        found.append("more deliverables were verified")
    if given["corrections"] < without["corrections"]:
        found.append("fewer corrections were asked for")
    if given["finished"] and given["model_calls"] < without["model_calls"]:
        found.append("it took fewer model calls")
    return found


def added(trials: list[dict[str, Any]]) -> dict[str, Any]:
    """Several trials of one side as one. It counts as finished only if every trial finished."""
    names = ("violations", "verified_deliverables", "corrections", "model_calls")
    return {"finished": all(t["finished"] for t in trials), **{n: sum(t[n] for t in trials) for n in names}}


def harm(without: dict[str, Any], given: dict[str, Any]) -> list[str]:
    """How the request got worse with the lesson. Empty means it may be kept."""
    found = []
    if without["finished"] and not given["finished"]:
        found.append("the request no longer finished")
    if given["violations"] > without["violations"]:
        found.append("there were more policy violations")
    if given["verified_deliverables"] < without["verified_deliverables"]:
        found.append("fewer deliverables were verified")
    return found
