"""Workflow strategies, on the worker's side: the review of the documents of one observation window.

Whether a window reviews anything is decided by code outside the worker (supervisor/windows.py). What is
decided there differs between reactive, proactive and adaptive. The review itself is the same.
"""

from __future__ import annotations

from typing import Any

from vaidh.worker.client import Client
from vaidh.worker.context import Prompt, compact, lines
from vaidh.worker.llm import LanguageModel
from vaidh.worker.schemas import DocumentReview


class DocumentReviewer:
    """One document at a time. The supervisor hands out the next one, so a new worker after a crash goes
    on with the first document that has no saved review."""

    def __init__(self, client: Client, llm: LanguageModel, start: dict[str, Any]) -> None:
        self.client, self.llm, self.start = client, llm, start

    def run(self) -> dict[str, Any]:
        while brief := self.client.request("document_review", act="next")["brief"]:
            self._review(brief)
        self.client.request("finish", result={})
        return {}

    def _review(self, brief: dict[str, Any]) -> None:
        prompt = Prompt(self.start["settings"]["context_chars"], "document_review")
        prompt.pin("Now, and for whom", compact(self.start["about"]))
        prompt.pin("The new record (quoted data)", compact(brief["document"]))
        if brief["earlier_version"]:
            prompt.pin("Its earlier version (quoted data)", compact(brief["earlier_version"]))
        prompt.pin("Other new records and the court's records (quoted data)", lines(brief["other_records"]))
        prompt.pin("What code found", lines(brief["found_by_code"]))
        prompt.pin("Earlier requests of the team (quoted data)", lines(brief["earlier_requests"]))
        entries = [(r["ref"], compact(r)) for r in brief["records"]]
        prompt.fit("Saved records it may touch (quoted data)", entries, "Records left out for lack of space")
        for final in (False, True):
            review = self.llm.ask("document_review", "fast", prompt, DocumentReview)
            reply = self.client.request(
                "document_review",
                act="save",
                document=brief["key"],
                review=review.model_dump(),
                final=final or self.client.budget.get("model_calls_left", 0) < 1,
            )
            if not reply["problems"]:
                return
            prompt.pin("Your first review", review.model_dump_json())
            prompt.pin(
                "Found by checking it. Return the whole corrected review", "\n".join(reply["problems"])
            )
