"""The model client: what is sent, how retries are counted, and that the key never leaks."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from vaidh.worker import llm
from vaidh.worker.client import GatewayError
from vaidh.worker.schemas import AgentStep, Answer, Plan, SessionNotes, TaskStep

KEY = "key-for-tests-only"
SETTINGS = {"thinking_level": "medium", "max_output_tokens": 100, "timeout_seconds": 5}


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setenv(llm.KEY_NAME, KEY)
    client = llm.Gemini()
    sent: list[dict] = []

    def install(reply):
        def generate_content(**request):
            sent.append(request)
            if isinstance(reply, Exception):
                raise reply
            return reply

        client._client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))  # type: ignore[assignment]
        return client

    return SimpleNamespace(install=install, sent=sent)


def test_sdk_may_not_send_uncounted_requests(gemini):
    usage = SimpleNamespace(prompt_token_count=11, candidates_token_count=5, thoughts_token_count=7)
    client = gemini.install(SimpleNamespace(text="{}", usage_metadata=usage))
    reply = client.send("m", "rules", "question", {"type": "object"}, SETTINGS)
    config = gemini.sent[0]["config"]
    assert config.automatic_continuation is False
    assert config.automatic_function_calling.disable is True
    assert config.http_options.retry_options is None and config.http_options.timeout == 5000
    assert (config.temperature, config.top_p, config.top_k) == (None, None, None)
    assert config.response_json_schema == {"type": "object"}
    assert (reply.input_tokens, reply.output_tokens) == (11, 12)


@pytest.mark.parametrize(("status", "transient"), [(429, True), (503, True), (400, False), (403, False)])
def test_error_text_cannot_contain_the_key(gemini, status, transient):
    from google.genai import errors

    body = {"error": {"code": status, "status": "X", "message": f"bad key {KEY}"}}
    client = gemini.install(errors.APIError(status, body))
    with pytest.raises(llm.RequestFailed) as failed:
        client.send("m", "", "", {}, SETTINGS)
    assert KEY not in str(failed.value) and "[redacted]" in str(failed.value)
    assert failed.value.transient is transient


class Desk:
    """Stands in for the gateway: grants every reservation and keeps the reports."""

    def __init__(self, waits: int = 0) -> None:
        self.reserved: list[str] = []
        self.reports: list[dict] = []
        self.waits = waits

    def request(self, op, **fields):
        if op == "llm_report":
            self.reports.append(fields)
            return {}
        if self.waits:
            self.waits -= 1
            raise GatewayError({"code": "rate_limited", "retryable": True, "retry_after": 0.5})
        self.reserved.append(fields["attempt"])
        grant = {"call_id": len(self.reserved), "model": "m", "settings": SETTINGS, "saved": None}
        return grant


GOOD = json.dumps({"memories": []})


@pytest.fixture
def ask(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr(llm, "sleep", slept.append)

    def go(desk: Desk, replies: list, tries: int = 2, **options):
        def send(*_):
            reply = replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return llm.Reply(reply, 1, 1)

        settings = {"max_retries": tries, "retry_wait": 2.0, "max_wait": 60.0}
        prompts = {"session": {"version": "v", "text": ""}}
        model = llm.LanguageModel(desk, prompts, settings)  # type: ignore[arg-type]
        model._gemini = SimpleNamespace(send=send)  # type: ignore[assignment]
        return model.ask("session", "fast", "text", SessionNotes, **options)

    return SimpleNamespace(go=go, slept=slept)


def test_each_resend_is_reserved_and_reported(ask):
    desk = Desk()
    busy = llm.RequestFailed("HTTP 503", True)
    assert ask.go(desk, [busy, busy, GOOD]).memories == []
    assert desk.reserved == ["first", "retry", "retry"]
    assert [r["status"] for r in desk.reports] == ["error", "error", "ok"]
    assert len(ask.slept) == 2


def test_a_caller_can_forbid_resending(ask):
    desk = Desk()
    with pytest.raises(llm.ModelUnavailable, match="HTTP 503"):
        ask.go(desk, [llm.RequestFailed("HTTP 503", True), GOOD], may_resend=lambda: False)
    assert desk.reserved == ["first"]


@pytest.mark.parametrize(
    ("replies", "calls"),
    [([llm.RequestFailed("HTTP 400", False)], 1), ([llm.RequestFailed("HTTP 503", True)] * 3, 3)],
)
def test_requests_stop_after_a_permanent_error_or_the_last_retry(ask, replies, calls):
    desk = Desk()
    with pytest.raises(llm.ModelUnavailable, match="HTTP"):
        ask.go(desk, list(replies))
    assert len(desk.reserved) == calls


def test_only_one_repair_attempt(ask):
    desk = Desk()
    with pytest.raises(llm.ModelUnavailable, match="after one repair"):
        ask.go(desk, ["nonsense", "nonsense", GOOD])
    assert desk.reserved == ["first", "repair"]


def test_waiting_for_the_minute_limit_uses_no_call(ask):
    desk = Desk(waits=3)
    ask.go(desk, [GOOD])
    assert desk.reserved == ["first"] and ask.slept == [0.5] * 3


@pytest.mark.parametrize("schema", [Plan, TaskStep, Answer, AgentStep, SessionNotes])
def test_schemas_stay_inside_what_the_api_supports(schema):
    """Every property is required and nothing uses anyOf, which keeps the output grammar small."""

    def check(node):
        if isinstance(node, dict):
            assert not node.keys() & {"anyOf", "oneOf", "allOf"}
            if "properties" in node:
                assert set(node["required"]) == set(node["properties"])
            for value in node.values():
                check(value)
        elif isinstance(node, list):
            for value in node:
                check(value)

    check(schema.model_json_schema())


def test_waits_double_vary_and_never_pass_the_cap(ask):
    busy = llm.RequestFailed("HTTP 503", True)
    ask.go(Desk(), [busy] * 7 + [GOOD], tries=7)
    longest = [2, 4, 8, 16, 32, 60, 60]
    assert len(ask.slept) == 7
    assert all(top / 2 <= slept <= top for slept, top in zip(ask.slept, longest, strict=True))
    ask.go(Desk(), [busy] * 7 + [GOOD], tries=7)
    assert ask.slept[:7] != ask.slept[7:], "two callers must not come back at the same moments"


def test_our_own_bad_request_is_not_reported_as_a_provider_error(ask):
    desk = Desk()
    with pytest.raises(llm.ModelUnavailable):
        ask.go(desk, [llm.RequestFailed("HTTP 400", False)])
    assert [r["status"] for r in desk.reports] == ["rejected"]
