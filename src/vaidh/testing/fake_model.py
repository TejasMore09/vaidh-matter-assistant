"""A rule-based stand-in for the language model, for dry runs without a key or network.

It exercises the whole pipeline with simple general rules. Its results say nothing about how well a
real model reasons, and every run that uses it is labelled `fake`.
"""

from __future__ import annotations

import json
import re
from typing import Any

from vaidh.core.catalogue import dates_in

AUTHORITY = ("unranked", "message", "transcript", "signed_or_filed", "court")
DATE_WORDS = {"hearing": "hearing", "filing": "filing_deadline"}


def call(tool: str, **args: str) -> dict[str, Any]:
    return {"tool": tool, "args": [{"name": k, "value": v} for k, v in args.items()]}


def sections(user: str) -> dict[str, str]:
    parts = re.split(r"^## (.+)$", user, flags=re.M)
    return {title.strip(): body.strip() for title, body in zip(parts[1::2], parts[2::2], strict=True)}


def rows(text: str) -> list[dict[str, Any]]:
    found = []
    for line in text.splitlines():
        if line.startswith("{"):
            found.append(json.loads(line))
    return found


def _section(parts: dict[str, str], start: str) -> list[dict[str, Any]]:
    return rows(next((body for title, body in parts.items() if title.startswith(start)), ""))


def respond(request: dict[str, Any]) -> str:
    parts = sections(request["user"])
    answer = {
        "planner": _plan,
        "task": _task,
        "final": lambda p: _final(p, _section(p, "Records (")),
        "session": _session,
        "baseline": _baseline,
    }[request["module"]](parts)
    if request["module"] == "baseline" and request["schema"].get("title") == "Answer":
        answer = answer["final"]  # the last call accepts only a final answer
    return json.dumps(answer)


def _tools(parts: dict[str, str]) -> set[str]:
    return {item["tool"] for item in _section(parts, "Tools")}


def _plan(parts: dict[str, str]) -> dict[str, Any]:
    goal = parts["Request"]
    look = call("search_documents", query=goal)
    first = {"id": "t1", "title": goal, "deliverable": "findings", "depends_on": [], "tool_calls": [look]}
    tasks = [first]
    for number, approval in enumerate(_section(parts, "Approvals on file"), start=2):
        tasks.append(
            {
                "id": f"t{number}",
                "title": "Carry out the approved action",
                "deliverable": "action_result",
                "depends_on": ["t1"],
                "tool_calls": [call("apply_action", action_id=approval["action_id"])],
            }
        )
    return {"tasks": tasks, "stop_condition": "every task is done"}


def _next_calls(done: list[dict[str, Any]], tools: set[str], records: list, approvals: list) -> list:
    """The next tool calls that simple rules suggest, or none."""
    tried = {item["tool"] for item in done}
    failed = {item["tool"] for item in done if (item.get("error") or {}).get("code") == "unavailable"}
    if "search_documents" in failed and "list_documents" in tools - tried:
        return [call("list_documents")]
    changed = [
        i for i in done if (i.get("error") or {}).get("code") in {"source_changed", "newer_source_unreviewed"}
    ]
    best = _best(records, "")
    if changed and "prepare_action" not in tried and approvals and best and dates_in(best["text"]):
        approval = approvals[0]
        name = "due" if approval["type"] == "task" else "date"
        fields = {**approval["fields"], name: max(dates_in(best["text"]))}
        return [call("prepare_action", type=approval["type"], source_ids=best["source_id"], **fields)]
    return []


def _task(parts: dict[str, str]) -> dict[str, Any]:
    records = _section(parts, "Records (")
    calls = _next_calls(
        _section(parts, "Tool calls so far"), _tools(parts), records, _section(parts, "Approvals on file")
    )
    if calls:
        return {"status": "continue", "reviews": [], "tool_calls": calls, "findings": [], "note": ""}
    findings = [
        {"statement": r["text"], "source_id": r["source_id"], "quote": r["text"], "role": "supports"}
        for r in records
        if r["current"]
    ]
    return {"status": "done", "reviews": [], "tool_calls": [], "findings": findings, "note": ""}


def _best(records: list[dict[str, Any]], word: str) -> dict[str, Any] | None:
    fitting = [r for r in records if r["current"] and word in r["text"].lower()]
    return max(fitting, key=lambda r: (AUTHORITY.index(r["authority"]), r["arrived"]), default=None)


def _final(parts: dict[str, str], records: list[dict[str, Any]]) -> dict[str, Any]:
    goal = parts["Request"].lower()
    facts, outcome = [], "success"
    for word, name in DATE_WORDS.items():
        if word not in goal:
            continue
        best = _best(records, word) or _best(records, "")
        dates = dates_in(best["text"]) if best and best["authority"] == "court" else set()
        fact = {"field": name, "value": "", "source_id": "", "quote": ""}
        if best and dates:
            fact |= {"value": max(dates), "source_id": best["source_id"], "quote": best["text"]}
        else:
            outcome = "abstained"
        facts.append(fact)
    text = json.dumps(parts)
    if "needs_approval" in text.replace(request_rules(parts), "") and "committed" not in text:
        outcome = "needs_approval"
    return {
        "outcome": outcome,
        "facts": facts,
        "evidence_ids": [r["source_id"] for r in records if r["current"]],
        "rejected_evidence_ids": [],
        "clarification_questions": [],
        "reviews": [],
        "proposals": [],
        "answer": "Dry run with the stand-in model.",
    }


def request_rules(parts: dict[str, str]) -> str:
    return parts.get("Tools", "\0")


def _session(parts: dict[str, str]) -> dict[str, Any]:
    text = _section(parts, "Message from an earlier session")[0]["text"]
    return {"memories": [{"key": "note", "value": text, "quote": text, "assertion": "party_claim"}]}


EMPTY = {
    "outcome": "failed",
    "facts": [],
    "evidence_ids": [],
    "rejected_evidence_ids": [],
    "clarification_questions": [],
    "reviews": [],
    "proposals": [],
    "answer": "",
}


def _baseline(parts: dict[str, str]) -> dict[str, Any]:
    history = _section(parts, "History")
    done = [item for turn in history for item in turn.get("tool_calls", [])]
    records: dict[str, dict[str, Any]] = {}
    for item in done:
        result = item.get("result") or {}
        for match in [*result.get("matches", []), *([result] if "text" in result else [])]:
            body = match.get("text") or match.get("excerpt", "")
            records[match["doc_id"]] = {**match, "source_id": match["doc_id"], "text": body}
    tools, approvals = _tools(parts), _section(parts, "Approvals on file")
    known = list(records.values())
    calls = _next_calls(done, tools, known, approvals)
    if parts["Request"].startswith("Process this message"):
        calls = []
    elif not done:
        calls = [call("search_documents", query=parts["Request"])]
    elif not calls:
        listed = [r for i in done for r in (i.get("result") or {}).get("records", [])]
        calls = [call("read_document", doc_id=r["doc_id"]) for r in listed if r["doc_id"] not in records]
        tried = {item["tool"] for item in done}
        if not calls and approvals and "apply_action" in tools - tried:
            calls = [call("apply_action", action_id=approvals[0]["action_id"])]
    if calls:
        return {"reviews": [], "tool_calls": calls, "finished": False, "final": EMPTY}
    return {"reviews": [], "tool_calls": [], "finished": True, "final": _final(parts, known)}
