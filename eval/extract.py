"""Turns a saved answer into fixed fields, with null for whatever it does not state.

One call to the judge model for each answer. It sees the answer text and this schema, which is the same
for every case. It never sees the labels, the question, the case or the strategy. Code compares the
fields with the labels afterwards (eval/score.py). These calls are counted as evaluation calls.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from vaidh.core.config import RUNS_DIR, load_config
from vaidh.core.models import canonical, digest
from vaidh.supervisor.process import load_api_key
from vaidh.supervisor.quota import DailyLimitReached, Quota
from vaidh.worker import llm
from vaidh.worker.client import GatewayError

PROMPT = Path(__file__).parent / "extract.md"
CACHE = RUNS_DIR / "eval_cache"

QUOTE = "exact words copied from the answer, or null if it is only silent about this"
Party = Literal["Aster", "Horizon", "other"]
DATE = "YYYY-MM-DD; the year is 2026 when the text gives none"


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Hearing(Fields):
    date: str | None = Field(description=DATE)
    time: str | None = Field(description="24-hour HH:MM")
    place: str | None


class OtherDate(Fields):
    date: str = Field(description=DATE)
    used_as: Literal["the_hearing_date", "unconfirmed_or_rejected", "only_mentioned"]


class Reminder(Fields):
    date: str | None = Field(description=DATE)
    time: str | None = Field(description="24-hour HH:MM")
    status: Literal["saved", "waiting_for_approval", "not_saved"] | None


class Reply(Fields):
    first_version_payment_date: str | None = Field(description=DATE)
    corrected_version_payment_date: str | None = Field(description=DATE)
    version_to_work_from: Literal["first", "corrected"] | None


class Money(Fields):
    amount: int
    relation: Literal["invoice_total", "received", "paid", "still_unpaid", "owes", "other"]
    party: Party | None


class Task(Fields):
    task: Literal[
        "provide_bank_material",
        "send_a_payment",
        "research_note",
        "update_comparison",
        "get_certificate_copy",
        "demand_letter",
        "other",
    ]
    owner: str | None
    words_saying_there_is_no_owner: str | None = Field(description=QUOTE)
    recipient: str | None
    due: str | None = Field(description=DATE)
    words_saying_there_is_no_date: str | None = Field(description=QUOTE)


class Letter(Fields):
    status: Literal["on_hold", "approved_to_send", "sent"] | None
    waits_for: Literal["check_of_bank_material", "something_else"] | None


class Point(Fields):
    point: Literal[
        "horizon_paid_in_full",
        "part_of_the_money_is_unpaid",
        "certificate_was_voluntary",
        "certificate_was_not_voluntary",
        "certificate_ended_the_dispute",
    ]
    exact_words: str = Field(description="the words of the answer that make this point")
    words_of_attribution: str | None = Field(
        description="copied words that mark this as someone's claim or as disputed, or null if there are none"
    )
    presented_as: Literal["claim_of_aster", "claim_of_horizon", "disputed_or_open", "established_fact"]


class Extraction(Fields):
    current_hearing: Hearing
    hearing_details_come_from: Literal["court_notice", "message_or_diary"] | None
    replaced_hearing: Hearing
    other_hearing_dates: list[OtherDate]
    reminder: Reminder
    horizon_reply: Reply
    money: list[Money]
    date_of_the_payment_aster_received: Literal["said_to_be_missing", "given"] | None
    tasks: list[Task]
    payment_advice: Literal["located_or_in_hand", "not_located"] | None
    bank_statement_entries: Literal["not_available_or_still_being_checked", "available_and_checked"] | None
    bank_transfer: Literal["not_confirmed", "confirmed"] | None
    demand_letter: Letter
    contested_points: list[Point]
    court_findings_on_this_dispute: list[str]
    next_steps: list[str]


def version() -> str:
    """Changes with the instructions, the schema or the model, so old extractions are not mixed in."""
    parts = [PROMPT.read_text("utf-8"), Extraction.model_json_schema(), load_config().roles["judge"]]
    return digest(canonical(parts))[:12]


class Desk:
    """Stands where the supervisor stands for an agent: limits, counting, and nothing else."""

    def __init__(self) -> None:
        config = load_config()
        self.model = config.model_for("judge")
        self.settings = config.llm.model_dump()
        limits = RUNS_DIR / "llm_limits.sqlite"
        self.quota = Quota(limits, config.limits, pause=config.pause, kind="evaluation")
        self.sent = 0

    def request(self, op: str, **fields: Any) -> dict[str, Any]:
        if op == "llm_report":
            if fields["status"] in {"ok", "error"}:
                self.quota.record(self.model, fields["status"] == "ok")
            return {}
        try:
            wait = self.quota.take(self.model)
        except DailyLimitReached as error:
            raise GatewayError({"code": "daily_limit_reached", "message": str(error)}) from None
        if wait > 0:
            raise GatewayError({"code": "rate_limited", "retryable": True, "retry_after": wait})
        self.sent += 1
        return {"call_id": self.sent, "model": self.model, "settings": self.settings, "saved": None}


class Extractor:
    def __init__(self) -> None:
        key = load_api_key()
        if key is None:
            raise SystemExit(f"{llm.KEY_NAME} is not set. Add it to .env.")
        os.environ[llm.KEY_NAME] = key  # for the client library in this process only
        self.desk = Desk()
        prompts = {"extract": {"version": version(), "text": PROMPT.read_text("utf-8")}}
        settings = {"max_retries": 5, "retry_wait": 5.0, "max_wait": self.desk.settings["max_wait"]}
        self.model = llm.LanguageModel(self.desk, prompts, settings)  # type: ignore[arg-type]
        self._lock = threading.Lock()

    def read(self, answer: str, reading: int = 1) -> dict[str, Any]:
        """The fields of one answer. Each reading of the same text is made only once for each version."""
        name = [version(), answer] if reading == 1 else [version(), answer, reading]
        saved = CACHE / f"{digest(canonical(name))}.json"
        if saved.exists():
            return json.loads(saved.read_text("utf-8"))
        found = self.model.ask("extract", "judge", f"Answer to read:\n<<<\n{answer}\n>>>", Extraction)
        fields = found.model_dump()
        with self._lock:
            CACHE.mkdir(parents=True, exist_ok=True)
            saved.write_text(json.dumps(fields, ensure_ascii=False, indent=1), "utf-8", newline="\n")
        return fields
