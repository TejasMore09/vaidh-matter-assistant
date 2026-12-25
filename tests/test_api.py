"""The API: one person's view, exact approvals, no hints about what is hidden."""

from __future__ import annotations

import json
import sqlite3
import threading
import time

import pytest
from conftest import needs_data
from fastapi.testclient import TestClient
from stories import PRIVATE_NOTE, TO_APPROVAL, event, options, runner, write_story

from vaidh import api_models
from vaidh.api import create_app
from vaidh.core.config import ROOT
from vaidh.core.scope import Scope
from vaidh.supervisor.living import Living, exclusive

RUN = "own-run"
PATHS = ("requests", "approvals", "state", "documents", "memory", "graph", "trace", "events")
PATHS += ("windows", "proposals", "missing-evidence", "documents/{own}/impact", "tools", "limits")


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


def test_a_message_sent_again_adds_nothing_and_the_copy_says_so(client, monkeypatch):
    [first] = get(client, "requests")
    result, copy = broken(client, monkeypatch, {"resend_request": first["request_id"]})
    sent = result["resent"]
    assert (sent["request_id"], sent["first_turn"], sent["accepted"]) == ("R2", first["turn"], False)
    assert sent["requests_before"] == sent["requests_after"] == 2  # one is of another person
    assert result["requests"] == [] and not any(result["new_effects"].values())
    me = {"X-Actor-Id": "tomasz"}
    assert client.get(f"/api/runs/{copy}/requests", headers=me).json() == [first]
    last = client.get(f"/api/runs/{copy}/trace", headers=me).json()[-1]
    assert (last["name"], last["status"]) == ("redeliver_request", "duplicate_delivery_ignored")


def test_sending_again_can_be_combined_and_is_only_for_the_person_who_sent_it(client, monkeypatch):
    refused = [post(client, "break", {"resend_request": "R2"}, "olga")]
    refused.append(post(client, "break", {"resend_request": "R99"}, "olga"))
    assert [r.status_code for r in refused] == [422, 422] and not client.launched
    assert refused[0].json()["detail"].replace("R2", "R99") == refused[1].json()["detail"]
    result, _ = broken(client, monkeypatch, {"resend_request": "R2", "disable_tool": "read_document"})
    assert not result["resent"]["accepted"] and len(result["requests"]) == 1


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


# --- what the web app asked for -----------------------------------------------------------------------
def test_the_tools_on_the_list_are_those_the_sandbox_takes(client):
    from vaidh.supervisor.gateway import TOOLS

    listed = get(client, "tools")
    assert {t["name"] for t in listed if t["group"] == "matter"} == set(TOOLS)
    assert all(t["description"] for t in listed)
    for tool in listed:
        reply = post(client, "break", {"disable_tool": tool["name"]})
        assert reply.status_code == (202 if tool["can_be_switched_off"] else 422), tool["name"]


@pytest.mark.parametrize("kind", ["request", "approval", "investigation", "document_review"])
def test_the_limits_shown_are_those_a_request_is_served_with(client, monkeypatch, kind):
    from vaidh.session import queue

    shown = get(client, "limits")
    living = Living.reopen(client.folder, options())
    seen = {}

    def nothing(*_):
        left = living.deadline - time.monotonic()
        calls = living.gateway.max_model_calls, living.gateway.max_tool_calls
        seen.update(model_calls=calls[0], tool_calls=calls[1], seconds=round(left))

    for step in ("_pump", "_review_documents", "_list_commitments"):
        monkeypatch.setattr(living, step, nothing)
    try:
        monkeypatch.setattr("vaidh.supervisor.investigation.assignment", lambda *_: {})
        queue(living, "tomasz", "x", "X1", kind)
        row = living.pending()
        assert row is not None
        living.serve(row)
        assert seen == shown[kind]
        config = living.options.config
        call = shown["each_model_call"]
        assert call["context_characters"] == config.workspace.context_chars
        assert call["output_tokens"] == config.llm.max_output_tokens
    finally:
        living.close()


def library_client(tmp_path, client, records):
    """The same runs with a small library of our own."""
    from vaidh.tools.library import Library

    if records is not None:
        (tmp_path / "data" / "documents").mkdir(parents=True)
        lines = [json.dumps(r, ensure_ascii=False) + "\n" for r in records]
        (tmp_path / "data" / "documents" / "judgments.jsonl").write_text("".join(lines), "utf-8")
    app = create_app(
        client.folder.parent,
        tmp_path / "web",
        library=lambda: Library(tmp_path / "data", tmp_path / "index" / "x.sqlite"),
    )
    return TestClient(app)


def test_the_text_of_a_judgment_is_the_one_its_offsets_count_in(client, tmp_path):
    text = "Heading\n\n\u0928\U0001d538 The appeal is allowed."
    record = {"document_id": "J1", "title": "A v B", "decision_date": "2001-02-03", "text": text}
    made = library_client(tmp_path, client, [record, {"document_id": "J2", "text": "other"}])
    me, where = {"X-Actor-Id": "tomasz"}, f"/api/runs/{RUN}/library/"
    found = made.get(where + "J1", headers=me).json()
    start = text.index("The appeal")
    assert found["text"][start : start + 10] == "The appeal" and found["length"] == len(text)
    assert (found["title"], found["source_version"]) == ("A v B", "clean_v1")
    assert made.get(where + "J1").status_code == 400
    assert made.get(where + "J9", headers=me).status_code == 404
    assert made.get(where + "J1", headers=me, params={"version": "../x"}).status_code == 422
    assert made.get(where + "J1", headers=me, params={"version": "rag_plain"}).status_code == 503


def test_without_a_library_the_judgment_is_unavailable_and_not_unknown(client, tmp_path):
    app = create_app(client.folder.parent, tmp_path / "web", library=lambda: None)
    reply = TestClient(app).get(f"/api/runs/{RUN}/library/J1", headers={"X-Actor-Id": "tomasz"})
    assert reply.status_code == 503


@needs_data
def test_a_recorded_citation_is_found_in_the_judgment_the_api_returns(client):
    recorded = json.loads((ROOT / "docs" / "fixtures" / "investigation_run.json").read_text("utf-8"))
    cited = [e for i in recorded["investigation"].values() for e in i["evidence"]][:5]
    assert cited
    for e in cited:
        found = get(client, f"library/{e['document_id']}", version=e["source_version"])
        assert found["text"][e["start"] : e["end"]] == e["quote"]
        assert found["source_text_sha256"] == e["source_text_sha256"]


def test_typing_a_response_neither_drops_nor_adds_anything(client):
    """The declared shapes describe the saved view. They do not change it."""
    from vaidh.core.db import Store
    from vaidh.supervisor import view

    store = Store(client.folder / "state.sqlite", RUN, readonly=True)
    try:
        for actor in ("ingrid", "tomasz", "olga", "pavel"):
            world = store.load_state("world")
            scope = Scope.model_validate(next(a for a in world["actors"] if a["actor_id"] == actor)["scope"])
            assert get(client, "state", actor) == json.loads(json.dumps(view.state(store, scope)))
            assert get(client, "proposals", actor) == json.loads(json.dumps(view.proposals(store, scope)))
            assert get(client, "windows", actor) == json.loads(json.dumps(view.windows(store, scope)))
    finally:
        store.close()


@pytest.mark.parametrize("name", ["story_run", "investigation_run", "window_run"])
def test_the_declared_shapes_fit_every_recorded_response(name):
    recorded = json.loads((ROOT / "docs" / "fixtures" / f"{name}.json").read_text("utf-8"))

    def same(shape, value):
        made = shape.model_validate(value, strict=True).model_dump(mode="json", exclude_unset=True)
        assert made == value

    for number in recorded.get("investigation", {}).values():
        same(api_models.Investigation, number)
    if "missing_evidence" in recorded:
        same(api_models.MissingEvidence, recorded["missing_evidence"])
    for row in recorded.get("windows", []):
        same(api_models.WindowView, row)
    for row in recorded.get("proposals", []):
        same(api_models.ProposalLine, row)
    for row in recorded.get("impact", {}).values():
        same(api_models.Impact, row)
    if "break" in recorded:
        same(api_models.BreakReport, recorded["break"]["report"])
    for one in recorded.get("people", {}).values():
        same(api_models.ApprovalList, one["approvals"])
        same(api_models.MemoryView, one["memory"])


def test_the_schema_on_file_is_that_of_the_code_and_leaves_no_record_open():
    app = create_app()
    schema = app.openapi()
    on_file = json.loads((ROOT / "docs" / "openapi.json").read_text("utf-8"))
    assert on_file == schema, "run scripts/build_api_docs.py"
    named = {
        "proposals": "ProposalView",
        "approvals": "ApprovalRecord",
        "items": "Item",
        "receipts": "Receipt",
        "calendar": "Effect",
        "research": "ResearchRecord",
    }
    shapes = schema["components"]["schemas"]
    for field, shape in named.items():
        assert shapes["State"]["properties"][field]["items"] == {"$ref": f"#/components/schemas/{shape}"}
    assert shapes["BreakReport"]["properties"]["result"]["anyOf"][0]["$ref"].endswith("/BreakResult")
