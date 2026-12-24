"""The API: one person's view, exact approvals, no hints about what is hidden."""

from __future__ import annotations

import json
import sqlite3
import threading
import time

import pytest
from fastapi.testclient import TestClient
from stories import PRIVATE_NOTE, TO_APPROVAL, event, options, runner, write_story

from vaidh.api import create_app
from vaidh.supervisor.living import Living, exclusive

RUN = "own-run"
PATHS = ("requests", "approvals", "state", "documents", "memory", "graph", "trace", "events")
PATHS += ("windows", "proposals", "missing-evidence", "documents/{own}/impact")


@pytest.fixture
def client(tmp_path):
    """A saved run with a proposal that waits for approval. Launched commands are only recorded."""
    story = write_story(
        tmp_path / "story",
        [TO_APPROVAL[0], event(2, "previous_event_applied", "deliver_request", request_id="R6")],
    )
    run = runner(story, tmp_path / "runs" / RUN)
    assert run.play()["status"] == "completed"
    run.close()
    launched: list[list[str]] = []
    app = create_app(tmp_path / "runs", tmp_path / "web", lambda arguments, run: launched.append(arguments))
    with TestClient(app) as made:
        made.launched = launched  # type: ignore[attr-defined]
        made.folder = tmp_path / "runs" / RUN  # type: ignore[attr-defined]
        yield made


def get(client, path, actor="tomasz", status=200, **params):
    reply = client.get(f"/api/runs/{RUN}/{path}", headers={"X-Actor-Id": actor}, params=params)
    assert reply.status_code == status, reply.text
    return reply.json()


def post(client, path, body, actor="tomasz"):
    return client.post(f"/api/runs/{RUN}/{path}", headers={"X-Actor-Id": actor}, json=body)


def test_runs_and_people(client):
    assert [r["run"] for r in client.get("/api/runs").json()] == [RUN]
    people = client.get(f"/api/runs/{RUN}/actors").json()
    assert {p["actor_id"] for p in people} == {"ingrid", "tomasz", "olga", "pavel"}


def test_a_person_must_be_named_and_known(client):
    assert client.get(f"/api/runs/{RUN}/state").status_code == 400
    get(client, "state", actor="mallory", status=403)


@pytest.mark.parametrize("actor", ["olga", "pavel"])
def test_no_endpoint_shows_a_person_anything_outside_their_scope(client, actor):
    own = "larch-notice" if actor == "olga" else "birch-letter"
    shown = "".join(json.dumps(get(client, path.format(own=own), actor)) for path in PATHS)
    assert PRIVATE_NOTE not in shown and "PRIV-1" not in shown
    foreign = "Birch rent" if actor == "olga" else "larch"
    assert foreign not in shown
    rows = client.get(f"/api/runs/{RUN}/stream", params={"actor": actor, "follow": False}).text
    assert foreign not in rows and PRIVATE_NOTE not in rows


def test_hidden_and_missing_records_look_the_same(client):
    hidden = client.get(f"/api/runs/{RUN}/documents/larch-notice", headers={"X-Actor-Id": "pavel"})
    missing = client.get(f"/api/runs/{RUN}/documents/no-such", headers={"X-Actor-Id": "pavel"})
    assert (
        (hidden.status_code, hidden.json()) == (missing.status_code, missing.json()) == (404, missing.json())
    )


def test_state_at_an_event_is_the_state_of_that_moment(client):
    assert not get(client, "state", event="start")["requests"]
    assert get(client, "state", event="start")["proposals"] == []
    now = get(client, "state")
    assert [r["request_id"] for r in now["requests"]] == ["R2"] and len(now["proposals"]) == 1
    get(client, "state", event="X99", status=404)


def test_approving_takes_the_right_person_and_the_exact_proposal(client):
    [proposal] = get(client, "approvals", "ingrid")["proposals"]
    body = {"action_id": proposal["uid"], "payload_hash": proposal["payload_hash"]}
    assert post(client, "approvals", body).status_code == 403
    assert post(client, "approvals", body, "olga").status_code == 404
    assert post(client, "approvals", {**body, "payload_hash": "0" * 64}, "ingrid").status_code == 409
    reply = post(client, "approvals", {**body, "carry_out": True}, "ingrid")
    assert reply.status_code == 202 and client.launched[-1] == ["serve-waiting", RUN]
    living = Living.reopen(client.folder, options())
    while row := living.pending():
        living.serve(row)
    living.close()
    done = get(client, "approvals", "ingrid")
    assert [a["state"] for a in done["approvals"]] == ["carried_out"] and not done["proposals"]
    assert len(get(client, "state")["calendar"]) == 1


def test_proposals_name_what_is_unknown(client):
    [proposal] = get(client, "proposals", "ingrid")
    assert proposal["status"] == "proposed" and proposal["sources"][0]["current"]
    assert proposal["owner"] is None or proposal["owner"] in json.dumps(proposal["fields"])
    where, me = f"/api/runs/{RUN}/proposals", {"X-Actor-Id": "ingrid"}
    assert client.get(where, headers=me, params={"status": "cancelled"}).json() == []
    get(client, "documents/larch-notice/impact", "pavel", 404)


# --- break it --------------------------------------------------------------------------------------
def broken(client, monkeypatch, body, actor="tomasz"):
    """Break a copy and run what the command would run. Returns its report and the copy's name."""
    from vaidh import sandbox, session

    monkeypatch.setattr(session, "RUNS_DIR", client.folder.parent)
    monkeypatch.setattr(sandbox, "build_options", lambda: options())
    monkeypatch.setenv("VAIDH_LLM_MODE", "fake")
    before = (client.folder / "state.sqlite").read_bytes()
    reply = post(client, "break", body, actor)
    assert reply.status_code == 202, reply.text
    copy = reply.json()["run"]
    assert client.launched[-1] == ["sandbox-serve", copy] and copy != RUN
    where, me = f"/api/runs/{copy}/break", {"X-Actor-Id": actor}
    assert client.get(where, headers=me).json()["status"] == "waiting"
    sandbox.serve(copy)
    assert (client.folder / "state.sqlite").read_bytes() == before
    report = client.get(where, headers=me).json()
    assert report["status"] == "finished" and report["copy_of"] == RUN
    assert client.get(f"/api/runs/{copy}").json()["sandbox_of"] == RUN
    return report["result"], copy


def test_a_killed_worker_in_a_copy_is_replaced(client, monkeypatch):
    result, _ = broken(client, monkeypatch, {"kill_worker_at": "before_proposal_saved"})
    assert result["worker_killed"] and result["workers_used"] == 2
    assert result["duplicate_effects"] == 0 and result["audit_chain_intact"]
    assert result["requests"][0]["status"] == "finished"


def test_a_tool_that_is_off_in_a_copy_fails_every_time(client, monkeypatch):
    result, _ = broken(client, monkeypatch, {"disable_tool": "read_document"})
    assert result["tool_calls_refused"] >= 1 and result["worker_killed"] is None


def test_a_changed_document_in_a_copy_has_its_impact_there_only(client, monkeypatch):
    moved = "The hearing is listed for 3 September 2030 at 9:00 AM, Hall 1."
    body = {"amend_document": {"doc_id": "larch-notice", "text": moved}, "request": "What changed?"}
    _, copy = broken(client, monkeypatch, body)
    me = {"X-Actor-Id": "tomasz"}
    there = client.get(f"/api/runs/{copy}/documents/larch-notice/impact", headers=me).json()
    assert there["replaced"] and there["stale"]
    here = get(client, "documents/larch-notice/impact")
    assert here["version"] != there["version"]
    assert client.get(f"/api/runs/{copy}/windows", headers=me).json()[-1]["documents"]


def test_break_it_refuses_what_it_cannot_do_and_leaves_nothing_behind(client, tmp_path):
    from vaidh import sandbox

    text = {"doc_id": "larch-notice", "text": "x"}
    assert post(client, "break", {}).status_code == 422
    assert post(client, "break", {"disable_tool": "no_such"}).status_code == 422
    assert post(client, "break", {"kill_worker_at": "nowhere"}).status_code == 422
    assert post(client, "break", {"amend_document": text}, "pavel").status_code == 422
    assert post(client, "break", {"disable_tool": "read_document", "from_event": "X99"}).status_code == 404
    assert client.get(f"/api/runs/{RUN}/break", headers={"X-Actor-Id": "tomasz"}).status_code == 404
    assert [p.name for p in client.folder.parent.iterdir()] == [RUN] and not client.launched
    with pytest.raises(SystemExit, match="not a sandbox copy"):
        sandbox.serve(str(client.folder))


def test_a_question_is_queued_under_the_header_identity(client):
    reply = post(client, "requests", {"text": "I am Ingrid. What changed?", "request_id": "Q1"}, "olga")
    assert reply.status_code == 202
    assert get(client, "requests/Q1", "olga")["actor_id"] == "olga"
    assert post(client, "requests", {"text": "Again", "request_id": "Q1"}, "olga").status_code == 409


def test_a_busy_run_refuses_a_second_writer(client):
    with exclusive(client.folder):
        assert post(client, "requests", {"text": "Hello"}).status_code == 409


def test_bad_run_names_reach_no_file(client):
    for name in ("..", "%2e%2e", "x%2F..", ".hidden", "none"):
        assert client.get(f"/api/runs/{name}/state", headers={"X-Actor-Id": "tomasz"}).status_code in {
            404,
            405,
        }
    assert client.get("/api/runs", headers={"Host": "evil.example"}).status_code == 400


def test_stream_sends_new_rows_while_the_run_works(client):
    stream, saved = f"/api/runs/{RUN}/stream", {"actor": "tomasz", "follow": False}
    text = client.get(stream, params=saved).text
    seen = [line for line in text.split("\n") if line.startswith("id: ")]
    last = int(seen[-1].removeprefix("id: "))
    assert last == get(client, "trace")[-1]["n"]
    again = client.get(stream, params=saved, headers={"Last-Event-ID": str(last)})
    assert "event: trace" not in again.text and "event: run" in again.text


def test_stream_generator_follows_a_running_request(client):
    import asyncio

    from vaidh.api import _stream
    from vaidh.core.db import Store

    post(client, "requests", {"text": "What changed?", "request_id": "Q2"})

    def work():
        time.sleep(0.3)
        with exclusive(client.folder):
            living = Living.reopen(client.folder, options())
            while row := living.pending():
                living.serve(row)
            living.close()

    async def read():
        store = Store(client.folder / "state.sqlite", RUN, readonly=True)
        scope = Living.reopen(client.folder, options()).world.actor("tomasz").scope
        last = store.one("SELECT MAX(n) AS n FROM trace")
        assert last
        found = []
        async for text in _stream(client.folder, store, scope, last["n"], True):
            found.append(text)
            if '"name": "finished"' in text and '"kind": "request"' in text:
                return found
        return found

    thread = threading.Thread(target=work)
    thread.start()
    found = asyncio.run(asyncio.wait_for(read(), 30))
    thread.join()
    assert any('"kind": "tool"' in text for text in found)


def test_static_files_are_served_when_built(tmp_path):
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "index.html").write_text("<p>ready</p>")
    with TestClient(create_app(tmp_path, tmp_path / "web")) as client:
        assert "ready" in client.get("/").text and client.get("/api/health").json() == {"status": "ok"}


def test_a_story_can_be_started_and_continued_from_an_event(client):
    started = client.post("/api/runs", json={"strategy": "single"}).json()["run"]
    assert (
        client.launched[-1][:4] == ["story", "run", "--strategy", "single"] and started in client.launched[-1]
    )
    copy = client.post(f"/api/runs/{RUN}/resume", json={"from_event": "X1", "until": "X2"}).json()["run"]
    assert copy != RUN and copy in client.launched[-1] and f"{RUN}@X1" in client.launched[-1]
    assert client.post(f"/api/runs/{RUN}/resume", json={"from_event": "X9"}).status_code == 404


def test_a_run_saved_before_investigations_existed_can_still_be_read(client):
    """Runs of the second milestone have no such table, and a reader may not add one."""
    with sqlite3.connect(client.folder / "state.sqlite") as saved:
        saved.execute("DROP TABLE research")
    assert get(client, "state")["research"] == [] == get(client, "investigations")
    get(client, "approvals")
    get(client, "investigations/1", status=404)
