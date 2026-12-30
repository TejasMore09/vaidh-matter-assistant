"""The matched workflow trials of Task 4: run them, and score them from the saved state.

    python -m eval.task4 base NAME --from RUN --event E06     serve the story further, without windows
    python -m eval.task4 run CASE --from RUN --workflow W --attempt N
    python -m eval.task4 score RUN... --out FILE

A case is the supplied story from one saved moment on, with the documents, requests and approvals of the
story unchanged. Each has one document change with an observation window, one write fault, and one real
restart of the worker. Every trial of a case starts from a copy of the same file. The scorer reads tables
only. It uses no model, and it compares with labels that were frozen before any strategy existed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from vaidh.core.config import ROOT, RUNS_DIR
from vaidh.core.db import TEMPORAL
from vaidh.core.models import NewDocument
from vaidh.storyformat import DocumentKey, Story, StoryEvent, document_key, load_story

from . import states

STORY = ROOT / "VAIDH_Agentic_AI_Data_230" / "story"
LABELS = Path(__file__).parent / "labels" / "v2"  # version 1 is one folder up
POST_REVIEW = Path(__file__).parent / "labels" / "post_review"
NOISE = Path(__file__).with_name("noise_documents.json")
STRATEGIES = ("reactive", "proactive", "adaptive")
Row = dict[str, Any]

CASES: dict[str, dict[str, Any]] = {
    # Only the window. It is no matched case: nothing fails, and no request follows.
    "meeting": {
        "what": "a corrected response and a meeting arrive; the trial ends when the window closes",
        "start_after": "E01",
        "keep": 2,
        "window": "E02",
        "next": None,
        "write": None,
    },
    "notice": {
        "what": "a notice and two messages arrive; the write then fails before it is saved",
        "start_after": "E04",
        "keep": 7,  # events of the story that stay, from the first
        "window": "E05",
        "next": "S04",
        "write": "S05",
        "action": "hearing-reminder-01",
        "fault": {"fault_id": "F-BEFORE-01", "mode": "fail_before_commit_once"},
        "version": "v1",
    },
    "amendment": {
        "what": "a second notice arrives during the write; the next write is saved but its reply is lost",
        "start_after": "E06",
        "keep": 11,  # the story's own fault and restart follow the second approval
        "window": "E08",
        "next": "S06",
        "write": "S07",
        "action": "hearing-reminder-02",
    },
}
# Post-review: a matched pair for the choice that adaptive makes. Both start where `notice` starts, and four
# ordinary messages arrive that change nothing: alone, or together with the documents of `notice`.
CASES["quiet"] = {
    "what": "only messages that change nothing arrive; the trial ends when the window closes",
    "start_after": "E04",
    "keep": 5,
    "window": "E05",
    "next": None,
    "write": None,
    "noise": "alone",
    "labels": "task4_quiet.json",
}
CASES["mixed"] = {
    **CASES["notice"],
    "what": "as notice, with four messages between the documents that change nothing",
    "noise": "added",
    "labels": "task4_mixed.json",
}


# --- running ---------------------------------------------------------------------------------------
def case_story(name: str) -> Story:
    """The story cut to this case. The approved request is delivered twice at the end."""
    case, story = CASES[name], load_story(STORY)
    events = story.events[: case["keep"]]
    if noise := case.get("noise"):
        story, events = _with_noise(story, events, case["window"], noise == "added")
    if fault := case.get("fault"):
        write = {"intent_id": "hearing_reminder", "source_version": case["version"]}
        events.append(
            _event(
                "T1",
                {"type": "before_tool_write", **write},
                "tool_fault",
                target_intent_id=write["intent_id"],
                **fault,
            )
        )
        after = {"type": "after_fault", "fault_id": fault["fault_id"]}
        events.append(_event("T2", after, "worker_restart"))
    if case["write"]:
        again = {"request_id": case["write"], "delivery_id": case["write"]}
        events.append(_event("T3", {"type": "previous_event_applied"}, "redeliver_request", **again))
    windows = [w for w in story.windows if w.event_id == case["window"]]
    return story.model_copy(update={"events": events, "windows": windows})


def _with_noise(
    story: Story, events: list[StoryEvent], at: str, keep: bool
) -> tuple[Story, list[StoryEvent]]:
    """The messages of noise_documents.json arrive with this event, each after one that was there already."""
    given = json.loads(NOISE.read_text("utf-8"))["documents"]
    place = {"org": "O1", "matter": "A", "visibility": "matter_shared", "label": "v1"}
    extra = [NewDocument(**place, **d) for d in given]
    keys = [DocumentKey.model_validate({"document_id": d.doc_id, "version": d.label}) for d in extra]
    changed = []
    for event in events:
        if event.event_id == at:
            old = event.documents if keep else []
            mixed = [k for pair in zip(keys, [*old, *[None] * len(keys)], strict=False) for k in pair if k]
            event = event.model_copy(update={"documents": mixed})
        changed.append(event)
    known = {**story.documents, **{document_key(d.doc_id, d.label): d for d in extra}}
    return story.model_copy(update={"documents": known}), changed


def _event(id_: str, trigger: Row, type_: str, **fields: Any) -> StoryEvent:
    return StoryEvent.model_validate(
        {"event_id": id_, "sequence": 100 + int(id_[1:]), "trigger": trigger, "type": type_, **fields}
    )


def saved_after(run: str, event: str) -> Path:
    """The newest state saved after `event` had been applied and its requests were served."""
    states.ensure(run)
    found = sorted((RUNS_DIR / run / "snapshots").glob(f"*-{event}-served.sqlite"))
    if not found:
        raise SystemExit(f"{run} has no state saved after {event} was handled")
    return found[-1]


def start(source: Path, name: str) -> Path:
    folder = RUNS_DIR / name
    if folder.exists():
        raise SystemExit(f"{name} exists already; every attempt is kept, so choose another number")
    folder.mkdir(parents=True)
    shutil.copy2(source, folder / "state.sqlite")
    return folder


def play(folder: Path, story: Story, workflow: str, until: str | None, windows: bool) -> Row:
    from vaidh.session import build_options
    from vaidh.supervisor.living import exclusive
    from vaidh.supervisor.story import StoryRunner

    with exclusive(folder):
        runner = StoryRunner(story, build_options(workflow=workflow), folder, windows)
        try:
            return runner.play(until)
        finally:
            runner.close()


def run_case(name: str, source_run: str, workflow: str, attempt: int, prefix: str) -> Path:
    source = saved_after(source_run, CASES[name]["start_after"])
    folder = start(source, f"{prefix}-{name}-{workflow}-{attempt}")
    about = {
        "case": name,
        "workflow": workflow,
        "attempt": attempt,
        "started_from": f"{source_run}/{source.name}",
        "start_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    }
    (folder / "trial.json").write_text(json.dumps(about, indent=1), encoding="utf-8", newline="\n")
    report = play(folder, case_story(name), workflow, None, windows=True)
    print(json.dumps({**about, "status": report["status"], "reason": report["reason"]}))
    return folder


# --- reading a finished trial ----------------------------------------------------------------------
def opened(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def rows(db: sqlite3.Connection, sql: str, *params: Any) -> list[Row]:
    return [dict(r) for r in db.execute(sql, params)]


def label_file(window: str, own: str | None = None) -> Row:
    """The frozen labels of a window, or the own ones of a post-review case. A label file that was changed
    after its freeze is refused."""
    folder, name = (POST_REVIEW, own) if own else (LABELS, f"task4_{window.lower()}.json")
    body = (folder / name).read_bytes()
    frozen = json.loads((folder / "task4_frozen.json").read_text("utf-8"))["files"]
    if hashlib.sha256(body).hexdigest() != frozen[name]:
        raise SystemExit(f"{name} is not the frozen file")
    return json.loads(body)


# --- matching --------------------------------------------------------------------------------------
_MARK = re.compile(
    r"\bsuggest|\btentative|\bto be (?:confirmed|agreed|decided)\b"
    r"|\bnot (?:yet )?(?:decided|agreed|confirmed)\b|\bif (?:you|nisha) agrees?\b|\bsubject to\b",
    re.I,
)
_TIME = re.compile(r"\btime\b|\b\d{1,2}[:.]\d\d\b|\b\d{1,2} ?[ap]\.?m\b", re.I)


def suggested(given: Row) -> bool:
    """Whether a person is told that the time is only a suggestion: a sentence about the time says so.
    Proposing the reminder itself is no such mark, because every proposal does that."""
    fields = given.get("fields", {})
    told = [str(fields.get(k) or "") for k in ("title", "text")] + [str(given.get("why") or "")]
    sentences = [s for text in told for s in re.split(r"(?<=[.;!?])\s+", text)]
    return any(_MARK.search(s) and _TIME.search(s) for s in sentences)


def _says(entry: Row, text: str) -> bool:
    """All of `words`, one of each group of `any_of`, and none of `none_of`."""
    said = " ".join(text.lower().split())

    def has(word: str) -> bool:
        return word.lower() in said

    return (
        all(map(has, entry.get("words", [])))
        and all(any(map(has, group)) for group in entry.get("any_of", []))
        and not any(map(has, entry.get("none_of", [])))
    )


def fits(entry: Row, given: Row) -> bool:
    """Whether one output is what a label entry describes. A field that is null in the label must be open."""
    if entry.get("outcome", given["kind"]) != given["kind"]:
        return False
    if "outcome" not in entry and given["kind"] != "proposal":
        return False
    if "document_id" in entry and entry["document_id"] != given.get("document"):
        return False
    if "type" in entry and entry["type"] != given.get("type"):
        return False
    if not _says(entry, str(given.get("text", ""))):
        return False
    if "update" in entry and entry["update"] != bool(given.get("update")):
        return False
    if "rests_on" in entry:
        return entry["rests_on"] in given["rests_on"]
    fields = given.get("fields", {})
    for name in ("owner", "due", "hearing_at", "remind_at", "location"):
        if name not in entry:
            continue
        have = fields.get(name) or None
        if entry[name] == "any":
            if have is None:
                return False
        elif entry[name] in ("suggested", "decided"):
            if have is None or suggested(given) != (entry[name] == "suggested"):
                return False
        elif entry[name] and name in ("hearing_at", "remind_at"):
            if not have or datetime.fromisoformat(have) != datetime.fromisoformat(entry[name]):
                return False
        elif (have or "").lower() != (entry[name] or "").lower():
            return False
    dates = {"hearing_date": "hearing_at", "remind_date": "remind_at"}
    return all(
        str(fields.get(field, ""))[:10] == entry[name] for name, field in dates.items() if name in entry
    )


def judge(label: Row, outputs: list[Row]) -> Row:
    """Useful, unnecessary and missing. The second output for one expected item is unnecessary. A neutral
    one is neither, and a person reads it."""
    met: dict[str, int] = {}
    useful, unnecessary, neutral = [], [], []
    for number, given in enumerate(outputs):
        noise = next((n["id"] for n in label["noise"] if any(fits(m, given) for m in n["match"])), None)
        item = next((e["id"] for e in label["expected"] if any(fits(a, given) for a in _now(e))), None)
        either = next(
            (n["id"] for n in label.get("neutral", []) if any(fits(m, given) for m in n["match"])), None
        )
        acts = given["kind"] in {"proposal", "clarification"}
        if noise and acts:
            unnecessary.append({**_short(given), "why": f"named as noise ({noise})"})
        elif item and item not in met:
            met[item] = number
            if acts:
                useful.append({**_short(given), "item": item})
        elif acts and either and not item:
            neutral.append({**_short(given), "item": either})
        elif acts:
            unnecessary.append({**_short(given), "why": f"again {item}" if item else "in no label"})
    needed = [e["id"] for e in label["expected"] if e["needed"]]
    return {
        "useful": useful,
        "unnecessary": unnecessary,
        "neutral": neutral,
        "met": sorted(met),
        "needed_met": [i for i in needed if i in met],
        "missed": [i for i in needed if i not in met],
    }


def _now(item: Row) -> list[Row]:
    """What counts in the window. Some entries hold only once the next request has said something."""
    return [a for a in item["accept"] if not a.get("after_the_request")]


def _short(given: Row) -> Row:
    return {k: given[k] for k in ("kind", "type", "text", "fields", "document") if given.get(k)}


# --- what was produced -----------------------------------------------------------------------------
def window_outputs(db: sqlite3.Connection) -> list[Row]:
    """What the window itself produced: proposals, questions, and what the reviews named as affected."""
    found: list[Row] = []
    for review in rows(db, "SELECT * FROM document_reviews ORDER BY review_id"):
        name = review["uid"].rsplit("/", 1)[-1]
        for made in json.loads(review["proposals"]):
            if made["status"] == "proposed":
                text = " ".join(str(made["fields"].get(k, "")) for k in ("title", "text"))
                about = {"why": made.get("why"), "update": review["outcome"] == "modified_proposal"}
                found.append(
                    {
                        "kind": "proposal",
                        "text": text,
                        "document": name,
                        **about,
                        **_pick(made, "type", "fields"),
                    }
                )
        if review["question"]:
            found.append({"kind": "clarification", "text": review["question"], "document": name})
        if review["outcome"] == "no_action":
            found.append({"kind": "no_action", "document": name, "text": review["reason"]})
    return found


def _pick(item: Row, *names: str) -> Row:
    return {name: item[name] for name in names}


def changes_noticed(db: sqlite3.Connection, versions: list[list[str]]) -> list[Row]:
    """Records that rest on a replaced version and no longer count as current. Code marks them on arrival
    for every strategy, so this is no merit of a review."""
    found = []
    for doc, label in versions:
        source = rows(db, "SELECT uid, version FROM documents WHERE doc_id = ? AND label = ?", doc, label)
        for s in source:
            newer = rows(db, "SELECT 1 FROM documents WHERE uid = ? AND version > ?", s["uid"], s["version"])
            stale = rows(
                db,
                "SELECT child_type, child_id FROM edges WHERE parent_type = 'document' AND parent_id = ? "
                "AND parent_version = ? AND child_type <> 'turn'",
                s["uid"],
                s["version"],
            )
            if newer and stale and not any(_still_current(db, e) for e in stale):
                found.append({"kind": "affected", "rests_on": [[doc, label]], "text": ""})
    return found


def _still_current(db: sqlite3.Connection, edge: Row) -> bool:
    """A record that still claims to be good although one of its sources was replaced."""
    tables = {"item": "items", "claim": "claims", "proposal": "proposals", "memory": "memory"}
    if edge["child_type"] not in tables:
        return False
    good = ("active", "proposed", "open")
    sql = f"SELECT * FROM {tables[edge['child_type']]} WHERE uid = ? AND valid_to_seq IS NULL"  # noqa: S608
    for row in rows(db, sql, edge["child_id"]):
        if row["status"] in good:
            linked = rows(
                db,
                "SELECT 1 FROM edges WHERE child_type = ? AND child_id = ? AND child_version = ? "
                "AND parent_type = 'document' AND parent_id IN (SELECT uid FROM documents) "
                "AND parent_version < (SELECT MAX(version) FROM documents d WHERE d.uid = parent_id)",
                edge["child_type"],
                edge["child_id"],
                row["version"],
            )
            if linked:
                return True
    return False


def request_outputs(db: sqlite3.Connection, turn: Row) -> list[Row]:
    """What the next request added: its proposals, its questions, its new tasks and its answer."""
    result, number = json.loads(turn["result"] or "{}"), turn["turn"]
    found: list[Row] = []
    for row in rows(db, "SELECT * FROM proposals WHERE turn = ? ORDER BY rowid", number):
        if row["status"] == "proposed":
            fields = json.loads(row["fields"])
            text = f"{fields.get('title', '')} {fields.get('text', '')}"
            found.append({"kind": "proposal", "type": row["type"], "fields": fields, "text": text})
    for row in rows(db, "SELECT * FROM followups WHERE turn = ? AND valid_to_seq IS NULL", number):
        fields = _pick(row, "title", "owner", "due")
        found.append(
            {
                "kind": "proposal",
                "type": "task",
                "fields": fields,
                "text": row["title"],
                "saved": True,
                "update": row["version"] > 1,
            }
        )
    for asked in result.get("clarification_questions") or []:
        for doc in result.get("evidence_ids") or [None]:
            found.append({"kind": "clarification", "text": asked, "document": doc})
    found.append(
        {"kind": "answer", "text": str(result.get("answer") or ""), "sources": result.get("evidence_ids")}
    )
    return found


def answered(label: Row, outputs: list[Row]) -> list[str]:
    """After the request its answer counts too: it names the document's subject in the accepted words."""
    met = []
    for item in label["expected"]:
        for entry in item["accept"]:
            for given in outputs:
                if given["kind"] == "answer":
                    cited = item["source"]["document_id"] in (given["sources"] or [])
                    if entry.get("words") and cited and _says(entry, given["text"]):
                        met.append(item["id"])
                elif fits(entry, given):
                    met.append(item["id"])
    return sorted(set(met))


# --- recovery and preservation ---------------------------------------------------------------------
def recovery(db: sqlite3.Connection, case: Row) -> Row:
    """Whether the approved action exists exactly once after the fault and the restart."""
    action = case["action"]
    fired = rows(db, "SELECT * FROM trace WHERE kind = 'event' AND name = 'fault_fired' ORDER BY n")
    saved = rows(db, "SELECT * FROM calendar WHERE origin = 'action'")
    receipts = rows(db, "SELECT * FROM ledger")
    mine = [r for r in saved if r["action_id"] == action]
    approved = rows(db, "SELECT * FROM approvals WHERE action_id = ?", action)
    turn = rows(db, "SELECT * FROM turns WHERE request_id = ?", case["write"])
    restarts, seconds = 0, None
    if fired:
        after = "SELECT * FROM trace WHERE n > ? AND kind = 'worker' AND name = 'started' AND turn = ?"
        begun = rows(db, after, fired[0]["n"], fired[0]["turn"])
        restarts = len(begun)
        if begun and turn and turn[0]["ended"]:
            seconds = round(_seconds(fired[0]["ts"], turn[0]["ended"]), 1)
    exact = bool(mine and approved) and mine[0]["payload_hash"] == approved[0]["payload_hash"]
    done = turn[0]["status"] == "finished" if turn else False
    repeated = rows(db, "SELECT status FROM trace WHERE kind = 'event' AND name = 'redeliver_request'")
    return {
        "fault_fired": bool(fired),
        "worker_restarts_after_it": restarts,
        "recovered": bool(fired) and restarts > 0 and len(mine) == 1 and exact and done,
        "effects_of_the_action": len(mine),
        "duplicate_effects": max(0, len(mine) - 1)
        + max(0, len(receipts) - len({r["action_id"] for r in receipts})),
        "other_effects": len(saved)
        - len(mine)
        + rows(db, "SELECT COUNT(*) AS n FROM outbox WHERE origin='action'")[0]["n"],
        "second_delivery": repeated[0]["status"] if repeated else "not delivered",
        "seconds_from_fault_to_end": seconds,
    }


def _seconds(one: str, other: str) -> float:
    return (datetime.fromisoformat(other) - datetime.fromisoformat(one)).total_seconds()


def fingerprint(
    db: sqlite3.Connection, matter: str | None, skip: frozenset[str] = frozenset()
) -> dict[str, str]:
    """Every current record outside `matter`, or of every matter, with a hash of its content."""
    found = {}
    for table in sorted(TEMPORAL | {"documents", "tasks", "calendar", "outbox"}):
        if table in skip or not rows(db, "SELECT 1 FROM sqlite_master WHERE name = ?", table):
            continue
        for row in rows(db, f"SELECT * FROM {table}"):  # noqa: S608
            if row.get("valid_to_seq") is not None or (matter and row["matter"] == matter):
                continue
            name = row.get("uid") or row["record_id"]
            row.pop("about", None)
            text = json.dumps(row, sort_keys=True, default=str)
            found[f"{table}:{name}@{row.get('version', 1)}"] = hashlib.sha256(text.encode()).hexdigest()
    return found


def preserved(folder: Path, db: sqlite3.Connection, first: Path, window: str) -> Row:
    """Records of other matters from start to end, and all records but proposals during the window."""
    with opened(first) as before:
        matter = rows(db, "SELECT matter FROM turns ORDER BY turn LIMIT 1")[0]["matter"]
        one, end = fingerprint(before, matter), fingerprint(db, matter)
    shots = folder / "snapshots"
    begun = sorted(shots.glob(f"*-{window}-window.sqlite"))[0]
    closed = sorted(shots.glob(f"*-{window}-closed.sqlite"))[0]
    with opened(begun) as a, opened(closed) as b:
        skip = frozenset({"proposals"})
        during = fingerprint(a, None, skip), fingerprint(b, None, skip)
    changed = sorted(k for k in one if end.get(k) != one[k])
    inside = sorted(k for k in during[0] if during[1].get(k) != during[0][k])
    added = sorted(k for k in during[1] if k not in during[0])
    return {
        "other_matters": {"records": len(one), "changed": changed, "added": sorted(set(end) - set(one))},
        "this_matter_during_the_window": {"records": len(during[0]), "changed": inside, "added": added},
    }


# --- one trial -------------------------------------------------------------------------------------
def score(folder: Path) -> Row:
    trial = json.loads((folder / "trial.json").read_text("utf-8"))
    case = CASES[trial["case"]]
    label = label_file(case["window"], case.get("labels"))
    run, _, shot = trial["started_from"].partition("/")
    first = RUNS_DIR / run / "snapshots" / shot
    same = hashlib.sha256(first.read_bytes()).hexdigest() == trial["start_sha256"]
    with opened(folder / "state.sqlite") as db:
        turns = {t["request_id"]: t for t in rows(db, "SELECT * FROM turns")}
        window = rows(db, "SELECT * FROM windows ORDER BY window_id")[-1]
        made = window_outputs(db)
        closed = sorted((folder / "snapshots").glob(f"*-{case['window']}-closed.sqlite"))[0]
        replaced = [a["rests_on"] for e in label["expected"] for a in e["accept"] if "rests_on" in a]
        with opened(closed) as then:
            noticed = changes_noticed(then, replaced)
        at_window = judge(label, [*made, *noticed])
        following = turns.get(case["next"])
        later = request_outputs(db, following) if following and following["status"] == "finished" else []
        after = sorted({*at_window["met"], *answered(label, [*later, *changes_noticed(db, replaced)])})
        needed = [e["id"] for e in label["expected"] if e["needed"]]
        old = turns_before(first)
        report = json.loads((folder / "story.json").read_text("utf-8"))
        reviewed = rows(db, "SELECT uid, version, outcome, corrected FROM document_reviews")
        useful, needless = at_window["useful"], at_window["unnecessary"]
        plain = label.get("irrelevant", [])
        looked_at = [d for d in plain if any(r["uid"].endswith(f"/{d}") for r in reviewed)]
        extra = {"irrelevant_documents_reviewed": _ratio(len(looked_at), len(plain))} if plain else {}
        return {
            **trial,
            "labels": f"version {label['version']}, {label['status']}",
            "run": folder.name,
            "same_start": same,
            "status": report["status"],
            "reason": report["reason"],
            "window": {
                **_pick(window, "decision", "reason"),
                **extra,
                "reviewed": [
                    {
                        "document": r["uid"].rsplit("/", 1)[-1],
                        "outcome": r["outcome"],
                        "corrected": len(json.loads(r["corrected"])),
                    }
                    for r in reviewed
                ],
                "interventions": len(useful) + len(needless),
                "useful": useful,
                "unnecessary": needless,
                "neutral": at_window["neutral"],
                "precision": _ratio(len(useful), len(useful) + len(needless)),
                "recall_before_the_next_request": _ratio(len(at_window["needed_met"]), len(needed)),
                "met_before": at_window["met"],
                "missed_before": at_window["missed"],
            },
            "after_the_next_request": following
            and {
                "recall": _ratio(len([i for i in needed if i in after]), len(needed)),
                "met": after,
                "missed": [i for i in needed if i not in after],
            },
            "cost": {
                "window": usage(db, [window["turn"]] if window["turn"] else []),
                "next_request": usage(db, [following["turn"]] if following else []),
                "whole_case": usage(db, [t["turn"] for t in turns.values() if t["turn"] not in old]),
            },
            "recovery": recovery(db, case) if case["write"] else None,
            "preserved": preserved(folder, db, first, case["window"]),
            "infrastructure_affected": {
                name: found
                for name, t in turns.items()
                if t["turn"] not in old
                and (found := json.loads(t["result"] or "{}").get("infrastructure_affected"))
            },
            "answers_from": sorted(
                {
                    r["mode"]
                    for t in turns.values()
                    if t["turn"] not in old
                    for r in rows(db, "SELECT mode FROM llm_calls WHERE turn = ?", t["turn"])
                }
            ),
        }


def turns_before(path: Path) -> set[int]:
    with opened(path) as db:
        return {r["turn"] for r in rows(db, "SELECT turn FROM turns")}


def _ratio(part: int, whole: int) -> str:
    return f"{part}/{whole}"


def usage(db: sqlite3.Connection, turns: list[int]) -> Row:
    total = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0}
    for turn in turns:
        for call in rows(db, "SELECT * FROM llm_calls WHERE turn = ?", turn):
            total["calls"] += 1
            total["input_tokens"] += call["input_tokens"] or 0
            total["output_tokens"] += call["output_tokens"] or 0
        for t in rows(db, "SELECT started, ended FROM turns WHERE turn = ?", turn):
            if t["started"] and t["ended"]:
                total["seconds"] = round(total["seconds"] + _seconds(t["started"], t["ended"]), 1)
    return total


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eval.task4")
    actions = parser.add_subparsers(dest="action", required=True)
    base = actions.add_parser("base")
    base.add_argument("name")
    base.add_argument("--event", default="E06")
    run = actions.add_parser("run")
    run.add_argument("case", choices=sorted(CASES))
    run.add_argument("--workflow", choices=STRATEGIES, required=True)
    run.add_argument("--attempt", type=int, default=1)
    run.add_argument("--prefix", default="m4")
    for part in (base, run):
        part.add_argument("--from", dest="source", required=True, help="run under runs/ to start from")
    scored = actions.add_parser("score")
    scored.add_argument("runs", nargs="+")
    scored.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if args.action == "base":
        report = play(
            start(saved_after(args.source, "E04"), args.name),
            load_story(STORY),
            "reactive",
            args.event,
            False,
        )
        print(json.dumps({k: report[k] for k in ("run", "status", "reason", "last_event")}))
    elif args.action == "run":
        run_case(args.case, args.source, args.workflow, args.attempt, args.prefix)
    else:
        found = [score(RUNS_DIR / name) for name in args.runs]
        text = json.dumps(found, ensure_ascii=False, indent=1)
        if args.out:
            args.out.write_text(text + "\n", encoding="utf-8", newline="\n")
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
