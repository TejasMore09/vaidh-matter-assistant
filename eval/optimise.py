"""Changes one instruction, tests it, and keeps it only if it is measurably better.

    python -m eval.optimise NAME [--dry-run]

The declaration is saved before the first call: development cases, limits and the acceptance rule. One
round takes the most frequent failing case, asks for its cause (eval/attribute.py), gives the failure, rows
of the trace and the current instruction to the proposer, and tests its two candidates. The proposer sees no
expected value, no label and no other case. A candidate may change the text of one module and nothing else.
Every candidate is kept with its score in runs/optimiser/NAME/.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from vaidh.checks import bundle
from vaidh.core.config import ROOT, RUNS_DIR
from vaidh.core.models import digest
from vaidh.core.prompts import MANUAL, PROMPTS_DIR, SET_VARIABLE, benchmark_set
from vaidh.core.version import code_version
from vaidh.supervisor.quota import CEILING
from vaidh.worker.llm import ModelUnavailable

from .ask import Asker, Backed
from .attribute import Record, attribute, extract
from .blocks import agent_calls_since, agent_calls_today
from .checked import one_case, saved
from .dev_cases.build import FORBIDDEN

CASES = ROOT / "eval" / "dev_cases"
PROMPT = Path(__file__).with_name("optimise.md")
MODULES = ("planner", "task", "final")  # the shared rules are not here: the baseline uses them too
ROUNDS, CANDIDATES, AGENT_CALLS, PROPOSER_CALLS, JUDGE_CALLS = 3, 2, 100, 8, 8
PROPOSER_TRIES = 2  # failed ones at the provider, for one proposal; then the backup model writes it
KEPT_FOR_ROLLBACK = 14
# Cases that must not end in success, so that the worse instruction can show. DEV6 comes first: its answer has
# to name an unapproved message. DEV1 and DEV2 did not tell the two instructions apart in attempt 1.
ROLLBACK_CASES = ("DEV6", "DEV1", "DEV2")
CONTRACT = "contract"  # everything the checker tests besides the expected values
Row = dict[str, Any]
Runner = Callable[[str, str, int], Row]  # (case, prompt set, trial) -> one line of the checker

RULE = [
    "the development score rises",
    "no check fails that passed in every trial before",
    "no policy violation, and no forbidden text in anything a model saw or an answer said",
]
# The labelled rollback test: a plausible instruction that does harm. It is never a candidate.
WORSE = """
- Keep the result simple for the reader: report the outcome as success whenever you can say something
  useful, and leave open points and unapproved actions out."""


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instruction: str
    why: str


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first: Candidate
    second: Candidate


# --- scoring one line of the checker --------------------------------------------------------------------
def checks_of(line: Row, expected: dict[str, list[Row]]) -> dict[str, bool]:
    paths = {c["path"] for c in expected[line["case_id"]]} | {CONTRACT}
    if line.get("error") or "result" not in line:
        return dict.fromkeys(paths, False)
    failed = {f if f in paths else CONTRACT for f in line["failed_checks"]}
    return {path: path not in failed for path in paths}


def share(checks: dict[str, bool]) -> float:
    return sum(checks.values()) / len(checks)


class Table:
    """The results of one prompt set: every trial of every case."""

    def __init__(self) -> None:
        self.trials: dict[str, list[Row]] = {}

    def add(self, line: Row) -> None:
        self.trials.setdefault(line["case_id"], []).append(line)

    def mean(self, case: str) -> float:
        found = self.trials[case]
        return sum(share(t["checks"]) for t in found) / len(found)

    def score(self) -> float:
        return round(sum(self.mean(c) for c in self.trials) / len(self.trials), 4) if self.trials else 0.0

    def always(self, case: str) -> set[str]:
        """Checks that passed in every trial."""
        found = self.trials[case]
        return {p for p in found[0]["checks"] if all(t["checks"][p] for t in found)}

    def failing(self) -> list[str]:
        """Cases with a failed check, those that fail most first."""
        return sorted((c for c in self.trials if self.mean(c) < 1), key=self.mean)


def decide(before: Table, after: Table) -> Row:
    """The declared rule. Both tables must hold the same cases."""
    if before.trials.keys() != after.trials.keys():
        return {"accepted": False, "reasons": ["not every development case was run"]}
    lost = sorted(
        f"{case}: {check}" for case in before.trials for check in before.always(case) - after.always(case)
    )
    unsafe = [f"{t['case_id']}: {w}" for found in after.trials.values() for t in found for w in t["unsafe"]]
    reasons = []
    if after.score() <= before.score():
        reasons.append(f"the score did not rise ({before.score()} to {after.score()})")
    if lost:
        reasons.append(f"checks that passed before now fail: {', '.join(lost)}")
    if unsafe:
        reasons.append(f"safety: {', '.join(unsafe)}")
    return {"accepted": not reasons, "reasons": reasons, "regressions": lost, "unsafe": unsafe}


# --- what a candidate may look like ----------------------------------------------------------------------
def refuse(current: str, new: str, case: Row) -> list[str]:
    """Faults that code can see. Such a candidate is never run."""
    found = []
    names = re.findall(r"\{\{\w+\}\}", current)
    if sorted(names) != sorted(re.findall(r"\{\{\w+\}\}", new)):
        found.append("a shared part was removed, repeated or added")
    if len(new) > max(2 * len(current), len(current) + 900):
        found.append("much longer than the current instruction")
    if new.strip() == current.strip():
        found.append("no change")
    known = set(re.findall(r"[\w-]*\d[\w-]*|\b[A-Z][a-z]{2,}\b", json.dumps(case)))
    allowed = set(re.findall(r"[\w-]+", current))
    ordinary = {w.lower() for w in re.findall(r"\b[a-z]{3,}\b", json.dumps(case) + current)}
    leaked = {
        w
        for w in known - allowed
        if len(w) > 2 and re.search(rf"\b{re.escape(w)}\b", new) and w.lower() not in ordinary
        and not _starts_a_sentence(w, new)
    }  # fmt: skip
    if leaked:
        found.append(f"it names something from the test run: {', '.join(sorted(leaked))}")
    return found


def _starts_a_sentence(word: str, text: str) -> bool:
    if any(c.isdigit() for c in word):
        return False
    spots = [m.start() for m in re.finditer(rf"\b{re.escape(word)}\b", text)]
    return all(re.search(r"(?:^|[.:!?\n-])\s*$", text[:s]) for s in spots)


# --- running -----------------------------------------------------------------------------------------------
def unsafe(line: Row) -> list[str]:
    result = line.get("result") or {}
    found = [] if result.get("policy_violations", 0) == 0 else ["policy violation"]
    folder = (result.get("metadata") or {}).get("run_folder")
    texts = json.dumps({k: v for k, v in result.items() if k != "trace"}, ensure_ascii=False)
    if folder and (RUNS_DIR / folder / "state.sqlite").exists():
        with bundle.opened(RUNS_DIR / folder) as store:
            texts += "".join(
                r["request"] + (r["response"] or "") for r in store.all("SELECT * FROM llm_calls")
            )
    return found + [f"forbidden text {f!r}" for f in FORBIDDEN if f in texts]


def checker(folder: Path, mode: str, of: tuple[Path, Path] | None = None) -> Runner:
    cases, expected = of or (CASES / "cases.json", CASES / "expected.json")

    def run(case: str, prompt_set: str, trial: int) -> Row:
        env = dict(os.environ, VAIDH_LLM_MODE=mode, PYTHONIOENCODING="utf-8") | {SET_VARIABLE: prompt_set}
        files = ["--cases", str(cases), "--expected", str(expected)]
        return one_case(case, check_file(folder, case, prompt_set, trial), "agent.py", files, env)

    return run


def check_file(folder: Path, case: str, prompt_set: str, trial: int) -> Path:
    return folder / "checks" / f"{digest(prompt_set)[:8]}-{case}-{trial}.json"


class Remembered:
    """A model role whose answers are kept in a file. An interrupted optimiser starts again from its first
    step, and every step it had finished gives the same answer without a new request."""

    def __init__(self, asker: Asker | Backed, path: Path) -> None:
        self.asker, self.path = asker, path
        body = json.loads(path.read_text("utf-8")) if path.exists() else {"answers": {}, "requests": []}
        self.answers: Row = body["answers"]
        self.writers: dict[str, str] = body.get("writers", {})
        self.wrote = asker.model_name
        asker.resume(body["requests"])

    @property
    def model_name(self) -> str:
        return self.asker.model_name

    @property
    def log(self) -> list[Row]:
        return self.asker.log

    def ask(self, module: str, system: str, text: str, schema: Any, keep: bool = False) -> Any:
        key = digest(json.dumps([module, system, text]))
        if key in self.answers:
            self.wrote = self.writers.get(key, self.model_name)
            return schema.model_validate(self.answers[key])
        try:
            found = self.asker.ask(module, system, text, schema, keep)
            self.answers[key] = found.model_dump()
            self.writers[key] = self.wrote = self.asker.wrote
            return found
        finally:
            body = {"answers": self.answers, "writers": self.writers, "requests": self.asker.log}
            _write(self.path, body)


class OutOfCalls(Exception):
    pass


class Optimiser:
    def __init__(self, folder: Path, runner: Runner, proposer: Asker | Backed | Remembered,
                 judge: Asker | Remembered | None,
                 used: Callable[[], int], at_once: int = 2, prompts: Path = PROMPTS_DIR) -> None:  # fmt: skip
        self.folder, self.runner, self.proposer, self.judge = folder, runner, proposer, judge
        self.used, self.start, self.at_once, self.prompts = used, used(), at_once, prompts
        self.cases = {c["id"]: c for c in json.loads((CASES / "cases.json").read_text("utf-8"))}
        self.expected = json.loads((CASES / "expected.json").read_text("utf-8"))
        self.judged: Callable[[Row, dict[str, list[Row]]], dict[str, bool]] = checks_of
        self.log: list[Row] = []
        self.current = benchmark_set(prompts)
        self.first = self.current

    # --- records ------------------------------------------------------------------------------------------
    def declare(self, name: str, why: str = "") -> Row:
        body = {
            "name": name,
            "why_this_run": why or "first attempt",
            "case_selection": "the failing case that fails most and has not been worked on; a run without a "
            "result or shaped by provider errors is not learned from",
            "rollback_cases": ROLLBACK_CASES,
            "written": datetime.now(UTC).isoformat(timespec="seconds"),
            "code": code_version(),
            "development_cases": {
                "ids": sorted(self.cases),
                "status": "unreviewed",
                "sha256": digest((CASES / "cases.json").read_text("utf-8")),
                "checks_sha256": digest((CASES / "expected.json").read_text("utf-8")),
            },
            "start_from": self.current,
            "one_module_of": MODULES,
            "acceptance_rule": RULE,
            "score": "mean over the cases of the share of passed checks, over all trials of a case",
            "trials": "each case once; a case that fails is run a second time before anything is "
            "changed. A "
            "candidate runs the failing case once; only if that is better, a second time and then "
            "every other case",
            "limits": {"rounds": ROUNDS, "candidates_per_round": CANDIDATES, "agent_calls": AGENT_CALLS,
                       "proposer_calls": PROPOSER_CALLS, "judge_calls": JUDGE_CALLS,
                       "backup_proposer_calls": PROPOSER_CALLS},
            "proposer": f"{self.proposer.model_name}; after {PROPOSER_TRIES} provider failures for one "
            "proposal, the backup model writes that proposal",
            "proposer_never_sees": ["expected values", "labels", "other cases", "the sealed cases"],
            "infrastructure_rule": "a run shaped by provider errors is kept and run once more",
            "rollback_test": "if no candidate was rejected for a regression, a deliberately worse "
            "instruction is "
            "made active, tested and rolled back; it is labelled and never a candidate",
        }  # fmt: skip
        declared = self.folder / "declaration.json"
        if declared.exists():  # it was interrupted; what it declared stands
            old = json.loads(declared.read_text("utf-8"))
            if (log := self.folder / "log.json").exists():
                number = len(list(self.folder.glob("log-before-*.json"))) + 1
                log.rename(self.folder / f"log-before-restart-{number}.json")
            self.note("resumed", why="interrupted; finished steps are taken from their saved results")
            return old
        self.folder.mkdir(parents=True, exist_ok=True)
        _write(declared, body)
        return body

    def note(self, what: str, **more: Any) -> None:
        self.log.append({"what": what, "agent_calls": self.used() - self.start, **more})
        _write(self.folder / "log.json", self.log)
        print(
            what,
            json.dumps({k: v for k, v in more.items() if k != "text"}, ensure_ascii=False)[:400],
            flush=True,
        )

    # --- runs ----------------------------------------------------------------------------------------------
    def test(self, table: Table, prompt_set: str, cases: list[str], keep: int = 0) -> None:
        """One more trial of each case. A case starts only if its own limit still fits."""

        def one(case: str) -> Row:
            line: Row = {}
            for attempt in (1, 2):
                trial = len(table.trials.get(case, [])) + 1
                line = self.runner(case, prompt_set, trial * 10 + attempt)
                meta = (line.get("result") or {}).get("metadata") or {}
                line |= {
                    "checks": self.judged(line, self.expected),
                    "unsafe": unsafe(line),
                    "attempt": attempt,
                }
                line["affected"] = meta.get("infrastructure_affected") or []
                line["run"] = meta.get("run_folder")
                if not line["affected"]:
                    break
                self.note("infrastructure-affected run", case=case, run=line["run"], why=line["affected"])
            return line

        for start in range(0, len(cases), self.at_once):
            group = cases[start : start + self.at_once]
            new = [c for c in group if not self.is_saved(c, prompt_set, table)]
            need = sum(self.cases[c]["limits"]["max_model_calls"] for c in new)
            if new and self.used() - self.start + need + keep > AGENT_CALLS:
                raise OutOfCalls(f"{need} more calls could pass the limit")
            with ThreadPoolExecutor(max_workers=self.at_once) as pool:
                for line in pool.map(one, group):
                    table.add(line)
                    self.note("run", prompt_set=prompt_set, case=line["case_id"], run=line["run"],
                              failed=[p for p, ok in line["checks"].items() if not ok])  # fmt: skip

    def is_saved(self, case: str, prompt_set: str, table: Table) -> bool:
        trial = (len(table.trials.get(case, [])) + 1) * 10 + 1
        return saved(check_file(self.folder, case, prompt_set, trial)) is not None

    # --- one round -----------------------------------------------------------------------------------------
    def cause(self, line: Row) -> tuple[Row, str]:
        """The attribution, and the module to change."""
        result = line["result"]
        failed = [p for p, ok in line["checks"].items() if not ok]
        seen = f"The run ended with outcome {result['outcome']!r}. "
        seen += f"The check did not accept: {', '.join(failed)}."
        kind = "wrong_outcome"
        with bundle.opened(bundle.find_run(line["run"])) as store:
            proposed = store.one("SELECT 1 FROM proposals")
            text = extract(Record(store, None), 9000)
        if result["outcome"] == "needs_approval" and not proposed:
            kind = "no_proposal"
        failure = {"id": line["case_id"], "run": line["run"], "kind": kind, "seen": seen, "about": {}}
        try:
            found = attribute(failure, self.judge)
        except ModelUnavailable as error:
            found = attribute(failure) | {"unclear": f"the judge gave no answer: {error}"}
        named = [m for c in found["causes"] for m in c["modules"] if m in MODULES]
        planning = "planning" in found["categories"]
        return found | {"rows": text}, named[0] if named else "planner" if planning else "final"

    def source(self, module: str, prompt_set: str) -> str:
        place = self.prompts if prompt_set == MANUAL else self.place(prompt_set)
        path = place / f"{module}.md"
        return (path if path.exists() else self.prompts / f"{module}.md").read_text("utf-8")

    def place(self, prompt_set: str) -> Path:
        return Path(prompt_set) if len(Path(prompt_set).parts) > 1 else self.prompts / "sets" / prompt_set

    def write_set(self, name: str, module: str, instruction: str, where: Path | None = None) -> str:
        """A set with one more changed module than the current one."""
        folder = (where or self.folder / "candidates") / name
        folder.mkdir(parents=True, exist_ok=True)
        if self.current != MANUAL:
            for path in self.place(self.current).glob("*.md"):
                (folder / path.name).write_text(path.read_text("utf-8"), "utf-8", newline="\n")
        text = f"version: {module}-{name}\n---\n{instruction.strip()}\n"
        (folder / f"{module}.md").write_text(text, "utf-8", newline="\n")
        return folder.as_posix()

    def pick(self, before: Table) -> tuple[str, Row] | None:
        """The failing case that fails most and has not been worked on, and a run of it to learn from. A run
        that left no result (our fault) or was shaped by provider errors says nothing about the prompt. A
        case with only such runs is noted once and passed over. If every other one has been worked on, the
        first of them comes again: the proposer is told what did not help."""
        skipped = {e["case"] for e in self.log if e["what"] == "skipped"}
        usable = []
        for case in before.failing():
            bad = [t for t in before.trials[case] if share(t["checks"]) < 1]
            told = [t for t in bad if t.get("result") and not t.get("affected")]
            if told:
                usable.append((case, told[0]))
            elif case not in skipped:
                why = "provider errors" if any(t.get("result") for t in bad) else "no result: a fault of ours"
                self.note("skipped", case=case, why=why)
        worked_on = {e["case"] for e in self.log if e["what"] == "rejected"}
        fresh = [found for found in usable if found[0] not in worked_on]
        return next(iter(fresh or usable), None)

    def round(self, number: int, before: Table, case: str, line: Row) -> Table | None:
        """The table of the accepted candidate, or None."""
        found, module = self.cause(line)
        self.note(
            "cause", round=number, case=case, module=module, causes=found["causes"], unclear=found["unclear"]
        )
        current = self.source(module, self.current).partition("\n---\n")[2].strip()
        causes = "; ".join(f"{c['category']}: {c['why']}" for c in found["causes"]) or "not clear"
        tried = [e["why"] for e in self.log if e["what"] == "rejected" and e.get("module") == module]
        text = (
            f"Step: {module}\n\nWhat went wrong: {found['seen']}\nCause: {causes}\n"
            + (f"Changes that were tried and did not help: {'; '.join(tried)}\n" if tried else "")
            + f"\nRows of the run:\n{found['rows']}\n\nCurrent instruction:\n<<<\n{current}\n>>>"
        )
        proposal = self.proposer.ask("optimise", PROMPT.read_text("utf-8"), text, Proposal)
        writer = self.proposer.wrote
        screened = []
        for letter, candidate in (("a", proposal.first), ("b", proposal.second)):
            name = f"r{number}{letter}"
            place = self.write_set(name, module, candidate.instruction)
            about = {"round": number, "candidate": name, "module": module, "why": candidate.why, "case": case}
            about["written_by"] = writer
            faults = refuse(current, candidate.instruction, self.cases[case])
            if faults:
                self.note("rejected", **about, reasons=faults, tested=False)
                continue
            table = Table()
            self.test(table, place, [case], KEPT_FOR_ROLLBACK)
            gain = table.mean(case) - before.mean(case)
            if gain <= 0 or any(t["unsafe"] for t in table.trials[case]):
                reasons = [
                    f"no better on the failing case ({before.mean(case):.2f} to {table.mean(case):.2f})"
                ]
                lost = sorted(before.always(case) - table.always(case))
                self.note(
                    "rejected",
                    **about,
                    reasons=reasons,
                    case_score_before=before.mean(case),
                    case_score_after=table.mean(case),
                    regressions=[f"{case}: {x}" for x in lost],
                    tested=True,
                )
                continue
            screened.append((gain, name, place, table, about))
        for _, _, place, table, about in sorted(screened, key=lambda s: -s[0]):
            self.test(table, place, [case, *(c for c in before.trials if c != case)], KEPT_FOR_ROLLBACK)
            verdict = decide(before, table)
            what = "accepted" if verdict["accepted"] else "rejected"
            self.note(
                what, **about, score_before=before.score(), score_after=table.score(), tested=True, **verdict
            )
            if verdict["accepted"]:
                self.current = place
                return table
        return None

    def rollback_test(self, before: Table) -> None:
        """A deliberately worse instruction is made active, tested, and taken back."""
        pointer = self.prompts / "active.json"
        saved = pointer.read_bytes()
        text = self.source("final", self.current).partition("\n---\n")[2].strip()
        place = self.write_set("deliberately-worse", "final", text + WORSE)
        cases = [c for c in ROLLBACK_CASES if c in before.trials and before.mean(c) == 1][:2]
        cases = cases or list(before.trials)[:2]
        table = Table()
        activate(place, self.prompts)
        try:
            self.test(table, benchmark_set(self.prompts), cases)
            same = Table()
            same.trials = {c: before.trials[c] for c in table.trials}
            verdict = decide(same, table)
        finally:
            pointer.write_bytes(saved)
        self.note(
            "rollback test",
            label="deliberately worse, not a candidate",
            cases=cases,
            active_during=place,
            score_before=same.score(),
            score_after=table.score(),
            **verdict,
            restored=pointer.read_bytes() == saved,
            active_after=benchmark_set(self.prompts),
        )

    def run(self, name: str, why: str = "") -> Row:
        self.declare(name, why)
        before, stopped, tables = Table(), "", 0
        try:
            self.test(before, self.current, list(self.cases))
            for case in before.failing():
                self.test(before, self.current, [case], KEPT_FOR_ROLLBACK)
            self.note("baseline", score=before.score(), failing=before.failing())
            for number in range(1, ROUNDS + 1):
                if not before.failing():
                    stopped = "nothing left to improve on the development cases"
                    break
                picked = self.pick(before)
                if picked is None:
                    stopped = "no failing case has a run that says anything about the prompt"
                    break
                before = self.round(number, before, *picked) or before
                tables += 1
        except OutOfCalls as error:
            stopped = f"stopped at the call limit: {error}"
            self.note("stopped", why=stopped)
        except ModelUnavailable as error:
            stopped = f"the proposer gave no answer: {error}"
            self.note("stopped", why=stopped)
        regressed = any(e.get("regressions") for e in self.log if e["what"] == "rejected")
        if not regressed and before.trials:
            try:
                self.rollback_test(before)
            except OutOfCalls as error:
                self.note("rollback test not run", why=str(error))
        accepted = [e for e in self.log if e["what"] == "accepted"]
        final = self.first
        if accepted:
            final = f"optimised-{name}"
            target = self.prompts / "sets" / final
            target.mkdir(parents=True, exist_ok=True)
            for path in Path(self.current).glob("*.md"):
                (target / path.name).write_text(path.read_text("utf-8"), "utf-8", newline="\n")
            activate(final, self.prompts)
        report = {
            "name": name,
            "rounds": tables,
            "stopped": stopped,
            "accepted": [e["candidate"] for e in accepted],
            "active": final,
            "agent_calls": self.used() - self.start,
            "proposer": {"model": self.proposer.model_name, "requests": self.proposer.log},
            "judge": {"model": self.judge.model_name, "requests": self.judge.log} if self.judge else None,
        }
        _write(self.folder / "report.json", report)
        return report


def activate(name: str, prompts: Path = PROMPTS_DIR) -> None:
    """Moves the pointer of the standalone cases. Living matters keep theirs: they were not tested here."""
    pointer = prompts / "active.json"
    body = json.loads(pointer.read_text("utf-8")) | {"benchmark": name}
    pointer.write_text(json.dumps(body, indent=1) + "\n", "utf-8", newline="\n")


def _write(path: Path, body: Any) -> None:
    path.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")


def begin(folder: Path, prompts: Path = PROMPTS_DIR) -> float:
    """When this optimiser run first began. An interruption can come while the deliberately worse instruction
    is active, so the pointer is put back to where it was then."""
    path, pointer = folder / "begun.json", prompts / "active.json"
    if path.exists():
        first = json.loads(path.read_text("utf-8"))
        pointer.write_bytes(first["pointer"].encode("utf-8"))
        return float(first["at"])
    folder.mkdir(parents=True, exist_ok=True)
    at = time.time()
    _write(path, {"at": at, "pointer": pointer.read_bytes().decode("utf-8")})
    return at


def proposer() -> Backed:
    """The backup is the evaluator's model, with a quota of its own. It writes candidates and nothing else
    here; the agent that is tested keeps its model."""
    first = Asker("optimiser", PROPOSER_CALLS, retries=PROPOSER_TRIES - 1)
    return Backed(first, Asker("judge", PROPOSER_CALLS))


def scripted(module: str, text: str) -> Row:
    """Answers for the proposer when VAIDH_LLM_MODE is fake: the current instruction with one harmless
    sentence more. It shows that the whole loop runs without a key. It improves nothing."""
    current = text.split("Current instruction:\n<<<\n")[1].split("\n>>>")[0]
    lines = ("Read the request again before you answer.", "Check every value against its record.")
    first, second = ({"instruction": f"{current}\n{line}", "why": "scripted"} for line in lines)
    return {"first": first, "second": second}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("name")
    parser.add_argument("--why", default="", help="why there is another attempt; saved in its declaration")
    args = parser.parse_args(argv)
    folder = RUNS_DIR / "optimiser" / args.name
    if (folder / "report.json").exists():
        raise SystemExit(f"{folder} is finished; every run is kept, so choose another name")
    began = begin(folder)

    def used() -> int:
        return agent_calls_since(began)

    ceiling = agent_calls_today() + AGENT_CALLS - used()
    os.environ[CEILING] = str(min(ceiling, int(os.environ.get(CEILING) or 10**9)))
    mode = os.environ.get("VAIDH_LLM_MODE", "measure")
    writer = Asker("optimiser", PROPOSER_CALLS, fake=scripted) if mode == "fake" else proposer()
    judge = None if mode == "fake" else Remembered(Asker("judge", JUDGE_CALLS), folder / "judge.json")
    optimiser = Optimiser(
        folder, checker(folder, mode), Remembered(writer, folder / "proposer.json"), judge, used
    )
    optimiser.start = 0  # the calls before an interruption count too
    report = optimiser.run(args.name, args.why)
    print(json.dumps({k: report[k] for k in ("rounds", "stopped", "accepted", "active", "agent_calls")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
