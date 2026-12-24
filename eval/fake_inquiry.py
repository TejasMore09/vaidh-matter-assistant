"""A stand-in model for investigations. It copies sentences and accepts every claim, so it says nothing
about quality. It is for runs whose point is the machinery, such as an outage of a resource."""

from __future__ import annotations

import json
import re
from typing import Any


def respond(request: dict[str, Any]) -> str:
    user, module = request["user"], request["module"]
    reply = _MODULES[module](user)
    return json.dumps(reply, ensure_ascii=False)


def _rows(user: str, start: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in user.splitlines() if line.startswith(f'{{"{start}"')]


def _step(query: str, side: str) -> dict[str, Any]:
    blank = {"document_id": "", "citation": "", "year": ""}
    why = "the position is not known yet"
    return {"issue": "I1", "side": side, "action": "search", "query": query, "why": why, **blank}


def _plan(user: str) -> dict[str, Any]:
    question = re.search(r"## Question\n(.+)", user)
    text = question.group(1) if question else "the question"
    issue = {"id": "I1", "question": text, "kind": "legal", "needed": ""}
    issue |= {"side_for": f"yes: {text}", "side_against": f"no: {text}"}
    return {"issues": [issue], "facts": [], "enquiries": [_step(text, "both")]}


def _read(user: str) -> dict[str, Any]:
    found = []
    for number, passage in enumerate(_rows(user, "passage")):
        sentences = [s for s in re.split(r"(?<=[.])\s+", passage["text"]) if 60 <= len(s) <= 400]
        if sentences:
            side = ("for", "against")[number % 2]
            piece = {"passage": passage["passage"], "quote": sentences[0], "issue": "I1", "side": side}
            found.append({**piece, "role": "court_reasoning", "shows": sentences[0]})
    return {"evidence": found[:4], "enquiries": []}


def _claims(user: str) -> dict[str, Any]:
    pieces = [r for r in _rows(user, "id") if str(r["id"]).startswith("E") and "quote" in r]
    return {
        "claims": [
            {
                "issue": "I1",
                "side": p["side"],
                "role": p["role"],
                "statement": f"{p['title']} says: {p['quote']}",
                "evidence": [p["id"]],
            }
            for p in pieces
        ]
    }


def _verify(user: str) -> dict[str, Any]:
    shape = {"reason": "stand-in", "verdict": "supported", "role": "court_reasoning", "narrower": ""}
    shape |= {"speaker": "this_court", "original_source": ""}
    return {"verdicts": [{"claim": r["claim"], **shape} for r in _rows(user, "claim")]}


def _conclude(user: str) -> dict[str, Any]:
    good = [r["claim"] for r in _rows(user, "claim") if r.get("status") == "supported"]
    shape = {"id": "", "issue": "I1", "statement": "See the claims.", "contrary": [], "facts": []}
    strength = "arguable" if good else "open"
    held = [r["id"] for r in _rows(user, "id") if str(r["id"]).startswith("H")]
    return {
        "answer": f"Stand-in answer from {', '.join(good) or 'no claim'}.",
        "conclusions": [{**shape, "strength": strength, "claims": good, "would_change": "more evidence"}],
        "gaps": [],
        "next_enquiries": [],
        "not_authorised": [],
        "challenge_answers": [{"challenge": h, "result": "upheld", "why": "stand-in"} for h in held],
    }


def _challenge(user: str) -> dict[str, Any]:
    one = {"target": "K1", "opposing_reading": "the opposite", "why": "stand-in", "strength": "weak"}
    return {"challenges": [{**one, "query": "contrary view of the court"}]}


def _widen(user: str) -> dict[str, Any]:
    return {"enquiries": []}


def _offered(user: str) -> dict[str, Any]:
    found = re.search(r'"text": "((?:[^"\\]|\\.)*)"', user)
    words = json.loads(f'"{found.group(1)}"') if found else ""
    shape = {"proposition": "stand-in", "about": "stand-in", "speaker": "this_court", "original_source": ""}
    return {**shape, "why": "stand-in", "quote": words, "verdict": "does_not_support"}


_MODULES = {
    "inquiry_widen": _widen,
    "inquiry_offered": _offered,
    "inquiry_plan": _plan,
    "inquiry_read": _read,
    "inquiry_claims": _claims,
    "inquiry_verify": _verify,
    "inquiry_conclude": _conclude,
    "inquiry_challenge": _challenge,
}
