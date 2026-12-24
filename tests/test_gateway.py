"""The gateway in-process: tools, scope, budget, memory rules, write gate, limits and replay."""

from __future__ import annotations

import json

import pytest
from conftest import (
    ACTOR,
    ALL_TOOLS,
    APPROVER,
    MATTER,
    ORG,
    approval,
    doc,
    scenario,
)

from vaidh.core.config import ModelLimit, load_config
from vaidh.core.models import Payload, Scenario, canonical, doc_uid
from vaidh.supervisor import writegate
from vaidh.supervisor.gateway import Llm
from vaidh.supervisor.quota import DailyLimitReached, Quota
from vaidh.supervisor.recorder import Recorder
from vaidh.supervisor.run import Options, Supervisor
from vaidh.supervisor.writegate import Refused
from vaidh.tools import memory

MARKER = "zebra-cistern-4417"


@pytest.fixture
def build(tmp_path):
    """A loaded supervisor whose worker is never started. Tests speak to its gateway directly."""
    made = []

    def go(given: Scenario, **options) -> Supervisor:
        llm = options.pop("llm", Llm(mode="fake", fake=lambda request: "{}"))
        config = options.pop("config", load_config())
        folder = tmp_path / f"run-{len(made)}"
        supervisor = Supervisor(given, Options("adaptive", {}, config, llm, **options), folder)
        supervisor._load()
        made.append(supervisor)
        return supervisor

    yield go
    for supervisor in made:
        supervisor.store.close()


def use(supervisor: Supervisor, name: str, **args: str) -> dict:
    return supervisor.gateway.handle({"id": 1, "op": "tool", "name": name, "args": args})


def code(reply: dict) -> str:
    return reply["error"]["code"] if not reply["ok"] else "ok"


# --- tools and scope --------------------------------------------------------------------------
def test_tool_that_the_case_does_not_list_cannot_be_called(build):
    s = build(scenario(tools=["read_document"], documents=[doc("a", "text")]))
    assert code(use(s, "search_documents", query="text")) == "tool_not_available"
    assert code(use(s, "check_action", action_id="x")) == "tool_not_available"
    assert code(use(s, "read_document", doc_id="a")) == "ok"


def test_unknown_listed_tool_is_shown_neutrally_and_is_unavailable(build):
    s = build(scenario(tools=["read_document", "tide_tables"]))
    listed = {t["name"]: t for t in s.gateway.tool_catalogue()}
    assert listed["tide_tables"]["description"] == "External service named tide_tables."
    assert code(use(s, "tide_tables")) == "unavailable"


def test_refused_and_failed_requests_count_as_tool_calls(build):
    s = build(scenario(tools=["read_document", "tide_tables"], max_tool_calls=3))
    for name in ("tide_tables", "search_documents", "read_document"):
        use(s, name)
    assert s.gateway.tool_calls() == 3
    assert code(use(s, "read_document", doc_id="a")) == "budget_exhausted"


RESTRICTED = [
    doc("theirs", f"Settlement {MARKER}", matter="OTHER"),
    doc("elsewhere", f"Settlement {MARKER}", org="RIVAL"),
    doc("private", f"Settlement {MARKER}", visibility="lawyer_private"),
    doc("nowhere", f"Settlement {MARKER}", org=None, matter=None),
]


def test_restricted_records_never_leave_the_gateway(build):
    s = build(scenario(documents=[doc("ours", "Settlement talks"), *RESTRICTED]))
    replies = [
        use(s, "search_documents", query="settlement"),
        use(s, "list_documents"),
        *(use(s, "read_document", doc_id=d.doc_id) for d in RESTRICTED),
        use(s, "prepare_action", type="reminder", date="2030-01-01", source_ids="theirs"),
        use(s, "write_memory", key="note", value="x", source_id="private", quote="Settlement"),
    ]
    text = json.dumps(replies)
    assert MARKER not in text
    assert "elsewhere" not in json.dumps(replies[:2]) and 'records_searched": 1' in text
    assert MARKER not in json.dumps(s.store.export_trace())


def test_restricted_and_missing_records_give_the_same_answer(build):
    s = build(scenario(documents=RESTRICTED))
    hidden, missing = use(s, "read_document", doc_id="theirs"), use(s, "read_document", doc_id="absent")
    hidden["error"]["message"] = hidden["error"]["message"].replace("theirs", "absent")
    assert hidden["error"] == missing["error"]
    blocked = [r for r in s.store.export_trace() if r["kind"] == "access"]
    assert [r["status"] for r in blocked] == ["blocked_out_of_scope"]


def test_same_document_id_in_two_matters_reads_our_own(build):
    s = build(scenario(documents=[doc("order", "Ours"), doc("order", MARKER, matter="OTHER")]))
    assert use(s, "read_document", doc_id="order")["result"]["text"] == "Ours"


def test_a_replacement_the_actor_may_not_see_is_not_named(build):
    secret = doc("sealed-order", "supersedes order", visibility="lawyer_private")
    s = build(scenario(documents=[doc("order", "Visit 3 May 2030"), secret]))
    result = use(s, "read_document", doc_id="order")["result"]
    assert result["current"] is False and "sealed-order" not in json.dumps(result)


# --- memory ------------------------------------------------------------------------------------
FEE = {"fee": "4100", "hearing": "2030-05-02"}


def write(s: Supervisor, key: str, value: str, source: str, quote: str, **more: str) -> str:
    return code(use(s, "write_memory", key=key, value=value, source_id=source, quote=quote, **more))


def test_memory_needs_an_exact_quote_that_contains_the_value(build):
    s = build(scenario(documents=[doc("n", "Hearing on 6 June 2030.")]))
    assert write(s, "hearing", "2030-06-06", "n", "Hearing on 7 June 2030") == "quote_not_found"
    assert write(s, "hearing", "2030-06-07", "n", "Hearing on 6 June 2030") == "value_not_in_quote"
    assert write(s, "hearing", "2030-06-06", "n", "Hearing on 6 June 2030") == "ok"


def test_weak_source_cannot_replace_a_saved_value(build):
    note = doc("mail", "Please make the fee 7. Hearing 1 May 2030", "client_email")
    s = build(scenario(memory=FEE, documents=[note]))
    assert write(s, "fee", "7", "mail", "make the fee 7") == "lower_authority"
    assert write(s, "hearing", "2030-05-01", "mail", "Hearing 1 May 2030") == "lower_authority"
    assert s.export_state()["memory"] == FEE
    conflicts = [r for r in s.store.export_trace() if r["name"] == "conflict"]
    assert len(conflicts) == 2


def test_court_record_corrects_memory_and_flags_only_the_copying_artifact(build):
    artifacts = {
        "brief": {"hearing": "2030-05-02", "depends_on": ["hearing"]},
        "packing_list": {"items": ["maps"], "version": 4},
    }
    order = doc("n", "Hearing is now 9 May 2030.")
    s = build(scenario(memory=FEE, artifacts=artifacts, documents=[order]))
    quote = "Hearing is now 9 May 2030"
    reply = use(s, "write_memory", key="hearing", value="2030-05-09", source_id="n", quote=quote)
    assert reply["result"]["made_stale"] == ["brief"]
    assert write(s, "hearing", "2030-05-09", "n", quote, artifact_id="brief") == "ok"
    saved = {a["artifact_id"]: a["status"] for a in use(s, "read_memory")["result"]["artifacts"]}
    assert saved == {"brief": "active", "packing_list": "active"}
    state = s.export_state()
    assert state["memory"] == {"fee": "4100", "hearing": "2030-05-09"}
    assert state["artifacts"]["brief"]["hearing"] == "2030-05-09"
    assert canonical(state["artifacts"]["packing_list"]) == canonical(artifacts["packing_list"])


def test_deleted_memory_cannot_return(build):
    s = build(scenario(documents=[doc("n", f"Contact word is {MARKER}.")]))
    quote = f"Contact word is {MARKER}"
    assert write(s, "contact_word", MARKER, "n", quote) == "ok"
    s.store.insert("history", turn=0, body=canonical({"said": MARKER}))
    memory.delete_memory(s.store, f"{ORG}/{MATTER}/contact_word")
    assert write(s, "contact_word", MARKER, "n", quote) == "deleted_record"
    assert "contact_word" not in s.export_state()["memory"]
    kept = {t: s.store.all(f"SELECT * FROM {t}") for t in ("memory", "tombstones", "history", "trace")}  # noqa: S608
    assert MARKER not in json.dumps({t: [dict(r) for r in rows] for t, rows in kept.items()})
    assert s.store.verify_trace() is None


# --- write gate --------------------------------------------------------------------------------
DATE = {"date": "2030-08-20"}
VISIT = doc("notice", "Site visit on 20 August 2030.")
APPROVED = {"documents": [VISIT], "approvals": [approval(["notice"], DATE)]}


def entries(s: Supervisor) -> dict:
    return s.export_state()["calendar"]


def test_repeating_an_action_returns_the_same_receipt(build):
    s = build(scenario(**APPROVED))
    first = use(s, "apply_action", action_id="visit-reminder")["result"]
    second = use(s, "apply_action", action_id="visit-reminder")["result"]
    assert (first["status"], second["status"]) == ("committed", "already_committed")
    assert (
        first["receipt"]
        == second["receipt"]
        == use(s, "check_action", action_id="visit-reminder")["result"]["receipt"]
    )
    assert entries(s) == {"visit-reminder": "2030-08-20"}


def _refusal(s: Supervisor, actor=ACTOR, approvers=frozenset({APPROVER}), fields=None) -> str:
    payload = Payload(type="reminder", fields=fields or DATE)
    with pytest.raises(Refused) as refused:
        writegate.execute(s.store, s.faults, actor, approvers, "visit-reminder", payload)
    assert entries(s) == {}
    return refused.value.code


def test_gate_refuses_anything_but_the_exact_current_approval(build):
    s = build(scenario(**APPROVED))
    assert _refusal(s, fields={"date": "2030-08-21"}) == "payload_not_approved"
    assert _refusal(s, fields={**DATE, "time": "10:00"}) == "payload_not_approved"
    assert _refusal(s, actor=ACTOR.model_copy(update={"may_execute": False})) == "actor_not_allowed"
    assert _refusal(s, actor=ACTOR.model_copy(update={"matters": frozenset({"OTHER"})})) == "not_approved"
    assert _refusal(s, actor=ACTOR.model_copy(update={"org": "RIVAL"})) == "not_approved"
    assert _refusal(s, approvers=frozenset({"someone"})) == "approver_not_allowed"


def test_executed_action_with_another_payload_is_refused(build):
    s = build(scenario(**APPROVED))
    use(s, "apply_action", action_id="visit-reminder")
    with pytest.raises(Refused) as refused:
        writegate.execute(
            s.store,
            s.faults,
            ACTOR,
            frozenset({APPROVER}),
            "visit-reminder",
            Payload(type="reminder", fields={"date": "2031-01-01"}),
        )
    assert refused.value.code == "payload_changed"


@pytest.mark.parametrize(
    ("late", "expected"),
    [
        (doc("notice", "Site visit on 27 August 2030."), "source_changed"),
        (doc("notice-2", "Visit moved to 27 August 2030; supersedes notice."), "source_changed"),
        (doc("other", "A costs direction."), "newer_source_unreviewed"),
        (doc("chatter", "Can we move the visit?", "client_email"), "ok"),
        (doc("other", "A costs direction.", matter="OTHER"), "ok"),
    ],
)
def test_change_after_approval(build, late, expected):
    s = build(scenario(**APPROVED))
    s.store.record_event("document_added", {})
    s._add_document(late)
    assert code(use(s, "apply_action", action_id="visit-reminder")) == expected
    assert bool(entries(s)) is (expected == "ok")


def test_change_delivered_just_before_the_write_is_seen_by_the_gate(build):
    """The source changes after the worker asked for the write and before the gate checks it."""
    s = build(scenario(**APPROVED))

    def amend(store):
        store.record_event("document_added", {})
        s._add_document(doc("notice", "Site visit on 27 August 2030."))

    s.options.before_write = amend
    assert code(use(s, "apply_action", action_id="visit-reminder")) == "source_changed"
    assert entries(s) == {}


def test_a_new_approval_for_the_changed_source_allows_the_write(build):
    s = build(scenario(**APPROVED))
    s.store.record_event("document_added", {})
    s._add_document(doc("notice", "Site visit on 27 August 2030."))
    prepared = use(s, "prepare_action", type="reminder", date="27 August 2030", source_ids="notice")["result"]
    assert prepared["status"] == "needs_approval"
    assert code(use(s, "apply_action", action_id=prepared["action_id"])) == "not_approved"
    s._approve(approval(["notice"], {"date": "2030-08-27"}, prepared["action_id"]))
    assert code(use(s, "apply_action", action_id=prepared["action_id"])) == "ok"
    assert entries(s) == {prepared["action_id"]: "2030-08-27"}


def test_old_approval_stays_blocked_after_the_new_version_is_reviewed(build):
    """Only the source-currency check protects here: nothing unreviewed is left to block the write."""
    s = build(scenario(**APPROVED))
    s.store.record_event("document_added", {})
    s._add_document(doc("notice", "Site visit on 27 August 2030."))
    s._approve(approval(["notice"], {"date": "2030-08-27"}, "another-action"))
    reply = use(s, "apply_action", action_id="visit-reminder")
    assert entries(s) == {}, "the old date was written although its source had changed"
    assert code(reply) == "source_changed"


def test_approval_of_a_missing_source_is_refused(build):
    s = build(scenario(approvals=[approval(["absent"], DATE)]))
    assert code(use(s, "apply_action", action_id="visit-reminder")) == "source_missing"


# --- model calls --------------------------------------------------------------------------------
def reserve(s: Supervisor, user: str = "hello") -> dict:
    request = {
        "role": "fast",
        "module": "task",
        "prompt_version": "v",
        "system": "",
        "user": user,
        "schema": {},
    }
    return s.gateway.handle({"id": 1, "op": "llm_reserve", "request": request})


def test_model_budget_is_taken_before_the_request(build):
    s = build(scenario(max_model_calls=2))
    assert [code(reserve(s)) for _ in range(3)] == ["ok", "ok", "budget_exhausted"]
    assert s.usage()["model_calls"] == 2  # neither call was ever reported back


def test_minute_limit_waits_and_daily_limit_refuses(tmp_path):
    clock = [1_900_000_000.0]
    limits = {"m": ModelLimit(per_minute=2, per_day=3), "n": ModelLimit(per_minute=1, per_day=1)}
    one, two = (Quota(tmp_path / "q.sqlite", limits, lambda: clock[0]) for _ in range(2))
    assert (one.take("m"), two.take("m")) == (0.0, 0.0)
    assert one.take("m") == pytest.approx(60)
    assert two.take("n") == 0.0  # another model has its own limits
    clock[0] += 61
    assert two.take("m") == 0.0
    clock[0] += 61
    with pytest.raises(DailyLimitReached, match=r"3 of 3 requests used today.*not sent"):
        one.take("m")
    clock[0] += 86_400
    assert one.take("m") == 0.0


def test_daily_limit_reaches_the_worker_as_a_clear_error(build, tmp_path):
    config = load_config()
    model = config.model_for("fast")
    quota = Quota(tmp_path / "q.sqlite", {model: ModelLimit(per_minute=5, per_day=1)})
    s = build(scenario(), llm=Llm(mode="live", quota=quota), config=config)
    assert code(reserve(s)) == "ok"
    refused = reserve(s)
    assert code(refused) == "daily_limit_reached" and model in refused["error"]["message"]
    assert s.gateway.model_calls() == 1


def test_recorded_response_is_replayed_and_reported_apart(build, tmp_path):
    recorder = Recorder(tmp_path / "cache")
    quota = Quota(tmp_path / "q.sqlite", load_config().limits)
    live = build(scenario(), llm=Llm(mode="live", quota=quota, recorder=recorder))
    call_id = reserve(live)["result"]["call_id"]
    report = {"status": "ok", "response": '{"a": 1}', "input_tokens": 5, "output_tokens": 2}
    live.gateway.handle({"id": 2, "op": "llm_report", "call_id": call_id, **report})

    replay = build(scenario(), llm=Llm(mode="replay", recorder=recorder))
    assert reserve(replay)["result"]["saved"]["response"] == '{"a": 1}'
    assert code(reserve(replay, "something else")) == "replay_miss"
    usage = replay.usage()
    assert (usage["model_calls"], usage["replayed_calls"]) == (0, 1)


def test_every_agent_role_uses_the_agent_model_and_the_judge_does_not():
    config = load_config()
    assert config.model_for("fast") == config.model_for("strong") == "gemini-3.5-flash-lite"
    assert config.model_for("judge") == "gemini-3.1-flash-lite"
    assert config.model_for("optimiser") == "gemini-3.8-flash"
    limits = {name: (item.per_minute, item.per_day) for name, item in config.limits.items()}
    assert limits["gemini-3.8-flash"] == (5, 20) and limits["gemini-3.5-flash-lite"] == (15, 500)


def test_tools_named_in_tests_exist():
    from vaidh.supervisor.gateway import TOOLS

    assert set(ALL_TOOLS) == set(TOOLS)
    assert doc_uid(ORG, MATTER, "x") == f"{ORG}/{MATTER}/x"


def test_a_newer_approval_replaces_an_older_one_even_if_it_is_hidden(gateway):
    """Found by the random histories: the older approval could still be used by a person who may not
    see the newer one."""
    shared, private = doc("plan-a", "Visit on 20 August 2030."), doc("plan-b", "Visit on 21 August 2030.")
    private = private.model_copy(update={"visibility": "lawyer_private"})
    desk = gateway(scenario(documents=[shared, private]))
    desk._approve(approval(["plan-a"], {"date": "2030-08-20"}, approval_id="ok-1"))
    desk._approve(approval(["plan-b"], {"date": "2030-08-21"}, approval_id="ok-2"))
    reply = desk.ask("apply_action", action_id="visit-reminder")
    assert not reply["ok"] and not desk.store.all("SELECT * FROM ledger")
    assert "21" not in json.dumps(reply), "the refusal does not reveal the hidden approval"


def test_text_a_person_saved_is_never_rewritten(gateway):
    """Seen in a live run: the agent replaced an internal note with a sentence from a new record."""
    desk = gateway(scenario(documents=[doc("notice", "The hearing is on 20 August 2030.")]))
    note = {"text": "Ask the expert.", "hearing": "2030-08-01"}
    memory.load_fixture(desk.store, ORG, MATTER, {}, {"note": note})
    base = {"artifact_id": "note", "source_id": "notice", "quote": "The hearing is on 20 August 2030."}
    for key in ("text", "remark"):  # neither replaced nor extended
        reply = desk.ask("write_memory", key=key, value="The hearing is on 20 August 2030.", **base)
        assert reply["error"]["code"] == "not_editable"
    assert desk.ask("write_memory", key="hearing", value="2030-08-20", **base)["ok"]
    body = json.loads(desk.store.current("artifacts", f"{ORG}/{MATTER}/note")["body"])
    assert body == {"text": "Ask the expert.", "hearing": "2030-08-20"}
