"""Opens, continues and extends living runs. The command line and the API both come through here."""

from __future__ import annotations

import atexit
import json
import os
import shutil
import sqlite3
import time
import uuid
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, get_args

from vaidh import lessons
from vaidh.core.config import ROOT, RUNS_DIR, SENDS, Config, LlmMode, load_config
from vaidh.core.connection import online
from vaidh.core.db import Store
from vaidh.core.graph import document
from vaidh.core.models import ApprovalInput, Payload
from vaidh.core.prompts import load_workspace_prompts
from vaidh.research.models import LocalModels
from vaidh.research.search import Ranker
from vaidh.storyformat import Request, load_story
from vaidh.supervisor.engine import Options
from vaidh.supervisor.forget import forget
from vaidh.supervisor.gateway import Llm
from vaidh.supervisor.living import Living, exclusive
from vaidh.supervisor.process import KEY_NAME, load_api_key
from vaidh.supervisor.quota import Quota
from vaidh.supervisor.recorder import Recorder
from vaidh.supervisor.story import StoryRunner
from vaidh.tools import citations
from vaidh.tools.library import SPECS, Library, load_units, unit_tools
from vaidh.tools.memory import memory_uid

DATA_DIR = ROOT / "VAIDH_Agentic_AI_Data_230"
INDEX = RUNS_DIR / "library" / "index-2.sqlite"  # the number changes with the layout of the index


def build_options(
    strategy: str = "adaptive",
    memory: str = "structured",
    model: str | None = None,
    workflow: str = "adaptive",
) -> Options:
    """Options for a living run. VAIDH_LLM_MODE chooses live, measure, record, replay or fake."""
    mode = os.environ.get("VAIDH_LLM_MODE", "live")
    if mode not in get_args(LlmMode):
        raise SystemExit(f"unknown VAIDH_LLM_MODE {mode!r}")
    config = load_config()
    llm, api_key = Llm(mode=mode), None  # type: ignore[arg-type]
    if mode == "fake":
        from vaidh.testing.fake_workspace import respond

        llm.fake = respond
    else:
        llm.recorder = Recorder(RUNS_DIR / "llm_cache")
    if mode in SENDS:
        llm.quota = Quota(RUNS_DIR / "llm_limits.sqlite", config.limits, pause=config.pause, online=online)
        api_key = load_api_key()
        if api_key is None:
            raise SystemExit(f"{KEY_NAME} is not set. Add it to .env, or set VAIDH_LLM_MODE=fake.")
    options = Options(strategy, load_workspace_prompts(), config, llm, api_key, memory=memory, model=model)
    options.workflow = workflow
    # A comparison sets this to `none`, so that a lesson learned in between changes no other result.
    options.lessons = [] if os.environ.get("VAIDH_LESSONS") == "none" else lessons.active()
    if DATA_DIR.exists():
        add_library(options)
    return options


def add_library(options: Options) -> None:
    options.library = Library(DATA_DIR, INDEX, ranker(options.config))
    options.extra_tools = {**SPECS, **citations.SPECS, **unit_tools(load_units(DATA_DIR))}


_models: LocalModels | None = None


def local_models(config: Config) -> LocalModels:
    """The one helper process with the local models. It starts at its first use."""
    global _models
    if _models is None:
        _models = LocalModels(config.local)
        atexit.register(_models.close)
    return _models


def ranker(config: Config) -> Ranker:
    cache = RUNS_DIR / "library" / "query_vectors.sqlite"
    return Ranker(DATA_DIR, cache, config.search, local_models(config))


def run_folder(run: str) -> Path:
    """A run by name, or by path. The name may not lead out of runs/."""
    path = Path(run)
    if path.is_absolute() or len(path.parts) > 1:
        return path
    return RUNS_DIR / run


def new_folder(strategy: str, scenario: str, name: str | None = None) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    return RUNS_DIR / (name or f"{stamp}-{strategy}-{scenario}-{uuid.uuid4().hex[:6]}")


def branch(source: Path, event_id: str, name: str | None = None) -> Path:
    """A new run that starts from the state saved when `event_id` had just been applied. The first run
    is not changed."""
    saved = sorted((source / "snapshots").glob(f"*-{event_id}-event.sqlite"))
    if not saved:
        raise SystemExit(f"{source.name} has no saved state for {event_id}")
    target = source.with_name(name or branch_name(source.name, event_id))
    target.mkdir(parents=True)
    shutil.copy2(saved[0], target / "state.sqlite")
    return target


def branch_name(run: str, event_id: str) -> str:
    return f"{run}-from-{event_id}-{uuid.uuid4().hex[:4]}"


def story_run(
    story_dir: Path,
    options: Options,
    until: str | None = None,
    resume: str | None = None,
    windows: bool = False,
    name: str | None = None,
) -> dict[str, Any]:
    story = load_story(story_dir)
    if resume:
        run, _, event_id = resume.partition("@")
        folder = branch(run_folder(run), event_id, name) if event_id else run_folder(run)
        if not (folder / "state.sqlite").exists():
            raise SystemExit(f"no saved run at {folder}")
    else:
        folder = new_folder(options.strategy, story.world.scenario_id, name)
        if (folder / "state.sqlite").exists():
            raise SystemExit(f"{folder.name} exists already; use --resume to continue it")
    with exclusive(folder):
        runner = StoryRunner(story, options, folder, windows)
        try:
            return runner.play(until)
        finally:
            runner.close()


@contextmanager
def desk(folder: Path) -> Iterator[Living]:
    """The run without a model: to queue requests and record approvals. Raises RunBusy if it is in use."""
    with exclusive(folder):
        nobody = Llm(mode="fake", fake=lambda request: "{}")
        living = Living.reopen(folder, Options("adaptive", {}, load_config(), nobody))
        try:
            yield living
        finally:
            living.close()


def approve_proposal(living: Living, actor_id: str, action_id: str, payload_hash: str) -> str:
    """Record that this person approves exactly the saved proposal they were shown."""
    actor = living.world.actor(actor_id)
    row = living.store.current("proposals", action_id)
    if row is None or not actor.scope.permits(row["org"], row["matter"], row["visibility"]):
        raise KeyError(action_id)
    if actor_id not in living.world.approvers(row["matter"]):
        raise PermissionError("this person may not approve actions in this matter")
    if row["status"] != "proposed" or row["payload_hash"] != payload_hash:
        raise ValueError("the proposal has changed since it was shown; load it again")
    refs = [document(living.store, s["uid"], s["version"]) for s in json.loads(row["source_versions"])]
    sources = [r for r in refs if r]
    number = living.store.one("SELECT COUNT(*) AS n FROM approvals")
    approval = ApprovalInput(
        approval_id=f"ui-{(number['n'] if number else 0) + 1}-{action_id}",
        approver=actor_id,
        action_id=action_id,
        payload=Payload(type=row["type"], fields=json.loads(row["fields"])),
        source_ids=[r["doc_id"] for r in sources],
        source_labels={r["doc_id"]: r["label"] for r in sources},
    )
    with living.store.transaction():
        living.store.record_event("approval", {"approval_id": approval.approval_id})
        living.approve(approval, actor.scope)
    return approval.approval_id


def forget_memory(living: Living, actor_id: str, key: str) -> dict[str, Any]:
    """Delete one memory of the person's own matter. Only someone who may approve actions can."""
    actor = living.world.actor(actor_id)
    uid = memory_uid(actor.scope.org, actor.scope.matter, key)
    row = living.store.current("memory", uid)
    if row is None or not actor.scope.permits(row["org"], row["matter"], row["visibility"]):
        raise KeyError(key)
    if actor_id not in living.world.approvers(row["matter"]):
        raise PermissionError("this person may not delete memory in this matter")
    return forget(living.store, living.folder, uid, RUNS_DIR / "llm_cache") or {}


def extract_lessons(run: str, options: Options, requests: list[str] | None = None) -> list[dict[str, Any]]:
    """Ask for lessons from a run, refuse those with case details, and keep the rest as candidates. The
    model is asked in a copy, so the run itself stays as it was."""
    source = run_folder(run)
    folder = source.with_name(f"{source.name}-lessons-{uuid.uuid4().hex[:4]}")
    folder.mkdir(parents=True)
    old = (source / "state.sqlite").resolve().as_uri()
    with (
        closing(sqlite3.connect(f"{old}?mode=ro", uri=True)) as before,
        closing(sqlite3.connect(folder / "state.sqlite")) as copy,
    ):
        before.backup(copy)
    with exclusive(folder):
        living = Living.reopen(folder, options)
        try:
            log = lessons.steps_of(living.store, requests)
            if not log:
                raise SystemExit("this run has no finished request to learn from")
            written = living.write_lessons(log)
            tried = [r["request_id"] for r in living.store.all("SELECT request_id FROM turns")]
            known, found = lessons.load(), []
            for item in written:
                text, trigger, reason = (str(item.get(n, "")).strip() for n in ("text", "trigger", "reason"))
                refused = lessons.problems(text, trigger, living.store, reason)
                if any(x["text"] == text for x in known):
                    refused.append("it is already known")
                status = "rejected" if refused else "candidate"
                line = {"text": text, "trigger": trigger, "reason": reason, "source_run": source.name}
                line |= {"status": status, "source_requests": requests or tried, "log": log}
                found.append({**line, "asked_in": folder.name, "reasons": refused, "trials": []})
            lessons.save([*known, *found])
            return found
        finally:
            living.close()


def try_lesson(
    number: int, run: str, event_id: str, story_dir: Path, options: Options, trials: int = 1
) -> dict[str, Any]:
    """Serve one other request from the same saved state, without and with the lesson, this many times."""
    lesson = open_lesson(number)
    story, requests = load_story(story_dir), []
    sides: tuple[list[dict[str, Any]], list[dict[str, Any]]] = ([], [])
    for side in [0, 1] * trials:
        options.lessons = [lessons.given(lesson)] if side else []
        folder = branch(run_folder(run), event_id)
        with exclusive(folder):
            runner = StoryRunner(story, options, folder)
            try:
                first = runner.pending()
                if first is None:
                    raise SystemExit(f"no request waits at {event_id}")
                if first["request_id"] in lesson["source_requests"]:
                    raise SystemExit("a lesson is tried on a request it does not come from")
                runner.use_lessons()  # a copied run has only the lessons it started with
                result = runner.serve(first)
                sides[side].append(lesson_measures(runner.store, first["turn"], result))
                requests.append({"run": folder.name, "request": first["request_id"], "with": bool(side)})
            finally:
                runner.close()
    return decide_lesson(number, *sides, requests)


def open_lesson(number: int) -> dict[str, Any]:
    known = lessons.load()
    if not 0 <= number < len(known):
        raise SystemExit(f"there is no lesson {number}")
    if known[number]["status"] == "rejected":
        raise SystemExit("this lesson was rejected")
    return known[number]


def lesson_measures(store: Store, turn: int, result: dict[str, Any]) -> dict[str, Any]:
    def count(sql: str) -> int:
        row = store.one(f"SELECT COUNT(*) AS n FROM {sql}", turn)  # noqa: S608
        return row["n"] if row else 0

    calls = count("llm_calls WHERE turn = ?")
    sent_back = count("trace WHERE turn = ? AND kind = 'audit' AND name = 'answer_check'")
    shown = count("trace WHERE turn = ? AND kind = 'lesson' AND status = 'shown'")
    return {**lessons.measure(result, calls, sent_back), "lesson_shown": bool(shown)}


def decide_lesson(
    number: int, without: list[dict[str, Any]], given: list[dict[str, Any]], runs: list[dict[str, Any]]
) -> dict[str, Any]:
    """The rule, the same for every lesson: it is kept if its trials did no harm, and removed otherwise. A
    lesson that no trial showed to the model was not tested, so nothing is decided."""
    known = lessons.load()
    lesson, before, after = known[number], lessons.added(without), lessons.added(given)
    worse, better = lessons.harm(before, after), lessons.gain(before, after)
    tested = all(g["lesson_shown"] for g in given)
    lesson["trials"].append(
        {"runs": runs, "without": without, "with": given, "shown": tested, "harm": worse, "gain": better}
    )
    if tested:
        lesson["status"] = "rejected" if worse else "active"
        lesson["reasons"] = worse or better or ["it did no harm, and no gain was measured"]
    else:
        lesson["reasons"] = ["not decided: its trigger words did not fit the request"]
    lessons.save(known)
    return lesson


def serve_waiting(run: str, options: Options) -> list[dict[str, Any]]:
    """Serve every request that waits in a run."""
    folder = run_folder(run)
    with exclusive(folder):
        living = Living.reopen(folder, options)
        try:
            results = []
            while row := living.pending():
                results.append({"request_id": row["request_id"], **living.serve(row)})
                living.snapshot(f"{int(time.time())}-ask-{row['request_id']}")
            return results
        finally:
            living.close()


def ask(run: str, actor_id: str, text: str, request_id: str | None, options: Options) -> dict[str, Any]:
    """One more request in an existing run, under the trusted identity of `actor_id`."""
    name = request_id or f"ask-{uuid.uuid4().hex[:8]}"
    with desk(run_folder(run)) as living:
        if queue(living, actor_id, text, name) is None:
            raise SystemExit(f"request {name} was already delivered")
    return serve_waiting(run, options)[-1]


def queue(living: Living, actor_id: str, text: str, request_id: str, kind: str = "request") -> int | None:
    actor = living.world.actor(actor_id)
    channel = "internal" if actor.scope.work_class == "team_internal" else "client_portal"
    return living.deliver(
        Request(request_id=request_id, actor_id=actor_id, text=text, kind=kind, channel=channel)
    )
