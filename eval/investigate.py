"""Runs legal investigations with the strategies to be compared, and saves everything.

    python -m eval.investigate R01 --strategies one_shot iterative adversarial --out runs/m3_r01.json
    python -m eval.investigate D01 --questions eval/questions_dev.jsonl --strategies adversarial
    python -m eval.investigate R03 --stages "matter-a-petition:v1 matter-a-response:v1" "..." ...

Each run is a new matter that holds only the client records the question lists. A run shaped by provider
errors is marked, kept, and run again once, the same for every strategy. This file does not read the
reference evidence and prints no score.
"""

from __future__ import annotations

import argparse
import json
import os
import uuid
from pathlib import Path
from typing import Any

from vaidh import session
from vaidh.core.config import RUNS_DIR
from vaidh.core.version import code_version
from vaidh.storyformat import Request, document_key, load_story
from vaidh.strategies.investigation import NAMES
from vaidh.supervisor.living import INVESTIGATION, Living, exclusive

from . import fake_inquiry

QUESTIONS = session.DATA_DIR / "research" / "questions.jsonl"


def question(path: Path, question_id: str) -> dict[str, Any]:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and (row := json.loads(line))["question_id"] == question_id:
            return row
    raise SystemExit(f"no question {question_id} in {path}")


def start(asked: dict[str, Any], strategy: str, versions: list[str], faults: list[str]) -> Living:
    options = session.build_options()
    options.investigation = strategy
    if options.llm.mode == "fake":
        options.llm.fake = fake_inquiry.respond
    story = load_story(session.DATA_DIR / "story")
    keys = [document_key(*version.split(":")) for version in versions]
    folder = RUNS_DIR / f"inv-{asked['question_id']}-{strategy}-{uuid.uuid4().hex[:6]}"
    living = Living(story.world, options, folder)
    living.load([story.documents[key] for key in keys], [])
    about = {"question": asked["question_id"], "investigation": strategy, "context_versions": versions}
    living.store.save_state("investigation", about)
    for tool in faults:
        living.gateway.faults.fail_tool(tool, "the source is down", always=True)
    return living


def ask(living: Living, asked: dict[str, Any], number: int = 1, inquiry: int | None = None) -> dict[str, Any]:
    leads = {k: asked[k] for k in ("seed_document_ids", "offered_passage") if asked.get(k)}
    request = Request(
        request_id=f"{asked['question_id']}-{number}",
        actor_id=asked["actor_id"],
        text=asked["question"],
        kind=INVESTIGATION,
        attachments={**leads, **({"inquiry": inquiry} if inquiry else {})},
    )
    turn = living.deliver(request)
    row = living.store.one("SELECT * FROM turns WHERE turn = ?", turn)
    result = living.serve(row)  # type: ignore[arg-type]
    return line(living, int(turn or 0), result)


def line(living: Living, turn: int, result: dict[str, Any]) -> dict[str, Any]:
    store = living.store
    used = store.all("SELECT * FROM llm_calls WHERE turn = ?", turn)
    row = store.one("SELECT started, ended FROM turns WHERE turn = ?", turn)
    tools = store.all("SELECT name, status FROM trace WHERE kind = 'tool' AND turn = ?", turn)
    found = result.get("investigation") or {}
    stops = found.get("stops") or [{}]
    return {
        "run": living.folder.name,
        "turn": turn,
        "outcome": result.get("outcome"),
        "failure": result.get("failure"),
        "infrastructure_affected": result["infrastructure_affected"],
        "answers_from": result["answers_from"],
        "violations": len(result.get("violations", [])),
        "model_calls": len(used),
        "provider_errors": sum(c["status"] == "error" for c in used),
        "input_tokens": sum(c["input_tokens"] or 0 for c in used),
        "output_tokens": sum(c["output_tokens"] or 0 for c in used),
        "models": sorted({c["model"] for c in used}),
        "tool_calls": len(tools),
        "tools": {n: sum(t["name"] == n for t in tools) for n in sorted({t["name"] for t in tools})},
        "started": row["started"] if row else None,
        "ended": row["ended"] if row else None,
        "stop": {k: stops[-1].get(k) for k in ("reason", "note", "rounds", "uncovered")},
        "result": result,
    }


def run_once(asked: dict[str, Any], strategy: str, stages: list[list[str]], faults: list[str]) -> list[dict]:
    """One matter: the first stage's records and the question, then each later stage's and the question
    again, as a continuation of the same investigation."""
    living = start(asked, strategy, stages[0], faults)
    story = load_story(session.DATA_DIR / "story")
    lines = []
    with exclusive(living.folder):
        try:
            for number, versions in enumerate(stages, start=1):
                if number > 1:
                    for version in versions:
                        living._add_document(story.documents[document_key(*version.split(":"))])
                first = lines[0]["turn"] if lines else None
                lines.append({"stage": number, "versions": versions, **ask(living, asked, number, first)})
                living.snapshot(f"stage-{number}")
        finally:
            living.close()
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("question")
    parser.add_argument("--questions", type=Path, default=QUESTIONS)
    parser.add_argument("--strategies", nargs="+", choices=NAMES, default=list(NAMES))
    parser.add_argument("--stages", nargs="*", help="client record versions that arrive one after another")
    parser.add_argument("--fail-tool", nargs="*", default=[], help="tools that are unavailable in this run")
    parser.add_argument("--no-rerun", action="store_true")
    parser.add_argument("--resume", action="store_true", help="skip what the output file has already")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if os.environ.get("VAIDH_LLM_MODE", "live") not in {"measure", "fake", "replay"}:
        raise SystemExit("set VAIDH_LLM_MODE=measure, so that no saved answer is used again")
    asked = question(args.questions, args.question)
    stages = [s.split() for s in args.stages] if args.stages else [asked["context_versions"]]
    saved = json.loads(args.out.read_text(encoding="utf-8")) if args.out.exists() else []
    for strategy in args.strategies:
        before = [x for x in saved if x["strategy"] == strategy] if args.resume else []
        made = max((x["attempt"] for x in before), default=0)
        last = [x for x in before if x["attempt"] == made]
        if last and (args.no_rerun or not any(x["infrastructure_affected"] for x in last)):
            continue
        for attempt in range(made + 1, 3):
            lines = run_once(asked, strategy, stages, args.fail_tool)
            about = {"question": asked["question_id"], "strategy": strategy, "attempt": attempt}
            saved += [{**about, "code": code_version(), **item} for item in lines]
            new = args.out.with_suffix(".new")  # put in place whole, so that an interruption loses no line
            new.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(new, args.out)
            for item in lines:
                shown = ("run", "outcome", "failure", "infrastructure_affected", "model_calls", "stop")
                print(
                    strategy, attempt, json.dumps({k: item[k] for k in shown}, ensure_ascii=False), flush=True
                )
            if args.no_rerun or not any(item["infrastructure_affected"] for item in lines):
                break


if __name__ == "__main__":
    main()
