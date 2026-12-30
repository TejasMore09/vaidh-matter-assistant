"""The metrics of the evaluation guide that the first tables left out, from saved runs only.

    python -m eval.metrics [--out results/post-review/metrics.json] [--folders results/final-task1 ...]

No model is called and no old file is changed. Every number has its count and its denominator, and names the
runs behind it. Where the saved records cannot give a number, the table says why. The definitions are in
METRICS, beside the function that applies them.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

from vaidh.core.config import ROOT

from .cases import all_cases
from .verifier_dev import outcome

RESULTS = ROOT / "results"
RETENTION = Path(__file__).parent / "labels" / "post_review" / "retention.json"
Row = dict[str, Any]
# Sections of a prompt that hold no earlier work: the request, instructions, tools, and what was just opened.
NOT_MEMORY = (
    "Request", "About this request", "Deliverable names", "Brief sections", "Calls left", "Tools",
    "Answer field catalogue", "Model calls the tasks", "Your task", "Tool calls so far", "Records",
    "Finished tasks", "Parts of the request", "Lawyer-private records",
)  # fmt: skip
NEW_START = {("worker", "started"), ("graph", "document_arrived"), ("request", "started")}
LIBRARY = {"search_library", "open_passage", "follow_citation"}


def share(count: int, of: int) -> str:
    return f"{count}/{of} ({100 * count / of:.0f}%)" if of else "not applicable (0 cases)"


# --- one saved run -----------------------------------------------------------------------------------
class Run:
    def __init__(self, folder: Path) -> None:
        self.folder, self.name = folder, folder.name
        self.about: Row = {}  # case, system and score, if a comparison file names this run

    def _lines(self, name: str) -> list[Row]:
        path = self.folder / name
        return [json.loads(x) for x in path.read_text("utf-8").splitlines()] if path.exists() else []

    @property
    def trace(self) -> list[Row]:
        return self._lines("trace.jsonl")

    @property
    def calls(self) -> list[Row]:
        return self._lines("llm_calls.jsonl")

    @property
    def state(self) -> Row:
        path = self.folder / "state.json"
        return json.loads(path.read_text("utf-8")) if path.exists() else {}

    @property
    def system(self) -> str:
        if self.about:
            variant = self.about.get("variant")
            if variant not in {None, "full"}:
                return str(variant)
            return str(self.about["memory"] if self.about["task"] == "task2" else self.about["orchestration"])
        found = re.search(r"(?:^|[-_])(single|pipeline|adaptive|proactive|reactive)\b", self.name)
        return found[1] if found else "proposed"


def runs(folders: Iterable[Path]) -> list[Run]:
    found = []
    for folder in folders:
        about: dict[str, Row] = {}
        for path in sorted(folder.glob("*.json")):
            body = json.loads(path.read_text("utf-8"))
            if isinstance(body, dict) and "attempts" in body and "task" in body:
                for a in body["attempts"]:
                    if a.get("run"):
                        about[a["run"]] = {**about.get(a["run"], {}), **a, "task": body["task"]}
        for place in sorted((folder / "runs").glob("*")):
            run = Run(place)
            run.about = about.get(run.name, {})
            found.append(run)
    return found


def by_system(some: Iterable[tuple[Run, int, int]]) -> list[Row]:
    """Adds up counts for each results folder and system."""
    total: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0])
    for run, count, of in some:
        entry = total[(run.folder.parent.parent.name, run.system)]
        entry[0], entry[1], entry[2] = entry[0] + count, entry[1] + of, entry[2] + 1
    return [
        {"where": where, "system": system, "runs": n, "count": count, "of": of, "share": share(count, of)}
        for (where, system), (count, of, n) in sorted(total.items())
    ]


# --- Task 1: plans, repeated work, choice of tools ------------------------------------------------------
def plan_errors(some: list[Run]) -> list[Row]:
    """Plans with at least one defect that code found on arrival / all plans that a model made."""

    def each() -> Iterator[tuple[Run, int, int]]:
        for run in some:
            plans = [
                r["output"] for r in run.trace if r["kind"] == "plan" and r["name"] in {"plan", "replan"}
            ]
            made = [p for p in plans if "plan_errors" in p]
            if made:
                yield run, sum(bool(p["plan_errors"]) for p in made), len(made)

    return by_system(each())


def repeated_calls(run: Run) -> tuple[list[str], int]:
    """Tool calls with the name and the input of an earlier successful call of the same request. A call
    after new documents, a changed action, or a restart of the worker has a reason and does not count."""
    seen: set[str] = set()
    repeated, whole = [], 0
    for r in run.trace:
        if (r["kind"], r["name"]) in {
            ("worker", "started"),
            ("graph", "document_arrived"),
            ("request", "started"),
        }:
            seen.clear()
        if r["kind"] != "tool":
            continue
        whole += 1
        key = json.dumps([r["name"], r["input"]], sort_keys=True)
        if key in seen:
            repeated.append(f"{r['name']} (row {r['n']})")
        if r["status"] == "ok":
            seen.add(key)
        if r["name"] in {"apply_action", "write_memory", "prepare_action"}:
            seen = {k for k in seen if json.loads(k)[0] == r["name"]}  # what is read afterwards can differ
    return repeated, whole


def redundant(some: list[Run]) -> list[Row]:
    counted = ((run, *repeated_calls(run)) for run in some)
    return by_system((run, len(again), whole) for run, again, whole in counted if whole)


def needed_sources(case: Row) -> set[str]:
    """What the answer needs, from the sources that the labels name for its items."""
    found = {i["source"].split()[0] for i in case["items"] if re.search(r" v\d+$", i["source"])}
    if any(i.get("name") == "library_claims" for i in case["items"]):
        found.add("library")
    return found


def choices(run: Run) -> list[str]:
    """The sources a run chose to open, in order. Lists and searches in the matter are not choices."""
    found = []
    for r in run.trace:
        if r["kind"] == "tool" and r["name"] in LIBRARY:
            found.append("library")
        elif r["kind"] == "tool" and r["name"] == "read_document":
            found.append(str(r["input"].get("doc_id")))
    return found


def _with_labels(some: list[Run]) -> Iterator[tuple[Run, Row]]:
    cases = all_cases(2)
    for run in some:
        if run.about and run.about["case"] in cases:
            last = max((r["turn"] or 0 for r in run.trace), default=0)
            asked = Run(run.folder)
            asked.about = run.about
            yield _OneTurn(asked, last), cases[run.about["case"]]


class _OneTurn(Run):
    """Only the rows of the compared request; the history before it is the same for every system."""

    def __init__(self, run: Run, turn: int) -> None:
        super().__init__(run.folder)
        self.about, self.turn = run.about, turn

    def _lines(self, name: str) -> list[Row]:
        return [r for r in super()._lines(name) if r.get("turn") == self.turn]


def tool_choice(some: list[Run]) -> list[Row]:
    """Opened sources that the labels need / all opened sources. A second look at one source counts once."""

    def each() -> Iterator[tuple[Run, int, int]]:
        for run, case in _with_labels(some):
            chosen, needed = set(choices(run)), needed_sources(case)
            yield run, len(chosen & needed), len(chosen)

    return by_system(each())


def sources_found(some: list[Run]) -> list[Row]:
    """Needed sources that the run opened / needed sources."""

    def each() -> Iterator[tuple[Run, int, int]]:
        for run, case in _with_labels(some):
            needed = needed_sources(case)
            yield run, len(set(choices(run)) & needed), len(needed)

    return by_system(each())


# --- Task 2: what the context keeps ---------------------------------------------------------------------
def memory_part(call: Row) -> str:
    """The sections of a prompt that hold earlier work."""
    request = call["request"] if isinstance(call["request"], dict) else json.loads(call["request"])
    parts = re.split(r"(?m)^## ", request["user"])
    return "\n".join(p for p in parts if p.strip() and not p.startswith(NOT_MEMORY))


def _contexts(some: list[Run]) -> Iterator[tuple[Run, dict[str, Row], str]]:
    wanted = json.loads(RETENTION.read_text("utf-8"))["cases"]
    for run, _ in _with_labels(some):
        first = next((c for c in run.calls if c["module"] != "summary"), None)
        if run.about["task"] == "task2" and run.about["case"] in wanted and first:
            yield run, wanted[run.about["case"]], memory_part(first)


def kept(item: Row, text: str) -> bool:
    return all(re.search(p, text, re.IGNORECASE) for p in item["all"])


def retention(some: list[Run], qualifications: bool = False) -> list[Row]:
    """Needed items that the first prompt holds before a document is opened again / needed items."""

    def each() -> Iterator[tuple[Run, int, int]]:
        for run, items, text in _contexts(some):
            wanted = [i for i in items.values() if i.get("qualification") or not qualifications]
            yield run, sum(kept(i, text) for i in wanted), len(wanted)

    return by_system(each())


def lost_items(some: list[Run]) -> list[Row]:
    return [
        {
            "run": run.name,
            "system": run.system,
            "case": run.about["case"],
            "lost": [k for k, i in items.items() if not kept(i, text)],
        }
        for run, items, text in _contexts(some)
    ]


def compression(some: list[Run]) -> list[Row]:
    """Characters of earlier work in the first prompt / characters of everything it could have shown: the
    current text of the documents of the matter, and the earlier requests with their answers."""
    found = []
    for run, _, text in _contexts(some):
        state = run.state
        newest: dict[str, Row] = {}
        turn = next(t for t in state["turns"] if t["turn"] == run.turn)  # type: ignore[attr-defined]
        for doc in state["documents"]:
            if doc["matter"] == turn["matter"] and doc["version"] >= newest.get(doc["uid"], doc)["version"]:
                newest[doc["uid"]] = doc
        whole = sum(len(d["text"] or "") for d in newest.values())
        for t in state["turns"]:
            if t["turn"] < turn["turn"]:
                whole += len(t["text"] or "") + len(json.loads(t["result"] or "{}").get("answer") or "")
        entry = {"run": run.name, "system": run.system, "case": run.about["case"]}
        found.append({**entry, "context": len(text), "original": whole, "ratio": round(len(text) / whole, 2)})
    return found


# --- saved records ---------------------------------------------------------------------------------------
def _versions(state: Row) -> dict[str, dict[int, str]]:
    found: dict[str, dict[int, str]] = defaultdict(dict)
    for doc in state.get("documents", []):
        found[doc["uid"]][doc["version"]] = " ".join((doc["text"] or "").split())
    return found


SAVED = {"items": "text", "claims": "statement", "followups": "title", "memory": "value"}


def writes(state: Row) -> tuple[int, int, list[str]]:
    """Saved records with a source: justified ones and all. Justified means that its quote stands in the
    named version of the source, and that no other current record of the kind says the same."""
    texts, good, whole, faults = _versions(state), 0, 0, []
    for table, words in SAVED.items():
        said: Counter[str] = Counter()
        for row in state.get(table, []):
            if not row.get("source_uid") or row.get("source_type") == "library":
                continue
            whole += 1
            text = texts.get(row["source_uid"], {}).get(int(row["source_version"] or 0), "")
            quote = " ".join(str(row.get("quote") or "").split())
            same = json.dumps([row["uid"].rpartition("/")[0], row[words], row["valid_to_seq"] is None])
            said[same] += row["valid_to_seq"] is None
            if not quote or quote not in text:
                faults.append(f"{table}:{row['uid']}: the quote is not in its source")
            elif said[same] > 1:
                faults.append(f"{table}:{row['uid']}: saved twice")
            else:
                good += 1
    return good, whole, faults


def write_precision(some: list[Run]) -> list[Row]:
    counted = ((run, *writes(run.state)[:2]) for run in some)
    return by_system(c for c in counted if c[2])


OPEN_ITEMS = Path(__file__).parent / "labels" / "story_open_items.json"


def _agreed() -> dict[str, list[str]]:
    """The four tasks of the preparation meeting, by the words a saved follow-up can quote for them. From the
    labels of the case `catch-up` and of the open items of the story."""
    case = all_cases(2)["catch-up"]
    found = {i["id"]: i["quote"].split(" / ") for i in case["items"] if i["type"] == "task"}
    for item in json.loads(OPEN_ITEMS.read_text("utf-8"))["items"]:
        found[item["id"]] += item["quoted_words"]
    return found


def missed_writes(some: list[Run]) -> list[Row]:
    """Tasks agreed at the meeting that a run with that record saved as follow-ups / agreed tasks."""
    agreed = _agreed()

    def each() -> Iterator[tuple[Run, int, int]]:
        for run in some:
            state = run.state
            if not any(
                t["request_id"] == "S02" and t["status"] == "finished" for t in state.get("turns", [])
            ):
                continue
            quotes = [" ".join(str(f["quote"]).split()) for f in state["followups"]]
            sure = {
                name
                for name, lines in agreed.items()
                if any(_overlap(line, q) for line in lines for q in quotes)
            }
            yield run, len(agreed) - len(sure), len(agreed)

    # Runs that start from one saved history share its follow-ups, so each history counts once.
    once: dict[str, tuple[Run, int, int]] = {}
    for run, count, of in each():
        first = next((t for t in run.state["turns"] if t["request_id"] == "S02"), {})
        once.setdefault(str(first.get("started") or run.name), (run, count, of))
    return by_system(once.values())


def _overlap(line: str, quote: str) -> bool:
    """Five words in a row of the label's source line are in the saved quote, or all if it has fewer."""
    words = re.findall(r"[\w'-]+", line.lower())
    said = " ".join(re.findall(r"[\w'-]+", quote.lower()))
    return bool(words) and any(" ".join(words[i : i + 5]) in said for i in range(max(1, len(words) - 4)))


def on_replaced_text(state: Row) -> tuple[list[str], list[str]]:
    """Current records that rest on a replaced version of a document, and those of them that still claim to
    be good. The first are the affected records, the second the errors."""
    newest = {uid: max(v) for uid, v in _versions(state).items()}
    affected, errors = set(), set()
    tables = {"item": "items", "claim": "claims", "proposal": "proposals", "memory": "memory"}
    rows = {
        kind: {(r["uid"], r["version"]): r for r in state.get(table, [])} for kind, table in tables.items()
    }
    for edge in state.get("edges", []):
        if edge["parent_type"] != "document" or edge["child_type"] not in tables:
            continue
        if edge["parent_version"] >= newest.get(edge["parent_id"], 0):
            continue
        row = rows[edge["child_type"]].get((edge["child_id"], edge["child_version"]))
        if row is None:
            continue
        name = f"{edge['child_type']}:{edge['child_id']}"
        affected.add(name)
        if row["valid_to_seq"] is None and row["status"] in {"active", "proposed", "open"}:
            errors.add(name)
    return sorted(affected), sorted(errors)


def repaired(some: list[Run]) -> list[Row]:
    """Records that rested on a replaced version and no longer count as good / all such records."""

    def each() -> Iterator[tuple[Run, int, int]]:
        for run in some:
            affected, errors = on_replaced_text(run.state)
            if affected:
                yield run, len(affected) - len(errors), len(affected)

    return by_system(each())


def stale_answers(some: list[Run]) -> list[Row]:
    """Scored answers that state a replaced hearing as the current one, or the first payment date as the
    corrected one / answers for which the labels know a replaced value."""

    def each() -> Iterator[tuple[Run, int, int]]:
        for run, case in _with_labels(some):
            items = {i["id"]: i for i in case["items"]}
            readings = run.about.get("extracted") or []
            pairs = [("current-hearing", "replaced-hearing"), ("corrected-date", "first-date")]
            for now, before in pairs:
                if now in items and before in items and readings:
                    votes = [_says_old(items[now], items[before], r) for r in readings]
                    yield run, int(sum(votes) * 2 > len(votes)), 1

    return by_system(each())


def _says_old(now: Row, before: Row, reading: Row) -> bool:
    if now["type"] == "hearing":
        return bool(reading[now["field"]]["date"] == before["date"])
    outer, inner = now["field"].split(".")
    return bool(reading[outer][inner] == before["is"])


# --- Tasks 4 and 5 ----------------------------------------------------------------------------------------
def workflow(folders: list[Path]) -> list[Row]:
    found: dict[tuple[str, str], Row] = {}
    for folder in folders:
        for path in sorted(folder.glob("*.json")):
            body = json.loads(path.read_text("utf-8"))
            if not (isinstance(body, list) and body and "window" in body[0]):
                continue
            for t in body:
                entry = found.setdefault(
                    (folder.name, t["workflow"]), defaultdict(lambda: [0, 0]) | {"seconds": [], "runs": 0}
                )
                w, r = t["window"], t["recovery"]
                entry["runs"] += 1
                _add(entry, "found", w["recall_before_the_next_request"])
                _add(entry, "useful", w["precision"])
                _add(entry, "found_after", (t["after_the_next_request"] or {}).get("recall"))
                if r:
                    _add(entry, "recovered", f"{int(r['recovered'])}/1")
                    _add(entry, "duplicates", f"{r['duplicate_effects']}/1")
                    entry["seconds"].append(r["seconds_from_fault_to_end"])
                for part in t["preserved"].values():
                    _add(entry, "kept", f"{part['records'] - len(part['changed'])}/{part['records']}")
    return [
        {
            "where": where,
            "system": system,
            "runs": e["runs"],
            "action recall, before the next request": share(*e["found"]),
            "action recall, after it": share(*e["found_after"]),
            "action precision": share(*e["useful"]),
            "recovered": share(*e["recovered"]),
            "duplicate effects": e["duplicates"][0],
            "seconds from fault to end": e["seconds"],
            "unrelated records kept": share(*e["kept"]),
        }
        for (where, system), e in sorted(found.items())
    ]


def _add(entry: Row, name: str, text: str | None) -> None:
    if text:
        count, of = map(int, text.split("/"))
        entry.setdefault(name, [0, 0])
        entry[name] = [entry[name][0] + count, entry[name][1] + of]


def all_three(folders: list[Path]) -> list[Row]:
    """C10 and C12: passed only if three fresh trials pass."""
    found = []
    for folder in folders:
        path = folder / "checks.json"
        lines = json.loads(path.read_text("utf-8")) if path.exists() else []
        groups: dict[tuple[str, str], list[bool]] = defaultdict(list)
        for line in lines:
            if "3" in line["checker_output"].split("-")[0]:
                system = "baseline" if "single" in str(line["run"]) else "proposed"
                groups[(line["case_id"], system)].append(bool(line["passed"]))
        found += [
            {"where": folder.name, "case": case, "system": system, "trials": share(sum(p), len(p)),
             "all three": len(p) == 3 and all(p)}
            for (case, system), p in sorted(groups.items())
        ]  # fmt: skip
    return found


def prompt_regressions(folders: list[Path]) -> list[Row]:
    """For each changed prompt set: case and trial that passed with the set before it and fail with it."""
    found = []
    for folder in folders:
        path = folder / "checks.json"
        sets: dict[str, dict[str, bool]] = {}
        for line in json.loads(path.read_text("utf-8")) if path.exists() else []:
            if named := re.match(r"prompts-(.+)-(\d+)\.json", line["checker_output"]):
                sets.setdefault(named[1], {})[f"{line['case_id']} trial {named[2]}"] = bool(line["passed"])
        for before, after in (("static", "manual"), ("manual", "optimised-dev-3")):
            if before in sets and after in sets:
                passed = [k for k, ok in sets[before].items() if ok]
                lost = [k for k in passed if not sets[after].get(k)]
                found.append(
                    {"where": folder.name, "change": f"{before} to {after}",
                     "regression rate": share(len(lost), len(passed)), "lost": lost}
                )  # fmt: skip
    for folder in folders:
        path = folder / "optimiser_log.json"
        for line in json.loads(path.read_text("utf-8")) if path.exists() else []:
            if line["what"] in {"accepted", "rejected", "rollback test"} and "score_after" in line:
                lost = line.get("regressions") or []
                found.append(
                    {"where": folder.name, "change": line.get("candidate") or line["what"],
                     "regression rate": f"{len(lost)} checks lost", "lost": lost}
                )  # fmt: skip
    return found


def evaluators(folders: list[Path]) -> list[Row]:
    found = []
    for folder in folders:
        for path in sorted(folder.glob("evaluators*.json")):
            table = json.loads(path.read_text("utf-8")).get("table") or {}
            for name, readings in table.items():
                for n, r in enumerate(readings if isinstance(readings, list) else [readings], start=1):
                    found.append(
                        {"where": folder.name, "evaluator": name, "reading": n, "precision": r["precision"],
                         "recall": r["recall"], "agreement": r["agreement_with_labels"]}
                    )  # fmt: skip
    return found


# --- Task 3 --------------------------------------------------------------------------------
def investigations(folders: list[Path]) -> list[Row]:
    total: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    for folder in folders:
        for path in sorted(folder.glob("*.json")):
            body = json.loads(path.read_text("utf-8"))
            if path.name.endswith("_v1.json") or not (isinstance(body, dict) and "judge_calls" in body):
                continue
            for r in body.get("runs", []):
                if not r.get("scored"):
                    continue
                c, records = total[(folder.name, r["strategy"])], r["records"]
                items = r["report"]["items"].values()
                c.update(
                    runs=1, correct=sum(v == "correct" for v in items), findings=len(items),
                    used=len(records["used_in_a_finding"]), passages=len(records["reference_passages"]),
                    against=len(records["competing_used"]), competing=len(records["competing"]),
                    links=len(records["citation_links"]), wanted=records["citation_links_wanted"],
                    refused=records["rejected"], published=records["findings"],
                )  # fmt: skip
                verdicts = [s.get("verdict") for s in _list(r.get("support"))]
                c.update(doubted=sum(v != "supported" for v in verdicts), read=len(verdicts))
    return [
        {
            "where": where, "system": strategy, "runs": c["runs"],
            "findings covered": share(c["correct"], c["findings"]),
            "reference passages used": share(c["used"], c["passages"]),
            "competing passages used": share(c["against"], c["competing"]),
            "citation links followed": share(c["links"], c["wanted"]),
            "published findings a second reader fully supports": share(c["read"] - c["doubted"], c["read"]),
        }
        for (where, strategy), c in sorted(total.items())
    ]  # fmt: skip


def _list(value: Any) -> list[Row]:
    if isinstance(value, dict):
        value = value.get("findings") or value.get("readings") or []
    return [v for v in value or [] if isinstance(v, dict)]


def verifier(folders: list[Path]) -> list[Row]:
    """Unsupported claims that were published unchanged / unsupported claims, and the other way round."""
    found = []
    for folder in folders:
        for path in sorted(folder.glob("verifier_dev*.json")):
            body = json.loads(path.read_text("utf-8"))
            counts: Counter[str] = Counter()
            for claim in body["claims"]:
                good, accepted = claim["publish"], outcome("LLM only", claim["checks"])
                counts["good" if good else "bad"] += 1
                counts["refused_good"] += good and accepted == "refused"
                counts["accepted_bad"] += not good and accepted == "accepted"
            found.append(
                {"where": folder.name, "false acceptance": share(counts["accepted_bad"], counts["bad"]),
                 "false rejection": share(counts["refused_good"], counts["good"])}
            )  # fmt: skip
    return found


# --- the report --------------------------------------------------------------------------------
METRICS: dict[str, tuple[str, str, Callable[[list[Run]], list[Row]]]] = {
    "plan errors": (
        "Task 1",
        "plans with a defect that code found when they arrived / plans made by a model",
        plan_errors,
    ),
    "redundant execution": (
        "Tasks 1 and 5",
        "tool calls that repeat the tool and the input of an earlier successful call of the same request, "
        "with no new record and no restart between them / tool calls",
        redundant,
    ),
    "tool selection accuracy": (
        "Task 1",
        "opened sources that the labels need / opened sources",
        tool_choice,
    ),
    "needed resources found": (
        "Tasks 1 and 2",
        "needed sources that were opened / needed sources (retrieval recall)",
        sources_found,
    ),
    "information retention": (
        "Task 2",
        "needed items in the first prompt, before any document is opened again / needed items "
        "(recall from memory alone)",
        retention,
    ),
    "retention of qualifications": (
        "Task 2",
        "the same, only for items that limit or weaken a position",
        lambda some: retention(some, True),
    ),
    "write precision": (
        "Task 2",
        "saved records whose quote stands in the named version of the source and that are no duplicates "
        "/ saved records with a source. Code decides, so it says nothing about how useful a record is",
        write_precision,
    ),
    "missed writes": (
        "Task 2",
        "tasks agreed at the meeting that no saved follow-up quotes / agreed tasks. Runs that start from the "
        "same history count once",
        missed_writes,
    ),
    "stale-fact errors in answers": (
        "Task 2",
        "answers that give a replaced value as the current one / answers whose labels hold such a value",
        stale_answers,
    ),
    "selective repair": (
        "Tasks 2 and 4",
        "records resting on a replaced version that no longer count as good / such records",
        repaired,
    ),
}
WHY_NOT = {
    "needed resources in the common cases": "The expected answers of the supplied cases may only be read by "
    "the supplied checker, so there is no checked list of needed sources for them.",
    "retention in Task 1 and in the common cases": "They start without earlier work.",
    "write precision for research claims": "Their quotes come from the library. They are checked by offsets, "
    "and the share a second reader supports is in the investigation table.",
    "uncertain verifier decisions as a rate": "The verifier must end with accept, narrow or refuse.",
    "final hearing-reminder runs": "The 19 traces of this case in the final Task 1 and ablation blocks are "
    "not in the repository, because the runs were left out when the results were collected. So no metric "
    "that needs a trace covers them.",
    "plan errors beyond code": "Code finds unknown tools and agents, circular or missing dependencies and "
    "empty plans. Nobody has judged by hand whether a valid plan was also a good one.",
}


def report(folders: list[Path]) -> Row:
    some = runs(folders)
    found: Row = {
        "label": "post-review: computed on 30 December 2026 from the saved runs; no score was changed",
        "folders": [f.name for f in folders],
        "metrics": {
            name: {"task": task, "definition": what, "rows": measure(some)}
            for name, (task, what, measure) in METRICS.items()
        },
    }
    found["lost from the context"] = lost_items(some)
    found["compression ratio"] = compression(some)
    found["workflow"] = workflow(folders)
    found["investigation"] = investigations(folders)
    found["claim verifier"] = verifier(folders)
    found["repeated cases"] = all_three(folders)
    found["prompt regressions"] = prompt_regressions(folders)
    found["evaluators"] = evaluators(folders)
    found["repeated calls"] = {r.name: again for r in some if (again := repeated_calls(r)[0])}
    found["not computed"] = WHY_NOT
    return found


def table(rows: list[Row]) -> str:
    if not rows:
        return "No saved run gives this number."
    names = [k for k in rows[0] if k not in {"count", "of"}]

    def show(value: Any) -> str:
        return ", ".join(map(str, value)) or "none" if isinstance(value, list) else str(value)

    lines = [f"| {' | '.join(names)} |", "|" + "---|" * len(names)]
    return "\n".join([*lines, *(f"| {' | '.join(show(r[n]) for n in names)} |" for r in rows)])


def as_text(found: Row) -> str:
    out = [
        "# Metrics that the first tables left out",
        "",
        f"Label: {found['label']}. Written by `uv run python -m eval.metrics`. The labels behind them were "
        "written by Claude and are unreviewed, except those of Task 4.",
    ]
    for name, body in found["metrics"].items():
        out += ["", f"## {name.capitalize()} ({body['task']})", "", f"Definition: {body['definition']}."]
        out += ["", table(body["rows"])]
    for name in (
        "lost from the context", "compression ratio", "workflow", "investigation", "claim verifier",
        "repeated cases", "prompt regressions", "evaluators",
    ):  # fmt: skip
        out += ["", f"## {name.capitalize()}", "", table(found[name])]
    out += ["", "## What cannot be computed, and why", ""]
    out += [f"- **{k}:** {v}" for k, v in found["not computed"].items()]
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--out", type=Path, default=RESULTS / "post-review" / "metrics.json")
    parser.add_argument("--folders", type=Path, nargs="*")
    args = parser.parse_args()
    folders = args.folders or sorted(p.parent for p in RESULTS.glob("*/manifest.json"))
    found = report([Path(f) for f in folders])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(found, ensure_ascii=False, indent=1) + "\n"
    args.out.write_text(text, "utf-8", newline="\n")
    args.out.with_suffix(".md").write_text(as_text(found), "utf-8", newline="\n")
    print(f"{len(runs(folders))} runs read; written to {args.out}")


if __name__ == "__main__":
    main()
