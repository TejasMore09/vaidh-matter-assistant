"""The `vaidh` command."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from vaidh.core.config import ROOT
from vaidh.core.guard import block_scoring_files

STORY_DIR = ROOT / "VAIDH_Agentic_AI_Data_230" / "story"


def _options(args: argparse.Namespace) -> Any:
    from vaidh.session import build_options

    return build_options(args.strategy, args.memory, args.model)


def _story_run(args: argparse.Namespace) -> int:
    from vaidh.session import story_run

    report = story_run(
        args.story, _options(args), until=args.until, resume=args.resume, windows=args.windows, name=args.name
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
        found = try_lesson(args.number, run, event_id, args.story, _options(args))
    else:
        found = lessons.load()
    print(json.dumps(found, ensure_ascii=False, indent=1))
    return 0


def _serve_waiting(args: argparse.Namespace) -> int:
    from vaidh.session import serve_waiting

    print(json.dumps(serve_waiting(args.run, _options(args)), ensure_ascii=False, indent=1))
    return 0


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
    for part in (extract, trial):
        _model_arguments(part)
    parts.add_parser("list")
    learn.set_defaults(action=_lessons)

    waiting = commands.add_parser("serve-waiting", help="serve the requests that wait in a run")
    waiting.add_argument("run")
    _model_arguments(waiting)
    waiting.set_defaults(action=_serve_waiting)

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
