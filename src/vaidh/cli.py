"""The `vaidh` command."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, get_args

from vaidh.core.config import ROOT, LlmMode
from vaidh.core.guard import block_scoring_files
from vaidh.supervisor.faults import ALL_POINTS

STORY_DIR = ROOT / "VAIDH_Agentic_AI_Data_230" / "story"


def _options(args: argparse.Namespace) -> Any:
    from vaidh.session import build_options

    return build_options(
        args.strategy, args.memory, args.model, getattr(args, "workflow", None) or "adaptive"
    )


def _story_run(args: argparse.Namespace) -> int:
    from vaidh.session import story_run

    report = story_run(
        args.story,
        _options(args),
        until=args.until,
        resume=args.resume,
        windows=args.windows or bool(args.workflow),
        name=args.name,
    )
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report["status"] != "stalled" else 1


def _story_check(args: argparse.Namespace) -> int:
    """Runs in its own process, because scoring code never shares one with the system."""
    command = [sys.executable, "-m", "eval.story_check", args.run, "--story", str(args.story)]
    return subprocess.run([*command, *(["--json"] if args.json else [])], cwd=ROOT).returncode


def _ask(args: argparse.Namespace) -> int:
    from vaidh.session import ask

    result = ask(args.run, args.actor, args.text, args.request_id, _options(args))
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


def _forget(args: argparse.Namespace) -> int:
    from vaidh.session import desk, forget_memory, run_folder

    try:
        with desk(run_folder(args.run)) as living:
            print(json.dumps(forget_memory(living, args.actor, args.key), indent=1))
    except (KeyError, PermissionError) as error:
        raise SystemExit(f"not deleted: {error}") from None
    return 0


def _lessons(args: argparse.Namespace) -> int:
    from vaidh import lessons
    from vaidh.session import extract_lessons, try_lesson

    if args.action_name == "extract":
        found: Any = extract_lessons(args.run, _options(args), args.requests)
    elif args.action_name == "try":
        run, _, event_id = args.at.partition("@")
        found = try_lesson(args.number, run, event_id, args.story, _options(args), args.trials)
    else:
        found = lessons.load()
    print(json.dumps(found, ensure_ascii=False, indent=1))
    return 0


def _serve_waiting(args: argparse.Namespace) -> int:
    from vaidh.session import serve_waiting

    print(json.dumps(serve_waiting(args.run, _options(args)), ensure_ascii=False, indent=1))
    return 0


def _sandbox_serve(args: argparse.Namespace) -> int:
    from vaidh.sandbox import serve

    print(json.dumps(serve(args.run), ensure_ascii=False, indent=1))
    return 0


def _fuzz(args: argparse.Namespace) -> int:
    from vaidh.fuzz import fuzz

    found = fuzz(args.n, args.seed, args.steps, args.jobs)
    if args.out:
        args.out.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8", newline="\n")
    failure = found.pop("smallest_failure", None)
    print(json.dumps(found, indent=1))
    if failure:
        print(f"\nBroken rule: {failure['rule_that_broke']}\nSmallest sequence that breaks it:")
        for number, step in enumerate(failure["steps"], 1):
            print(f"  {number}. {step[0]} {', '.join(map(str, step[1:]))}")
        print(f"(history {failure['history']} of seed {found['seed']})")
    return 1 if failure else 0


def _doctor(args: argparse.Namespace) -> int:
    from vaidh.checks import doctor

    findings = list(doctor.examine(port=args.port))
    print(doctor.report(findings))
    return 1 if any(f.state == doctor.BAD for f in findings) else 0


def _try(args: argparse.Namespace) -> int:
    from vaidh.checks import trycase

    mode = "fake" if args.dry_run else os.environ.get("VAIDH_LLM_MODE", "live")
    if mode not in get_args(LlmMode):
        raise SystemExit(f"unknown VAIDH_LLM_MODE {mode!r}")
    try:
        case = trycase.read_case(args.case)
        found = trycase.run(case, args.strategy, mode, args.without, args.kill_at)  # type: ignore[arg-type]
    except trycase.BadCase as error:
        print(error, file=sys.stderr)
        return 2
    if args.dry_run:
        print(
            "Dry run: a rule-based stand-in answered, not a model. Its answers say nothing about quality.\n"
        )
    print(trycase.report(*found, args.kill_at))
    return 0


def _replay(args: argparse.Namespace) -> int:
    """Scoring runs in its own process, like the story check."""
    return subprocess.run([sys.executable, "-m", "eval.replay", args.run], cwd=ROOT, check=False).returncode


def _state(args: argparse.Namespace) -> int:
    from vaidh.checks import bundle, history

    try:
        with bundle.opened(bundle.find_run(args.run)) as store:
            print(history.show(store, args.at, args.actor, args.json))
    except (bundle.NoRun, history.NotThere) as error:
        print(error, file=sys.stderr)
        return 2
    return 0


def _insight(args: argparse.Namespace) -> int:
    from vaidh.checks import bundle, history
    from vaidh.insight import impact, missing

    try:
        with bundle.opened(bundle.find_run(args.run)) as store:
            scope = history.scope_of(store, args.actor)
            if args.command == "impact":
                name, _, version = args.document.partition(":")
                found = impact.change_impact(store, name, version or None, scope)
                text = impact.as_text(found)
            else:
                found = missing.missing_evidence(store, scope, args.inquiry)
                text = missing.as_text(found)
    except (bundle.NoRun, history.NotThere, impact.NoDocument) as error:
        print(error, file=sys.stderr)
        return 2
    print(json.dumps(found, ensure_ascii=False, indent=1) if args.json else text)
    return 0


def _golden(args: argparse.Namespace) -> int:
    # The labels live outside the package, and the package never imports them.
    return subprocess.run([sys.executable, "-m", "eval.golden_check"], cwd=ROOT, check=False).returncode


def _crash_matrix(args: argparse.Namespace) -> int:
    from vaidh import crash

    found = crash.matrix(args.jobs)
    failed = [c for c in found["cells"] if not c["ok"]]
    reached = [c for c in found["cells"] if c["reached"]]
    if args.out:
        args.out.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8", newline="\n")
        args.out.with_suffix(".md").write_text(crash.as_table(found), encoding="utf-8", newline="\n")
    print(crash.as_table(found))
    print(f"{len(found['cells'])} cells, {len(reached)} with a killed worker, {len(failed)} failed")
    return 1 if failed else 0


def _api(args: argparse.Namespace) -> int:
    import uvicorn

    from vaidh.api import create_app

    uvicorn.run(create_app(), host="127.0.0.1", port=args.port)
    return 0


def _parser() -> argparse.ArgumentParser:
    from vaidh import evidence

    parser = argparse.ArgumentParser(prog="vaidh")
    commands = parser.add_subparsers(dest="command", required=True)

    export = commands.add_parser("export-evidence", help="copy finished runs into results/")
    export.add_argument("name", help="folder name under results/")
    export.add_argument("--checker", type=Path, nargs="*", default=[], help="saved checker output files")
    export.add_argument("--run", nargs="*", default=[], help="run folders under runs/")
    export.add_argument("--include", type=Path, nargs="*", default=[], help="further result files to copy")
    export.add_argument("--label", choices=evidence.LABELS, required=True)
    export.add_argument("--note", default="")
    export.set_defaults(action=evidence.main_export)

    story = commands.add_parser("story", help="replay a staged story, or check a finished replay")
    actions = story.add_subparsers(dest="action_name", required=True)
    run = actions.add_parser("run")
    run.add_argument("--story", type=Path, default=STORY_DIR)
    _model_arguments(run)
    run.add_argument("--until", help="stop once this event has been applied and handled, such as E07")
    run.add_argument("--resume", metavar="RUN[@EVENT]", help="continue a run, or a copy of it from EVENT")
    run.add_argument(
        "--windows", action="store_true", help="open the observation windows after new documents"
    )
    run.add_argument(
        "--workflow",
        choices=("reactive", "proactive", "adaptive"),
        help="what happens in an observation window (opens the windows)",
    )
    run.add_argument("--name", help="name of the run folder")
    run.set_defaults(action=_story_run)
    check = actions.add_parser("check", help="verify the saved state of a replay")
    check.add_argument("run", help="run folder under runs/, or a path")
    check.add_argument("--story", type=Path, default=STORY_DIR)
    check.add_argument("--json", action="store_true")
    check.set_defaults(action=_story_check)

    ask = commands.add_parser("ask", help="send one request to an existing run, as one of its people")
    ask.add_argument("run")
    ask.add_argument("--actor", required=True)
    ask.add_argument("--text", required=True)
    ask.add_argument("--request-id")
    _model_arguments(ask)
    ask.set_defaults(action=_ask)

    forget = commands.add_parser("forget", help="delete one memory from a run, its copies and recordings")
    forget.add_argument("run")
    forget.add_argument("--actor", required=True)
    forget.add_argument("--key", required=True)
    forget.set_defaults(action=_forget)

    learn = commands.add_parser("lessons", help="general lessons from earlier runs")
    parts = learn.add_subparsers(dest="action_name", required=True)
    extract = parts.add_parser("extract", help="write and check lessons from a run")
    extract.add_argument("run")
    extract.add_argument("--requests", nargs="*", help="only from these requests")
    trial = parts.add_parser("try", help="serve another request with and without a lesson")
    trial.add_argument("number", type=int, help="position in the list, from 0")
    trial.add_argument("at", metavar="RUN@EVENT", help="saved state where the other request waits")
    trial.add_argument("--story", type=Path, default=STORY_DIR)
    trial.add_argument("--trials", type=int, default=1, help="with and without the lesson, each this often")
    for part in (extract, trial):
        _model_arguments(part)
    parts.add_parser("list")
    learn.set_defaults(action=_lessons)

    waiting = commands.add_parser("serve-waiting", help="serve the requests that wait in a run")
    waiting.add_argument("run")
    _model_arguments(waiting)
    waiting.set_defaults(action=_serve_waiting)

    broken = commands.add_parser("sandbox-serve", help="run a sandbox copy that the API made")
    broken.add_argument("run")
    broken.set_defaults(action=_sandbox_serve)

    random_ = commands.add_parser("fuzz", help="random histories against the trusted core, without a model")
    random_.add_argument("--n", type=int, default=200, help="number of histories")
    random_.add_argument("--seed", type=int, default=1)
    random_.add_argument("--steps", type=int, default=30, help="steps in each history")
    random_.add_argument("--jobs", type=int, default=3)
    random_.add_argument("--out", type=Path, help="write the summary as JSON")
    random_.set_defaults(action=_fuzz)

    doctor = commands.add_parser("doctor", help="is this computer ready, and what to do if not")
    doctor.add_argument("--port", type=int, default=8765)
    doctor.set_defaults(action=_doctor)

    unseen = commands.add_parser("try", help="run a case of your own in the common format")
    unseen.add_argument("case", type=Path, metavar="CASE.json")
    unseen.add_argument("--without", action="append", metavar="TOOL", help="switch a tool off; repeatable")
    unseen.add_argument("--kill-at", choices=ALL_POINTS, help="kill the worker once at this point")
    unseen.add_argument(
        "--strategy", default="proposed", choices=("proposed", "baseline", "adaptive", "single")
    )
    unseen.add_argument("--dry-run", action="store_true", help="a rule-based stand-in instead of a model")
    unseen.set_defaults(action=_try)

    again = commands.add_parser("replay", help="score a submitted run again, offline and without a key")
    again.add_argument("run", help="a run under runs/ or results/, by name or path")
    again.set_defaults(action=_replay)

    state = commands.add_parser("state", help="the matter as it stood right after an event")
    state.add_argument("run", help="a run under runs/ or results/, by name or path")
    state.add_argument("--at", metavar="EVENT", help="event ID or number; the end if left out")
    state.add_argument("--actor", help="only what this person may see; everything if left out")
    state.add_argument("--json", action="store_true", help="every field")
    state.set_defaults(action=_state)

    impact = commands.add_parser("impact", help="what one version of a document changed, and what it did not")
    impact.add_argument("run", help="a run under runs/ or results/, by name or path")
    impact.add_argument("document", metavar="DOCUMENT[:VERSION]")
    missing = commands.add_parser("missing", help="missing evidence that could change an open conclusion")
    missing.add_argument("run", help="a run under runs/ or results/, by name or path")
    missing.add_argument("--inquiry", type=int, help="only this investigation")
    for part in (impact, missing):
        part.add_argument("--actor", help="only what this person may see; everything if left out")
        part.add_argument("--json", action="store_true", help="every field")
        part.set_defaults(action=_insight)

    golden = commands.add_parser("golden", help="the checked questions and labels")
    golden.add_argument("what", choices=["check"])
    golden.set_defaults(action=_golden)

    crash = commands.add_parser("crash-matrix", help="kill the worker at every point, without a model")
    crash.add_argument("--jobs", type=int, default=3, help="matters played at the same time")
    crash.add_argument("--out", type=Path, help="write the cells as JSON, and the table beside it")
    crash.set_defaults(action=_crash_matrix)

    api = commands.add_parser("api", help="start the local API, and the web interface if it is built")
    api.add_argument("--port", type=int, default=8765)
    api.set_defaults(action=_api)
    return parser


def _model_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--strategy", default="adaptive", choices=("adaptive", "single", "pipeline"))
    parser.add_argument("--memory", default="structured", choices=("structured", "recent", "full", "summary"))
    parser.add_argument("--model", help="model for the agent roles instead of the configured one")


def main(argv: list[str] | None = None) -> int:
    block_scoring_files()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    args = _parser().parse_args(argv)
    return int(args.action(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
