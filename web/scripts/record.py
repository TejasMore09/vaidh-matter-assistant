"""Records saved runs for the web app. `npm run rerecord` calls it and then rebuilds the app.

    .venv\\Scripts\\python.exe -B web\\scripts\\record.py --out FOLDER STORY INVESTIGATION [WINDOW]

A run is a folder, or a name under runs/. STORY feeds the screens of the matter, INVESTIGATION the
Investigation screen, WINDOW (the story run if left out) Time travel and Break it. Each run is copied to
a temporary folder and only the copy is opened. Break it is recorded by breaking a further copy with the
stand-in model: no model is called and no key is read. Nothing is written unless every check passes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
os.environ["VAIDH_LLM_MODE"] = "fake"  # before anything of vaidh is imported
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]


class Refused(Exception):
    pass


def copy_run(named: str, into: Path) -> Path:
    """A private copy of a finished run, checked."""
    from vaidh.core.db import Store
    from vaidh.supervisor.living import is_busy

    source = Path(named) if (Path(named) / "state.sqlite").exists() else ROOT / "runs" / named
    if not (source / "state.sqlite").exists():
        raise Refused(f"{named}: no saved run there (no state.sqlite)")
    if is_busy(source):
        raise Refused(f"{named}: the run is being worked on. Record it when it has finished")
    target = into / source.resolve().name
    if not target.exists():
        shutil.copytree(source, target, ignore=shutil.ignore_patterns("*.lock"))
        with closing(Store(target / "state.sqlite", target.name, readonly=True)) as store:
            broken = store.verify_trace()
            waiting = store.one("SELECT COUNT(*) AS n FROM turns WHERE status IN ('queued', 'running')")
        if broken is not None:
            raise Refused(f"{named}: the audit chain breaks at trace row {broken}")
        if waiting and waiting["n"]:
            raise Refused(f"{named}: {waiting['n']} request(s) still wait, so the run has not finished")
    return target


def fingerprint(folder: Path) -> str:
    return hashlib.sha256((folder / "state.sqlite").read_bytes()).hexdigest()


def record_break(client: Any, folder: Path, actor: str, state: dict[str, Any]) -> dict[str, Any] | None:
    """Kill the worker just after an approved action is committed, on a copy, and keep what came of it
    with the original as it was before and after. None where the run has no approval to do this with."""
    from vaidh import sandbox

    base = f"/api/runs/{folder.name}"

    def get(path: str, run: str = base) -> Any:
        reply = client.get(f"{run}/{path}" if path else run, headers={"X-Actor-Id": actor})
        reply.raise_for_status()
        return reply.json()

    mine = [r for r in get("requests") if r["actor_id"] == actor]
    approvals = {r["request_id"] for r in mine if r["kind"] == "approval"}
    events = [e["event_id"] for e in get("events") if e["request_id"] in approvals and e["event_id"] in state]

    def mark() -> dict[str, Any]:
        return {
            "seq": get("")["seq"],
            "rows": len(get("trace?limit=2000")),
            "fingerprint": fingerprint(folder),
        }

    before = mark()
    known = {(r["n"], r["ts"]) for r in get("trace?limit=2000")}
    for event in events:
        body = {"kill_worker_at": "after_commit", "from_event": event}
        try:
            copy = sandbox.make_copy(folder, sandbox.Break.model_validate(body), actor)
        except sandbox.CannotBreak:
            continue
        result = sandbox.serve(str(copy))
        if not (result["worker_killed"] and sum(result["new_effects"].values())):
            continue
        copy_base = f"/api/runs/{copy.name}"
        return {
            "body": body,
            "report": get("break", copy_base),
            "rows": [r for r in get("trace?limit=2000", copy_base) if (r["n"], r["ts"]) not in known],
            "original": {"before": before, "after": mark()},
        }
    return None


def main() -> int:
    from build_api_docs import record, record_investigations, record_windows
    from fastapi.testclient import TestClient

    from vaidh.api import create_app

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("story")
    parser.add_argument("investigation")
    parser.add_argument("window", nargs="?")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="vaidh-record-", ignore_cleanup_errors=True) as temporary:
        folder = Path(temporary)
        problems: list[str] = []
        copies: dict[str, Path] = {}
        named = {"story": args.story, "investigation": args.investigation}
        named["window"] = args.window or args.story
        for part, run in named.items():
            try:
                copies[part] = copy_run(run, folder)
            except Refused as refused:
                problems.append(str(refused))
        if problems:
            return refuse(problems)

        client = TestClient(create_app(runs=folder, web=folder / "none", launch=lambda *_: None))

        def attempt(part: str, make: Any) -> Any:
            try:
                return make(client, copies[part].name)
            except SystemExit as stopped:  # how the recorders say that a run lacks what they need
                problems.append(f"{part}: {stopped}")
                return None

        story = attempt("story", record)
        research = attempt("investigation", record_investigations)
        changes = attempt("window", record_windows)
        if story is not None:
            lead = next((a["actor_id"] for a in story["actors"] if a["may_approve"]), None)
            mine = story["people"].get(lead)
            if not mine or not mine["requests"] or not mine["documents"]:
                lacks = "has no requests or no documents for a lawyer who approves"
                problems.append(f"story: {args.story} {lacks}")
            else:
                base = f"/api/runs/{copies['story'].name}"
                for name in ("tools", "limits"):
                    reply = client.get(f"{base}/{name}", headers={"X-Actor-Id": lead})
                    reply.raise_for_status()
                    story[name] = reply.json()
        if problems:
            return refuse(problems)

        warnings = [
            f"{part}: recorded with the stand-in model, not a real one"
            for part, made in (("story", story), ("window", changes))
            if made["run"]["llm_mode"] == "fake"
        ]
        example = record_break(client, copies["window"], changes["actor"], changes["state"])
        changes.pop("break", None)  # the example of the API docs belongs to another run
        if example:
            changes["break"] = example
            before, after = example["original"]["before"], example["original"]["after"]
            if before != after:
                return refuse(["window: breaking a copy changed the run it was copied from"])
        else:
            warnings.append("window: no approval to break after, so Break it has no sandbox example")

        args.out.mkdir(parents=True, exist_ok=True)
        for name, content in (("story", story), ("investigation", research), ("window", changes)):
            text = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
            (args.out / f"{name}_run.json").write_text(text, "utf-8", newline="\n")
        for warning in warnings:
            print(f"warning: {warning}")
        print("recorded: " + ", ".join(f"{part} from {copy.name}" for part, copy in copies.items()))
    return 0


def refuse(problems: list[str]) -> int:
    print("Not recorded. Nothing was changed.", file=sys.stderr)
    for problem in dict.fromkeys(problems):
        print(f"- {problem}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
