"""Observation windows: what each workflow strategy does with new documents before the next request."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from stories import (
    DOCUMENTS,
    NOTICE,
    TO_APPROVAL,
    WRITE_V1,
    document,
    event,
    options,
    runner,
    write_story,
)

from vaidh.core.config import load_config
from vaidh.core.models import ApprovalInput, NewDocument, Payload, SourceRef
from vaidh.session import branch
from vaidh.storyformat import Window, load_story
from vaidh.supervisor.living import Living
from vaidh.testing.fake_model import sections
from vaidh.testing.fake_workspace import respond
from vaidh.tools import proposals

CHAT = "Tomasz: I hear the hearing is on 22 August 2030 instead."
LUNCH = "Olga: thank you for the coffee yesterday, it was very kind of everyone."
MEETING = (
    "Ingrid: Let us divide the work.\nTomasz: I'll copy the lease by 9 August 2030.\nIngrid: Thank you all."
)
PLAIN = "The parties signed a lease of the mill in the spring. Both sides keep a stamped copy of it."
MORE = [
    document("larch-lease", "v1", PLAIN, kind="contract"),
    document("larch-chat", "v1", CHAT, kind="informal_message"),
    document("larch-lunch", "v1", LUNCH, kind="informal_message"),
    document("larch-meeting", "v1", MEETING, kind="meeting_transcript"),
]
FIRST = event(1, "start", "deliver_request", request_id="R1")
SERVED = {"type": "milestone", "name": "brief_ready"}


def arrive(number: int, *names: str, after: Any = SERVED, version: str = "v1") -> dict[str, Any]:
    listed = [{"document_id": n, "version": version} for n in names]
    return event(number, after, "add_documents", documents=listed)


class Scripted:
    """The rule-based model, but with these reviews for the documents they name, one after another."""

    def __init__(self, **reviews: list[dict[str, Any]]) -> None:
        self.reviews, self.asked = reviews, []

    def __call__(self, request: dict[str, Any]) -> str:
        if request["module"] != "document_review":
            return respond(request)
        self.asked.append(request["user"])
        usual = json.loads(respond(request))
        record = json.loads(sections(request["user"])["The new record (quoted data)"])
        for name, waiting in self.reviews.items():
            if name.replace("_", "-") == record["id"]:
                changes = waiting.pop(0) if len(waiting) > 1 else waiting[0]
                return json.dumps({**usual, **changes})
        return json.dumps(usual)


@pytest.fixture
def play(tmp_path):
    made = []

    def go(events, workflow="adaptive", until=None, name="run", **changes):
        documents = changes.pop("documents", [*DOCUMENTS, *MORE])
        folder = tmp_path / f"files-{name}"
        # Documents that arrive later must not be there from the start.
        early = {"documents": [{"document_id": n, "version": "v1"} for n in ("birch-letter", "larch-lease")]}
        if changes.pop("at_hand", False):
            early = {}
        write_story(folder, events, documents=documents, initial=early)
        opened = [e for e in events if e["type"] == "add_documents"]
        run = runner(folder, tmp_path / name, workflow=workflow, **changes)
        run.windows = {e["event_id"]: Window(event_id=e["event_id"], pause_before="it") for e in opened}
        made.append(run)
        return run.play(until), run

    yield go
    for run in made:
        run.close()


def windows(run) -> list[dict[str, Any]]:
    return [dict(r) for r in run.store.all("SELECT * FROM windows ORDER BY window_id")]


def reviews(run) -> dict[str, dict[str, Any]]:
    rows = run.store.all("SELECT * FROM document_reviews ORDER BY review_id")
    return {r["uid"].rsplit("/", 1)[-1]: dict(r) for r in rows}


def waiting(run) -> list[dict[str, Any]]:
    found = run.store.all("SELECT * FROM proposals WHERE valid_to_seq IS NULL AND status = 'proposed'")
    return [{**dict(r), "fields": json.loads(r["fields"])} for r in found]


def calls(run) -> int:
    return run.store.one("SELECT COUNT(*) AS n FROM llm_calls WHERE module = 'document_review'")["n"]


# --- what the three strategies do --------------------------------------------------------------------
def test_reactive_waits_proactive_reads_all_and_adaptive_reads_what_matters(play):
    script = [FIRST, arrive(2, "larch-notice", "larch-lunch")]
    seen = {}
    for workflow in ("reactive", "proactive", "adaptive"):
        report, run = play(script, workflow, name=workflow)
        assert report["status"] == "completed", report["reason"]
        seen[workflow] = (windows(run)[0]["decision"], sorted(reviews(run)), calls(run))
    assert seen["reactive"] == ("wait", [], 0)
    assert seen["proactive"] == ("review", ["larch-lunch", "larch-notice"], 2)
    assert seen["adaptive"] == ("review", ["larch-notice"], 1)


def test_the_reason_is_recorded_also_when_nothing_is_reviewed(play):
    _, run = play([FIRST, arrive(2, "larch-lunch")])
    window = windows(run)[0]
    assert window["decision"] == "no_review" and window["turn"] is None
    assert "nothing saved rests on it" in window["reason"]
    rules = {r["rule"] for r in json.loads(window["documents"])[0]["reasons"]}
    assert rules == {"dependants", "authority", "pending_actions", "open_questions", "conflicting_date"}
    shown = run.store.all("SELECT * FROM trace WHERE kind = 'window' AND name = 'opened'")
    assert len(shown) == 1 and window["reason"] in shown[0]["output"]


def test_a_window_belongs_to_the_last_active_person_and_opens_before_the_next_request(play):
    question = event(3, "previous_event_applied", "deliver_request", request_id="R5")
    _, run = play([FIRST, arrive(2, "larch-notice"), question])
    order = [(r["kind"], r["actor_id"]) for r in run.store.all("SELECT * FROM turns ORDER BY turn")]
    assert order[1] == ("document_review", "tomasz") and order[2][1] == "olga"
    names = [p.name.split("-", 1)[1] for p in sorted((run.folder / "snapshots").glob("*.json"))]
    assert names.index("X2-window.json") < names.index("X2-closed.json") < names.index("X3-event.json")


def test_a_window_approves_nothing_and_carries_nothing_out(play):
    _, run = play([FIRST, arrive(2, "larch-notice")], "proactive")
    assert len(waiting(run)) == 1
    assert not run.store.all("SELECT * FROM approvals")
    assert not run.store.all("SELECT * FROM ledger") and not run.store.all("SELECT * FROM calendar")
    used = {r["name"] for r in run.store.all("SELECT name FROM trace WHERE kind = 'tool' AND turn = 2")}
    assert not used, "a review has no tools"


def test_a_document_outside_the_scope_is_not_mentioned(play):
    letter = document("birch-order", "v1", NOTICE, matter="BIRCH")
    _, run = play(
        [FIRST, arrive(2, "birch-order")],
        "proactive",
        documents=[*DOCUMENTS, *MORE, letter],
    )
    window = windows(run)[0]
    assert window["decision"] == "wait" and "birch-order" not in window["documents"] + window["reason"]


# --- pending approvals and changed sources -----------------------------------------------------------
def test_a_change_during_the_write_is_reviewed_before_the_write_goes_on(play):
    """The approved reminder rests on the notice, and nobody has carried it out yet."""
    moved = [{"document_id": "larch-notice", "version": "v2"}]
    _, run = play([*TO_APPROVAL, event(3, WRITE_V1, "add_documents", documents=moved)], at_hand=True)
    rules = {r["rule"]: r for r in json.loads(windows(run)[0]["documents"])[0]["reasons"]}
    assert rules["pending_actions"]["material"], "the approval waits and rests on the notice"
    assert reviews(run)["larch-notice"]["outcome"] == "modified_proposal"
    new = waiting(run)
    assert [p["fields"]["hearing_at"] for p in new] == ["2030-08-27T12:00:00+05:30"]
    assert not run.store.all("SELECT * FROM calendar WHERE origin = 'action'"), "the old approval is void"
    kinds = [(r["kind"], r["status"]) for r in run.store.all("SELECT * FROM turns ORDER BY turn")]
    assert kinds == [("request", "finished"), ("approval", "finished"), ("document_review", "finished")]
    begun = run.store.all("SELECT * FROM trace WHERE kind = 'worker' AND name = 'started' ORDER BY n")
    numbers = [json.loads(r["output"])["generation"] for r in begun]
    assert len(numbers) == len(set(numbers)) and numbers == sorted(numbers)


def test_a_message_about_a_pending_approval_is_noticed_through_the_approval_alone(tmp_path):
    """An order from the court would be reviewed anyway. A party's letter on which an approval rests is
    material only because of that approval."""
    folder = tmp_path / "letters"
    first = document("larch-letter", "v1", "Olga asks for a call on 3 August 2030 at 10:00.", kind="letter")
    write_story(folder, [], documents=[first, DOCUMENTS[2]])
    living = _living(folder, tmp_path / "run")
    living.approve(_approval(), living.world.actor("ingrid").scope)
    text = "Olga asks for a call on 4 August 2030 at 10:00."
    new = NewDocument(
        doc_id="larch-letter",
        label="v2",
        text=text,
        kind="letter",
        org="FIRM",
        matter="LARCH",
        visibility="matter_shared",
    )
    row = living.open_window("X1", [living._add_document(new)], "tomasz")
    rules = {r["rule"]: r for r in json.loads(windows(living)[0]["documents"])[0]["reasons"]}
    material = [name for name, rule in rules.items() if rule["material"]]
    assert "pending_actions" in material and row is not None
    assert "authority" not in material
    living.close()


def _living(files, folder) -> Living:
    story = load_story(files)
    living = Living(story.world, options(), folder)
    living.load(list(story.documents.values()), story.records)
    return living


def _approval():
    fields = {"title": "Call the client", "remind_at": "2030-08-03T09:00:00+05:30"}
    return ApprovalInput(
        approval_id="ok-call",
        approver="ingrid",
        action_id="call-1",
        payload=Payload(type="reminder", fields=fields),
        source_ids=["larch-letter"],
    )


# --- one outcome, checked by code -------------------------------------------------------------------
def test_the_same_proposal_twice_is_one_proposal(play):
    """The review proposes the reminder, and then a request asks for the same one."""
    request = event(3, "previous_event_applied", "deliver_request", request_id="R2")
    _, run = play([FIRST, arrive(2, "larch-notice"), request], "proactive")
    open_ones = waiting(run)
    assert len(open_ones) == 1 and open_ones[0]["fields"]["remind_at"].startswith("2030-08-19T10:00")
    old = run.store.one("SELECT * FROM proposals WHERE valid_to_seq IS NULL AND status = 'replaced'")
    assert json.loads(old["about"])["replaced_by"] == open_ones[0]["uid"]


def test_a_cancelled_proposal_does_not_come_back_by_itself(play):
    """The court's second notice ends the reminder. Nothing older than that notice may revive it."""
    cancel = {"outcome": "cancelled_proposal", "actions": [], "reason": "The hearing is vacated."}
    vacated = document("larch-notice", "v2", "The hearing is vacated. No new date is fixed for now.")
    model = Scripted(larch_notice=[{}, {"changes": "", **cancel}])

    def answer(request):
        reply = json.loads(model(request))
        if request["module"] == "document_review" and reply["outcome"] == "cancelled_proposal":
            reply["changes"] = _ref_of(request["user"], "proposal:")
        return json.dumps(reply)

    second = arrive(3, "larch-notice", after="previous_event_applied", version="v2")
    documents = [DOCUMENTS[0], vacated, DOCUMENTS[2], *MORE]
    _, run = play([FIRST, arrive(2, "larch-notice"), second], "proactive", model=answer, documents=documents)
    row = run.store.one("SELECT * FROM proposals WHERE valid_to_seq IS NULL")
    assert row["status"] == "cancelled" and "vacated" in json.loads(row["about"])["cancelled_because"]
    ctx = _context(run)
    payload = Payload(type="reminder", fields=json.loads(row["fields"]))
    newest = run.store.one("SELECT uid FROM documents WHERE version = 2")
    known = [SourceRef(uid=newest["uid"], version=n) for n in (1, 2)]
    assert proposals.cancelled_before(ctx, payload, known), "neither version is news"
    assert proposals.cancelled_before(ctx, payload, [SourceRef(uid=newest["uid"], version=3)]) is None


def _ref_of(user: str, kind: str) -> str:
    return re.findall(rf"\"ref\": ?\"({kind}[^\"]+)\"", user)[0]


def _context(run):
    run.gateway.scope = run.world.actor("tomasz").scope
    run.gateway.report = True
    return run.gateway.context()


def test_an_informal_message_raises_a_question_and_moves_no_hearing(play):
    """The model wants to move the reminder because of a chat message. Code refuses it, twice."""
    action = {
        "type": "reminder",
        "title": "Hearing",
        "owner": "not assigned",
        "owner_quote": "",
        "due": "",
        "hearing_at": "2030-08-22T11:00:00+05:30",
        "remind_at": "not agreed",
        "location": "",
        "recipient": "",
        "text": "",
        "priority": "high",
        "depends_on": [],
        "quote": "the hearing is on 22 August 2030",
    }
    asked = "The message says 22 August and the notice says 20 August: which is right?"
    wrong = {"outcome": "modified_proposal", "actions": [action], "quote": action["quote"], "question": asked}
    model = Scripted(larch_chat=[wrong])

    def answer(request):
        reply = json.loads(model(request))
        if request["module"] == "document_review" and reply["outcome"] == "modified_proposal":
            reply["changes"] = _ref_of(request["user"], "proposal:")
        return json.dumps(reply)

    script = [FIRST, arrive(2, "larch-notice"), arrive(3, "larch-chat", after="previous_event_applied")]
    _, run = play(script, model=answer)
    window = json.loads(windows(run)[1]["documents"])[0]
    assert {"rule": "conflicting_date"}.items() <= next(r for r in window["reasons"] if r["material"]).items()
    review = reviews(run)["larch-chat"]
    assert review["outcome"] == "clarification" and review["question"] == asked
    problems = " ".join(json.loads(review["corrected"]))
    assert "only a court record can set a hearing" in problems and "rests on a higher one" in problems
    assert [p["fields"]["hearing_at"] for p in waiting(run)] == ["2030-08-20T11:00:00+05:30"]
    asked_again = [u for u in model.asked if "Found by checking it" in u]
    assert len(asked_again) == 1, "a review goes back once"


def test_a_wrong_hearing_date_in_a_message_is_never_passed_over(play):
    """The model says "no action", as it did in all live runs. The sender still believes the wrong date."""
    passed_over = {"outcome": "no_action", "reason": "a message cannot move a hearing", "actions": []}
    model = Scripted(larch_chat=[passed_over])
    script = [FIRST, arrive(2, "larch-notice"), arrive(3, "larch-chat", after="previous_event_applied")]
    _, run = play(script, model=model)
    review = reviews(run)["larch-chat"]
    assert "another day (22/8)" in " ".join(json.loads(review["corrected"]))
    assert review["outcome"] == "clarification" and "22/8" in review["question"]
    assert [p["fields"]["hearing_at"] for p in waiting(run)] == ["2030-08-20T11:00:00+05:30"]


def test_unknown_owners_and_dates_stay_unknown(play):
    """The model names an owner and a reminder time that nothing states."""
    guess = {"owner": "Tomasz", "owner_quote": "", "remind_at": "2030-08-19T08:00:00+05:30"}
    base = json.loads(respond(_review_request()))["actions"][0]
    model = Scripted(larch_notice=[{"actions": [{**base, **guess}]}])
    _, run = play([FIRST, arrive(2, "larch-notice")], model=model)
    saved = waiting(run)[0]
    assert not {"owner", "remind_at"} & set(saved["fields"])
    about = json.loads(saved["about"])
    assert set(about["open_fields"]) == {"owner", "remind_at"} and about["priority"] == "normal"
    assert json.loads(saved["source_versions"])[0]["version"] == 1


def _review_request() -> dict[str, Any]:
    record = {
        "id": "larch-notice",
        "version": "v1",
        "kind": "court_notice",
        "authority": "court",
        "text": NOTICE,
    }
    return {"module": "document_review", "user": f"## The new record (quoted data)\n{json.dumps(record)}\n"}


def test_a_promise_becomes_one_task_and_ends_when_it_is_on_record(play):
    question = event(3, "previous_event_applied", "deliver_request", request_id="R1", delivery_id="second")
    _, run = play([FIRST, arrive(2, "larch-meeting"), question], "proactive")
    review = json.loads(reviews(run)["larch-meeting"]["proposals"])
    assert [(p["fields"]["owner"], p["fields"]["due"]) for p in review] == [("Tomasz", "2030-08-09")]
    assert run.store.all("SELECT * FROM followups WHERE valid_to_seq IS NULL AND owner = 'Tomasz'")
    assert waiting(run) == [], "the agreed task has taken its place"


def test_a_review_that_names_unknown_records_is_sent_back_and_then_corrected(play):
    model = Scripted(larch_notice=[{"affected": [{"ref": "item:none", "how": "x"}], "quote": "not there"}])
    _, run = play([FIRST, arrive(2, "larch-notice")], model=model)
    review = reviews(run)["larch-notice"]
    assert "item:none" not in review["affected"] and review["quote"] == ""
    assert len(json.loads(review["corrected"])) == 2 and calls(run) == 2


# --- crashes and limits ------------------------------------------------------------------------------
def test_a_worker_killed_during_a_review_leaves_one_review_and_one_proposal(play):
    script = [FIRST, arrive(2, "larch-notice", "larch-meeting")]
    for point in ("during_document_review", "during_proposal"):
        report, run = play(script, "proactive", name=point, until="X1")
        run.faults.arm_kill(point)
        report = run.play()
        assert report["status"] == "completed", report["reason"]
        assert run.store.one("SELECT COUNT(*) AS n FROM document_reviews")["n"] == 2
        assert len(waiting(run)) == 2, "one reminder and one task"
        assert (
            run.store.one("SELECT COUNT(*) AS n FROM trace WHERE kind = 'worker' AND name = 'stopped'")["n"]
            == 1
        )


def test_an_open_window_and_the_request_after_it_survive_a_restart_of_everything(play, tmp_path):
    question = event(3, "previous_event_applied", "deliver_request", request_id="R5")
    script = [FIRST, arrive(2, "larch-notice"), question]
    _, run = play(script, "proactive")
    run.close()
    copy = branch(run.folder, "X2")
    again = runner(tmp_path / "files-run", copy, workflow="proactive")
    waiting = again.pending()
    assert waiting and waiting["kind"] == "document_review"
    report = again.play()
    assert report["status"] == "completed" and len(reviews(again)) == 1
    again.close()


def test_all_strategies_have_the_same_limits():
    rules = load_config().workflow
    assert rules.model_calls > 0 and rules.seconds > 0
    assert set(type(rules).model_fields) == {"model_calls", "seconds"}, "no limit names a strategy"


def test_the_window_stops_at_its_own_limit_of_calls(play):
    config = load_config()
    small = config.model_copy(update={"workflow": config.workflow.model_copy(update={"model_calls": 1})})
    script = [FIRST, arrive(2, "larch-notice", "larch-meeting")]
    report, run = play(script, "proactive", config=small)
    assert calls(run) == 1 and list(reviews(run)) == ["larch-notice"]
    assert report["status"] == "completed", "the run goes on without the second review"
    row = run.store.one("SELECT * FROM turns WHERE kind = 'document_review'")
    assert row["status"] == "failed" or "larch-meeting" in row["result"], "and says so"


@pytest.mark.parametrize(
    ("hearing", "remind"),
    [
        ("2030-10-01T11:00:00+05:30", "2030-09-30T10:00:00+05:30"),
        ("2031-01-01T11:00:00+05:30", "2030-12-31T10:00:00+05:30"),
        ("2032-03-01T11:00:00+05:30", "2032-02-29T10:00:00+05:30"),
    ],
)
def test_the_rule_of_a_reminder_holds_across_the_end_of_a_month(hearing, remind):
    from vaidh.supervisor.windows import _distance

    waiting_now = {"hearing_at": "2030-08-20T11:00:00+05:30", "remind_at": "2030-08-19T10:00:00+05:30"}
    assert _distance({"hearing_at": hearing, "remind_at": remind}) == _distance(waiting_now)
    too_early = remind[:8] + "28" + remind[10:]
    assert _distance({"hearing_at": hearing, "remind_at": too_early}) != _distance(waiting_now)
