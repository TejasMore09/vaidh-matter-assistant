"""Hands a final answer to the supervisor, which checks it. Every strategy ends through here."""

from __future__ import annotations

from typing import Any

from .client import Client, GatewayError
from .schemas import Answer, Review
from .toolbox import Done, Toolbox


def save_reviews(client: Client, reviews: list[Review], task_id: str | None = None) -> list[Done]:
    done = []
    for review in reviews:
        args = {name: str(value) for name, value in review.model_dump().items()}
        try:
            result = client.request("review", args=args, task_id=task_id)
            done.append(Done("review", args, result=result))
        except GatewayError as error:
            done.append(Done("review", args, error=error.data))
    return done


def save_proposals(tools: Toolbox, answer: Answer) -> list[Done]:
    """Proposals written into the final answer are saved first, so that the answer can rely on them."""
    done = []
    for draft in answer.proposals:
        if not tools.has("prepare_action"):
            break
        args = {arg.name.strip(): arg.value.strip() for arg in draft.fields if arg.value.strip()}
        args |= {"type": draft.type, "source_ids": ",".join(draft.source_ids)}
        done.append(tools.call("prepare_action", args))
    return done


def submit(client: Client, answer: Answer, saved: list[Done]) -> tuple[bool, list[str]]:
    """Returns whether the answer was accepted, and otherwise what to correct."""
    reply: dict[str, Any] = client.request("finish", result=answer.model_dump())
    failed = [f"proposal not saved: {d.error['message']}" for d in saved if d.error]
    return bool(reply["accepted"]), [*failed, *reply.get("problems", [])]
