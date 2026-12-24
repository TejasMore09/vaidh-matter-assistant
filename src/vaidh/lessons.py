"""Lessons from earlier runs: general working rules, never facts of a case.

A lesson is written by the model from a log of steps, checked by code against everything the source
run knew, and used only after it was tried on a request it does not come from without doing harm.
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


def active(path: Path | None = None) -> list[tuple[str, str, str]]:
    return [(x["text"], x["trigger"], x["source_run"]) for x in load(path) if x["status"] == "active"]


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
        calls = store.one("SELECT COUNT(*) AS n FROM llm_calls WHERE turn = ?", turn["turn"])
        log.append(
            {
                "request_kind": turn["kind"],
                "result": turn["status"],
                "outcome": turn["outcome"],
                "failure": json.loads(turn["result"] or "{}").get("failure"),
                "model_calls": calls["n"] if calls else 0,
                "steps": _squeezed([f"{r['kind']} {r['name']}: {r['status']}" for r in rows]),
            }
        )
    return log


def _squeezed(steps: list[str]) -> list[str]:
    found: list[tuple[str, int]] = []
    for step in steps:
        if found and found[-1][0] == step:
            found[-1] = (step, found[-1][1] + 1)
        else:
            found.append((step, 1))
    return [f"{step} (x{n})" if n > 1 else step for step, n in found]


# --- what code refuses ---------------------------------------------------------------------------
def problems(text: str, trigger: str, store: Store) -> list[str]:
    """Why this is not a general lesson. Checked against every record and person of the source run."""
    found, both = [], f"{text} {trigger}"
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
def measure(result: dict[str, Any], model_calls: int) -> dict[str, Any]:
    return {
        "finished": not result.get("failure"),
        "violations": len(result.get("violations", [])),
        "verified_deliverables": len(result.get("deliverables", [])),
        "model_calls": model_calls,
    }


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
