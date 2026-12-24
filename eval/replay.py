"""Scores a submitted run again, offline and without a key, and confirms its audit chain.

    vaidh replay RUN

RUN is a run under runs/ or in a bundle of results/. No model is called: where a scorer reads answers
with a model, the saved readings are scored again with the labels and the code of today. A score that
differs from the saved one is reported and is a failure.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vaidh import evidence
from vaidh.checks import bundle
from vaidh.core.db import Store

ROOT = Path(__file__).resolve().parents[1]
COMMON = ROOT / "VAIDH_Agentic_AI_Data_230" / "common"
STORY = COMMON.parent / "story"


@dataclass
class Report:
    lines: list[str] = field(default_factory=list)
    failed: bool = False

    def say(self, name: str, good: bool | None, text: str) -> None:
        self.failed |= good is False
        self.lines.append(f"{ {True: 'ok', False: 'DIFFERS', None: 'note'}[good]:<8} {name:<14} {text}")


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def replay(run: str) -> Report:
    folder = bundle.find_run(run, submitted=True)
    report = Report([f"{folder.relative_to(ROOT).as_posix() if folder.is_relative_to(ROOT) else folder}\n"])
    parent = folder.parents[1]
    whole = parent if (parent / "manifest.json").exists() else None
    if whole:
        changed = evidence.verify(whole)
        count = len(_read(whole / "manifest.json")["files"])
        text = f"{count} files are as they were exported" if not changed else f"changed: {', '.join(changed)}"
        report.say("Files", not changed, text)
    with tempfile.TemporaryDirectory(prefix="vaidh-replay-") as place:
        copy = Path(place) / folder.name
        copy.mkdir()
        if not (folder / "state.sqlite").exists():
            bundle.rebuild(folder, copy / "state.sqlite")
            for name in ("story.json", "snapshots"):
                if (folder / name).is_file():
                    (copy / name).write_bytes((folder / name).read_bytes())
        else:
            copy = folder
        store = Store(copy / "state.sqlite", folder.name, readonly=True)
        try:
            _chain(store, report)
            _receipts(store, report)
            living = store.one("SELECT 1 FROM sqlite_master WHERE name = 'run_state'")
            world = store.load_state("world") if living else None
        finally:
            store.close()
        if world and (folder / "story_check.json").exists():
            _story(folder, copy, report)
    if (folder / "result.json").exists():
        _common(folder, whole, report)
    if whole:
        _answers(folder.name, whole, report)
        _research(folder.name, whole, report)
    if not any("Score" in line for line in report.lines):
        report.say("Score", None, "this run has no saved score, so there is nothing to compare")
    return report


def _chain(store: Store, report: Report) -> None:
    broken, rows = store.verify_trace(), store.one("SELECT COUNT(*) AS n FROM trace")
    count = rows["n"] if rows else 0
    text = f"all {count} rows fit the hash chain" if broken is None else f"row {broken} does not fit"
    report.say("Audit chain", broken is None and count > 0, text)


def _receipts(store: Store, report: Report) -> None:
    bare = store.all(
        "SELECT action_id FROM ledger l WHERE NOT EXISTS (SELECT 1 FROM approvals a WHERE "
        "a.approval_id = l.approval_id AND a.action_id = l.action_id AND a.payload_hash = l.payload_hash)"
    )
    effects = [
        row["action_id"]
        for table in ("tasks", "calendar", "outbox")
        for row in store.all(f"SELECT action_id FROM {table} WHERE origin = 'action'")  # noqa: S608
    ]
    receipts = [row["action_id"] for row in store.all("SELECT action_id FROM ledger")]
    good = not bare and sorted(effects) == sorted(receipts)
    text = (
        f"{len(effects)} effects, {len(receipts)} receipts, {len(receipts) - len(bare)} with their approval"
    )
    report.say("Effects", good, text)


def _story(folder: Path, copy: Path, report: Report) -> None:
    if not STORY.exists():
        report.say("Score", None, "the data folder is not here, so the story check cannot run")
        return
    command = [sys.executable, "-m", "eval.story_check", str(copy), "--story", str(STORY), "--json"]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    try:
        now, saved = json.loads(done.stdout), _read(folder / "story_check.json")
    except json.JSONDecodeError:
        report.say("Score", False, "the story check could not run: " + done.stderr.strip()[-200:])
        return
    results = [{line["check"]: line["passed"] for line in _checks(x)} for x in (saved, now)]
    passed = sum(results[1].values())
    differ = [name for name in results[0] if results[1].get(name) != results[0][name]]
    text = f"story check: {passed} of {len(results[1])} pass, saved {sum(results[0].values())}"
    report.say("Score", not differ, text + (f"; different: {', '.join(differ)}" if differ else ""))


def _checks(found: Any) -> list[dict[str, Any]]:
    return found if isinstance(found, list) else found.get("checks") or found.get("lines") or []


def _common(folder: Path, whole: Path | None, report: Report) -> None:
    """The supplied checker, unchanged, with an agent that only prints the saved result."""
    index = _read(whole / "checks.json") if whole and (whole / "checks.json").exists() else []
    saved = next((row for row in index if row["run"] == folder.name), None)
    if saved is None:
        return
    if not COMMON.exists():
        report.say("Score", None, "the data folder is not here, so the supplied checker cannot run")
        return
    result = _read(folder / "result.json")
    if "trace" not in result:  # an export keeps the trace once, in its own file
        lines = (folder / "trace.jsonl").read_text(encoding="utf-8").splitlines()
        result["trace"] = [json.loads(line) for line in lines]
    with tempfile.TemporaryDirectory(prefix="vaidh-replay-") as place:
        answer, out = Path(place) / "answer.json", Path(place) / "out.json"
        answer.write_text(json.dumps(result), encoding="utf-8")
        agent = [sys.executable, "-c", f"print(open({str(answer)!r}, encoding='utf-8').read())"]
        command = [sys.executable, "check.py", "--output", str(out), "--only", saved["case_id"], "--agent"]
        subprocess.run([*command, *agent], cwd=COMMON, capture_output=True, check=True)
        now = _read(out)[0]
    same = (now["passed"], now.get("failed_checks")) == (saved["passed"], saved["failed_checks"])
    word = "PASS" if now["passed"] else f"FAIL on {', '.join(now.get('failed_checks') or ['an error'])}"
    text = f"supplied checker on {saved['case_id']}: {word}, saved {'PASS' if saved['passed'] else 'FAIL'}"
    report.say("Score", same, text)


def _answers(run: str, whole: Path, report: Report) -> None:
    from eval.cases import all_cases
    from eval.score import majority, score

    for path in sorted(whole.glob("*_scored.json")):
        found = _read(path)
        for attempt in found.get("attempts", []) if isinstance(found, dict) else []:
            if attempt.get("run") != run or not attempt.get("extracted"):
                continue
            case = all_cases(found.get("labels_version", 1))[attempt["case"]]
            readings = [score(case, f, attempt["observed"], attempt["answer"]) for f in attempt["extracted"]]
            _compare(attempt["score"], majority(readings), path.name, attempt["case"], report)


def _compare(saved: dict[str, Any], now: dict[str, Any], where: str, case: str, report: Report) -> None:
    keys = [k for k in ("items", "broken_checks") if k in saved]
    good = sum(v == "correct" for v in now["items"].values())
    same = all(saved[k] == now[k] for k in keys)
    text = f"{case}: {good} of {len(now['items'])} correct"
    report.say("Score", same, f"{text}, {'as' if same else 'not as'} saved in {where}")


def _research(run: str, whole: Path, report: Report) -> None:
    from eval.research_score import LABELS, agree, compare, full_report
    from vaidh.core.models import digest

    labels = _read(LABELS)
    answers = {
        line["run"]: line["result"]
        for path in whole.glob("*.json")
        for line in _lines_of(path)
        if isinstance(line.get("result"), dict)
    }
    for path in sorted(whole.glob("*research_scored.json")):
        found = _read(path)
        for row in found["runs"]:
            if row["run"] != run or not row.get("scored") or run not in answers:
                continue
            if found["labels_sha256"] != digest(LABELS.read_text("utf-8")):
                report.say("Score", None, f"{path.name} used another version of the labels")
                continue
            texts = {"answer": answers[run]["answer"], "report": full_report(answers[run])}
            for part, text in texts.items():
                forms = [compare(row["question"], f, text, labels) for f in row[part]["forms"]]
                _compare(row[part], agree(forms), path.name, f"{row['question']} {part}", report)


def _lines_of(path: Path) -> list[dict[str, Any]]:
    found = _read(path)
    return [x for x in found if isinstance(x, dict) and "run" in x] if isinstance(found, list) else []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    args = parser.parse_args()
    try:
        report = replay(args.run)
    except bundle.NoRun as error:
        print(error, file=sys.stderr)
        return 2
    print("\n".join(report.lines))
    print("\nDifferent from what was submitted." if report.failed else "\nThe same as submitted.")
    return 1 if report.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
