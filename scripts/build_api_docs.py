"""Writes docs/openapi.json, docs/API.md and the recorded run the web interface can start from.

uv run python scripts/build_api_docs.py RUN [INVESTIGATION_RUN [WINDOW_RUN]]      finished runs under runs/
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from vaidh.supervisor.faults import ALL_POINTS

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

POINT_NAMES = ", ".join(f"`{point}`" for point in ALL_POINTS)

INTRO = (
    """# API

Start it with `uv run vaidh api` (http://127.0.0.1:8765). It also serves `web/out` at `/` if that folder
exists. This file and `openapi.json` are written by `scripts/build_api_docs.py`; the examples come from a
recorded run and are shortened (`...`).

## Rules that hold everywhere

- **Person.** Send `X-Actor-Id` with an ID from `GET /api/runs/{run}/actors`. It is a trusted test
  context, not a login. Without it: 400. Unknown in this run: 403.
- **Scope.** Every response is filtered with the same check as the agent's tools. Something the person may
  not see looks like something that does not exist: 404, or absent from a list. The trace never says that
  an attempt was refused.
- **Versions.** Records have `version` and `status`. `state?event=E07` gives the matter as it stood then.
- **Work with the model** runs in its own process. The call returns 202 at once. Follow it with the
  stream or poll the request. One process works on a run at a time; a second gets 409.
- **Errors** have the form `{"detail": "..."}`.
- Everything is local and in a sandbox. No endpoint sends anything to a real person.

- **Shapes.** `openapi.json` names the fields of every record. A record of an older run may lack a field
  that is optional there, and it may have one that is not named.
- **Offsets** of a quote (`start`, `end`, `span_start`, `span_end`) count Unicode code points of the text in
  the version named beside them. In JavaScript, use `Array.from(text)`.
- **Limits.** `limits` says what one request of each kind may use. There is no token limit for a request,
  only one for each model call.

## Live stream

`GET /api/runs/{run}/stream?actor=ID&after=N` is a server-sent event stream. `EventSource` cannot send
headers, so the person may be given as `actor`. Two event names: `trace` (a trace row; its `id` is the row
number, so a reconnect continues where it stopped) and `run` (`{"busy": true|false, "last": N}`). With
`follow=false` it sends what is saved and ends.

## Recorded run for the interface

`docs/fixtures/story_run.json` holds every read endpoint's response for every person of one run, so the
interface can be built and tested without the API: `run`, `actors`, `people.<actor>.<endpoint>`,
`people.<actor>.states.<event>` and `people.<actor>.document_texts.<doc>@<label>`. State lists that did not
change since the event before are left out there; carry the earlier list forward.

`docs/fixtures/investigation_run.json` is one legal investigation: `run`, `actor`, `investigations` (list),
`investigation.<number>` (the whole record) and `missing_evidence`.

`docs/fixtures/window_run.json` is one run with observation windows: `run`, `actor`, `windows`, `proposals`,
`impact.<doc>@<label>` for every document version the person can see, `state` at each event, and `break`,
an example of the body and the report of the sandbox.

## The sandbox

`POST /api/runs/{run}/break` never writes to the run in the address. It makes a copy, applies the fault
there, starts it in its own process and answers with the name of the copy, which is a run like any other
(`sandbox_of` in its run record names the original). Four faults can be combined: `kill_worker_at` one of
"""
    + POINT_NAMES
    + """; `disable_tool` for the whole copy, a name from `tools`; `amend_document` with a new text for a
document this person can see; `resend_request` with the ID of a request this person has sent, which is then
delivered once more, unchanged. Alone it asks nothing new, and `resent` in the report says whether the
second delivery was accepted and how many requests there were before and after. `model` is `stand_in`
unless `live` is asked for, so breaking things costs no quota.
A point that the request never comes to kills nothing: `worker_killed` is then false.
"""
)


def main() -> int:
    from vaidh.api import create_app
    from vaidh.core.config import RUNS_DIR

    run = sys.argv[1]
    launched: list[list[str]] = []
    app = create_app(RUNS_DIR, launch=lambda arguments, name: launched.append(arguments))
    client = TestClient(app)
    (DOCS / "openapi.json").write_text(_dump(app.openapi()), encoding="utf-8", newline="\n")
    fixture = record(client, run)
    research = record_investigations(client, sys.argv[2]) if len(sys.argv) > 2 else None
    if research:
        text = json.dumps(research, ensure_ascii=False, separators=(",", ":"))
        (DOCS / "fixtures" / "investigation_run.json").write_text(text, "utf-8", newline="\n")
    changes = record_windows(client, sys.argv[3]) if len(sys.argv) > 3 else None
    if changes:
        text = json.dumps(changes, ensure_ascii=False, separators=(",", ":"))
        (DOCS / "fixtures" / "window_run.json").write_text(text, "utf-8", newline="\n")
    path = DOCS / "fixtures" / "story_run.json"
    path.write_text(json.dumps(fixture, ensure_ascii=False, separators=(",", ":")), "utf-8", newline="\n")
    (DOCS / "API.md").write_text(
        describe(app.openapi(), client, run, fixture, research, changes), "utf-8", newline="\n"
    )
    print(f"{path.name}: {path.stat().st_size / 1e6:.2f} MB")
    return 0


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def record(client: TestClient, run: str) -> dict[str, Any]:
    base = f"/api/runs/{run}"
    info = client.get(base).json()
    found: dict[str, Any] = {"run": info, "actors": client.get(f"{base}/actors").json(), "people": {}}
    note = "stand-in model, not a real one" if info["llm_mode"] == "fake" else "recorded with the live model"
    found["about"] = f"One replay of the supplied story ({note}). Read-only responses of the API."
    for actor in found["actors"]:
        headers = {"X-Actor-Id": actor["actor_id"]}

        def get(path: str, headers: dict[str, str] = headers, **params: Any) -> Any:
            reply = client.get(f"{base}/{path}", headers=headers, params=params)
            reply.raise_for_status()
            return reply.json()

        names = ("events", "requests", "approvals", "documents", "memory", "graph")
        mine: dict[str, Any] = {name: get(name) for name in names}
        mine["trace"] = get("trace", limit=2000)
        mine["document_texts"] = {
            f"{d['doc_id']}@{d['label']}": get(f"documents/{d['doc_id']}", version=d["label"])["text"]
            for d in mine["documents"]
        }
        before: dict[str, Any] = {}
        mine["states"] = {}
        for entry in mine["events"]:
            state = get("state", event=entry["event_id"])
            changed = {k: v for k, v in state.items() if k == "event" or before.get(k) != v}
            mine["states"][entry["event_id"]] = changed
            before = state
        found["people"][actor["actor_id"]] = mine
    return found


def record_investigations(client: TestClient, run: str) -> dict[str, Any]:
    """Every investigation of one run, as the person sees it who asked for it."""
    base = f"/api/runs/{run}"
    for actor in client.get(f"{base}/actors").json():
        headers = {"X-Actor-Id": actor["actor_id"]}
        listed = client.get(f"{base}/investigations", headers=headers).json()
        asked = {r["request_id"] for r in client.get(f"{base}/requests", headers=headers).json()}
        if listed and listed[0]["request_id"] in asked:
            one = {str(x["inquiry"]): f"{base}/investigations/{x['inquiry']}" for x in listed}
            found = {number: client.get(url, headers=headers).json() for number, url in one.items()}
            about = {"run": run, "actor": actor["actor_id"], "investigations": listed, "investigation": found}
            about["missing_evidence"] = client.get(f"{base}/missing-evidence", headers=headers).json()
            return about
    raise SystemExit(f"{run} has no investigation")


def record_windows(client: TestClient, run: str) -> dict[str, Any]:
    """The windows of one run and what each document changed, as the person sees it who was active."""
    base = f"/api/runs/{run}"
    for actor in client.get(f"{base}/actors").json():

        def get(path: str, who: str = actor["actor_id"], **params: Any) -> Any:
            reply = client.get(f"{base}/{path}", headers={"X-Actor-Id": who}, params=params)
            reply.raise_for_status()
            return reply.json()

        windows = get("windows")
        if not any(w["reviews"] and w["actor_id"] == actor["actor_id"] for w in windows):
            continue
        info = client.get(base).json()
        found = {"run": info, "actor": actor["actor_id"], "windows": windows, "proposals": get("proposals")}
        found["impact"] = {
            f"{d['doc_id']}@{d['label']}": get(f"documents/{d['doc_id']}/impact", version=d["label"])
            for d in get("documents")
        }
        found["state"] = {e["event_id"]: get("state", event=e["event_id"]) for e in get("events")}
        return {**found, "break": BREAK}
    raise SystemExit(f"{run} has no reviewed window")


# Recorded once with the stand-in model: the worker dies right after the approved action was saved.
BREAK = {
    "body": {"kill_worker_at": "after_commit", "from_event": "E07"},
    "report": {
        "run": "live-story-2-sandbox-ada124",
        "copy_of": "live-story-2",
        "change": {
            "kill_worker_at": "after_commit",
            "disable_tool": None,
            "amend_document": None,
            "request": None,
            "from_event": "E07",
            "model": "stand_in",
        },
        "status": "finished",
        "result": {
            "requests": [
                {
                    "request_id": "S05",
                    "kind": "approval",
                    "turn": 5,
                    "status": "finished",
                    "outcome": "success",
                    "failure": None,
                }
            ],
            "worker_killed": True,
            "workers_used": 2,
            "tool_calls_refused": None,
            "new_effects": {"tasks": 0, "calendar": 1, "outbox": 0, "ledger": 1},
            "duplicate_effects": 0,
            "audit_chain_intact": True,
        },
    },
}


def judgment(client: TestClient, research: dict[str, Any]) -> dict[str, Any]:
    """The text behind the first citation of the recorded investigation."""
    cited = next(e for i in research["investigation"].values() for e in i["evidence"])
    url = f"/api/runs/{research['run']}/library/{cited['document_id']}"
    params = {"version": cited["source_version"]}
    return client.get(url, headers={"X-Actor-Id": research["actor"]}, params=params).json()


def shorten(value: Any, depth: int = 0) -> Any:
    if isinstance(value, str) and len(value) > 160:
        return value[:157] + "..."
    if isinstance(value, list):
        limit = 2 if depth < 2 else 1
        return [shorten(v, depth + 1) for v in value[:limit]] + (["..."] if len(value) > limit else [])
    if isinstance(value, dict):
        return {k: shorten(v, depth + 1) for k, v in value.items()}
    return value


def describe(
    schema: dict[str, Any],
    client: TestClient,
    run: str,
    fixture: dict[str, Any],
    research: dict[str, Any] | None,
    changes: dict[str, Any] | None,
) -> str:
    lead = next(a["actor_id"] for a in fixture["actors"] if a["may_approve"])
    mine = fixture["people"][lead]
    approval = mine["approvals"]["approvals"][-1] if mine["approvals"]["approvals"] else {}
    newest = mine["documents"][-1]
    first = mine["requests"][0]["request_id"]
    bodies = {
        "POST /api/runs": (
            {"strategy": "adaptive", "memory": "structured"},
            {"run": run, "status": "started"},
        ),
        "POST /api/runs/{run}/resume": (
            {"from_event": "E07"},
            {"run": f"{run}-from-E07-1f2e", "status": "started"},
        ),
        "POST /api/runs/{run}/requests": (
            {"text": "What is still open?"},
            {"run": run, "request_id": "ask-1f2e3d4c", "turn": 11, "status": "queued"},
        ),
        "POST /api/runs/{run}/approvals": (
            {
                "action_id": approval.get("action_id"),
                "payload_hash": approval.get("payload_hash"),
                "carry_out": True,
            },
            {
                "approval_id": f"ui-3-{approval.get('action_id')}",
                "action_id": approval.get("action_id"),
                "request_id": f"approve-ui-3-{approval.get('action_id')}",
            },
        ),
    }
    bodies["DELETE /api/runs/{run}/memory/{key}"] = (
        None,
        {
            "uid": "O1/A/hearing",
            "made_stale": ["artifact:O1/A/brief"],
            "snapshots_cleaned": 4,
            "recorded_responses_removed": 1,
        },
    )
    bodies["POST /api/runs/{run}/break"] = (
        BREAK["body"],
        {"run": BREAK["report"]["run"], "status": "started"},
    )
    bodies["GET /api/runs/{run}/break"] = (None, BREAK["report"])
    parts = [INTRO, "## Endpoints\n"]
    for path, methods in schema["paths"].items():
        for method, about in methods.items():
            name = f"{method.upper()} {path}"
            parts.append(f"### `{name}`\n")
            if text := about.get("description"):
                parts.append(text + "\n")
            queries = [p for p in about.get("parameters", []) if p["in"] == "query"]
            if queries:
                listed = ", ".join(f"`{q['name']}`" for q in queries)
                parts.append(f"Query: {listed}\n")
            if name in bodies:
                body, reply = bodies[name]
                sent = f"Body:\n\n```json\n{_dump(body)}```\n\n" if body else ""
                parts.append(f"{sent}Response:\n")
            elif path.endswith("/stream"):
                reply = None
            elif "/investigations" in path:
                every = research or {"investigations": [], "investigation": {}}
                one = next(iter(every["investigation"].values()), {})
                reply = shorten(one if "{inquiry}" in path else every["investigations"])
            elif path.endswith("/missing-evidence"):
                reply = shorten((research or {}).get("missing_evidence"))
            elif changes and path.endswith("/windows"):
                reviewed = [w for w in changes["windows"] if w["reviews"]]
                reply = shorten(reviewed[-1:])
            elif changes and path.endswith("/proposals"):
                reply = shorten(changes["proposals"])
            elif changes and path.endswith("/impact"):
                full = max(changes["impact"].values(), key=lambda i: len(i["replaced"]) + len(i["stale"]))
                reply = shorten(full)
            elif "/library/" in path:
                reply = shorten(judgment(client, research)) if research else {}
            else:
                url = path.replace("{run}", run).replace("{request_id}", first)
                url = url.replace("{doc_id}", newest["doc_id"])
                got = client.get(
                    url, headers={"X-Actor-Id": lead}, params={"limit": 3} if "trace" in path else {}
                )
                got.raise_for_status()
                reply = shorten(got.json())
            if reply is None:
                row = json.dumps(shorten(mine["trace"][-1]), ensure_ascii=False)
                number = mine["trace"][-1]["n"]
                example = f"id: {number}\nevent: trace\ndata: {row}\n\n"
                example += f'event: run\ndata: {{"busy": false, "last": {number}}}\n'
                parts.append(f"```text\n{example}```\n")
            else:
                parts.append(f"```json\n{_dump(reply)}```\n")
    return "\n".join(parts)


if __name__ == "__main__":
    raise SystemExit(main())
