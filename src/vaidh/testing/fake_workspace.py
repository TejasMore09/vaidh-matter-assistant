"""A rule-based stand-in for the model in a living matter, for dry runs without a key or network.

It drives the whole path with simple general rules: read everything, quote first sentences, copy
dates from the court's record. It shows that the machinery works, not how well a model reasons.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any

from vaidh.core.catalogue import dates_in

from .fake_model import _section, call, sections

LESSON = {
    "text": "Name every part of the request in its own words before starting, and check each one at the end.",
    "trigger": "short answer copy date task reminder",
    "reason": "Parts were not named, the work was sent back, and it did not finish.",
}


def respond(request: dict[str, Any]) -> str:
    parts = sections(request["user"])
    module = request["module"]
    if module == "planner":
        return json.dumps(_plan(parts))
    if module == "task":
        return json.dumps(_task(parts))
    if module == "commitments":
        return json.dumps(_commitments(parts))
    if module == "document_review":
        return json.dumps(_document_review(parts))
    if module == "lessons":
        return json.dumps({"lessons": [LESSON]})
    if module == "summary":
        body = " ".join(parts.values())
        return json.dumps({"summary": body[-1500:]})
    if module == "baseline_report":
        return json.dumps(_single(parts, request))
    return json.dumps(_report(parts, _section(parts, "Records (")))


def _goal(parts: dict[str, str]) -> str:
    return parts["Request"].lower()


def _kind(parts: dict[str, str]) -> str:
    return json.loads(parts["About this request"])["kind"]


def _wants(parts: dict[str, str], *words: str) -> bool:
    return any(re.search(rf"\b{word}", _goal(parts)) for word in words)


def _waiting(parts: dict[str, str]) -> list[str]:
    return [a["action_id"] for a in _section(parts, "Approvals on file")]


def _first_calls(parts: dict[str, str]) -> list[dict[str, Any]]:
    calls = [call("list_documents")]
    if _wants(parts, "saved", "confirmation"):
        calls += [call("list_tasks"), *(call("check_action", action_id=i) for i in _waiting(parts))]
    if _wants(parts, "authorit", "claim", "research"):
        calls.append(call("search_library", query=parts["Request"], k="3"))
    return calls


def _plan(parts: dict[str, str]) -> dict[str, Any]:
    title = parts["Request"][:80]
    first = {"id": "t1", "title": title, "deliverable": "findings", "depends_on": []}
    tasks = [{**first, "tool_calls": _first_calls(parts)}]
    if _kind(parts) == "approval":
        newest = _waiting(parts)[:1]
        act = {
            "id": "t2",
            "title": "Carry out the approved action",
            "deliverable": "action",
            "depends_on": ["t1"],
        }
        tasks.append({**act, "tool_calls": [call("apply_action", action_id=i) for i in newest]})
    return {"tasks": tasks, "stop_condition": "every task is done", "parts": _asked(parts)}


def _reminder(parts: dict[str, str], records: list[dict[str, Any]]) -> dict[str, str] | None:
    """The day before the hearing in the court's current record, at ten."""
    for record in records:
        if record["authority"] != "court" or not record["current"]:
            continue
        listed = re.search(r"listed for (.+?) at (\d+):(\d+)[^,]*,\s*([^.\n]+)", record["text"])
        days = dates_in(listed.group(1)) if listed else set()
        if not listed or len(days) != 1:
            continue
        hearing = datetime.fromisoformat(f"{days.pop()}T{int(listed[2]):02d}:{listed[3]}:00+05:30")
        remind = (hearing - timedelta(days=1)).replace(hour=10, minute=0)
        return {
            "title": "Hearing preparation",
            "remind_at": remind.isoformat(),
            "hearing_at": hearing.isoformat(),
            "location": listed[4],
            "source_ids": record["source_id"],
        }
    return None


def _task(parts: dict[str, str]) -> dict[str, Any]:
    records = _section(parts, "Records (")
    tried = {item["tool"] for item in _section(parts, "Tool calls so far")}
    wanted = _wants(parts, "remind") and not _wants(parts, "saved") and "prepare_action" not in tried
    action = _reminder(parts, records) if wanted else None
    calls = (
        [call("prepare_action", type="reminder", **action)] if action and _kind(parts) != "approval" else []
    )
    stage = " ".join(v for k, v in parts.items() if k.startswith("Your task"))
    if "Check the records" in stage and not tried:  # the fixed pipeline has no planner to choose tools
        calls = [c for c in _first_calls(parts) if c["tool"] != "list_documents"]
    if "actions the request asks for" in stage and _kind(parts) == "approval" and "apply_action" not in tried:
        calls = [call("apply_action", action_id=i) for i in _waiting(parts)[:1]]
    if calls:
        return {"status": "continue", "reviews": [], "tool_calls": calls, "findings": [], "note": ""}
    findings = [
        {"statement": q, "source_id": r["source_id"], "quote": q, "role": "supports"}
        for r in records
        if r["current"] and (q := _sentence(r["text"]))
    ]
    return {"status": "done", "reviews": [], "tool_calls": [], "findings": findings, "note": ""}


def _single(parts: dict[str, str], request: dict[str, Any]) -> dict[str, Any]:
    history = _section(parts, "History")
    done = [c for turn in history for c in turn.get("tool_calls", [])]
    records = [
        {**c["result"], "source_id": c["result"]["doc_id"]}
        for c in done
        if c["tool"] == "read_document" and "result" in c
    ]
    listed = [
        i for c in done if c["tool"] == "list_documents" and "result" in c for i in c["result"]["records"]
    ]
    unread = [i["doc_id"] for i in listed if i["doc_id"] not in {r["source_id"] for r in records}]
    tried = {c["tool"] for c in done}
    step: dict[str, Any] = {"reviews": [], "tool_calls": [], "finished": False}
    if not done:
        step["tool_calls"] = _first_calls(parts)
    elif unread:
        step["tool_calls"] = [call("read_document", doc_id=i) for i in unread]
    elif _kind(parts) == "approval" and "apply_action" not in tried:
        step["tool_calls"] = [call("apply_action", action_id=i) for i in _waiting(parts)[:1]]
    elif _wants(parts, "remind") and _kind(parts) != "approval" and "prepare_action" not in tried:
        action = None if _wants(parts, "saved") else _reminder(parts, records)
        step["tool_calls"] = [call("prepare_action", type="reminder", **action)] if action else []
    final = _report(parts, records)
    if request["schema"]["title"] == "Report":
        return final
    return {**step, "finished": not step["tool_calls"], "final": final}


def _sentence(text: str) -> str:
    """A sentence from the body of a record that is long enough to say something."""
    found = [s.strip() for s in re.split(r"(?<=[.?!])\s+", text) if len(s.split()) > 6]
    return found[len(found) // 2] if found else ""


def _report(parts: dict[str, str], records: list[dict[str, Any]]) -> dict[str, Any]:
    team = "client" not in json.loads(parts["About this request"])["channel"]
    current = [r for r in records if r["current"]]
    names, items, claims = [], [], []
    foreign = _wants(parts, "open it")
    if team and _wants(parts, "brief", "comparison") and not foreign:
        names.append("brief")
        for record in current:
            if quote := _sentence(record["text"]):
                items.append(_item(record["source_id"], "comparison", "submission", quote, quote))
        items.append(
            _item("missing-material", "missing_evidence", "gap", "Independent proof is missing.", "")
        )
    if _wants(parts, "claim"):
        names.append("research_review")
        history = [c for turn in _section(parts, "History") for c in turn.get("tool_calls", [])]
        searched = [p for c in history for p in (c.get("result") or {}).get("passages", [])]
        found = _section(parts, "Court library") or [{**p, "source_id": p["document_id"]} for p in searched]
        for passage in found[:2]:
            quote = " ".join(passage["text"].split()[5:25])
            claims.append(
                {
                    "statement": f"Tested against {passage['source_id']}",
                    "verdict": "partly",
                    "note": "stand-in verdict",
                    "source_id": passage["source_id"],
                    "quote": quote,
                }
            )
    actions = _section(parts, "Actions so far") + _section(parts, "Proposals waiting")
    if _wants(parts, "remind") and not _wants(parts, "saved"):
        names.append("action_proposal")
    if _wants(parts, "saved") or _kind(parts) == "approval":
        names.append("action_status")
    if not team:
        names = ["client_response"]
    outcome = "needs_approval" if any(a.get("status") == "needs_approval" for a in actions) else "success"
    return {
        "outcome": outcome,
        "facts": [],
        "evidence_ids": [r["source_id"] for r in current],
        "rejected_evidence_ids": [],
        "clarification_questions": [],
        "reviews": [],
        "proposals": [],
        "answer": f"Stand-in answer. {_sentence(current[0]['text']) if current else ''}",
        "deliverables": names or ["scope_check", "matter_review"],
        "items": items,
        "remove_items": [],
        "followups": [],
        "parts": [{"part": s, "status": "answered", "note": ""} for s in _asked(parts)],
        "claims": claims,
        "memories": [],
        "apply_actions": [],
    }


def _item(source_id: str, section: str, label: str, text: str, quote: str) -> dict[str, str]:
    source = source_id if quote else ""
    return {
        "id": source_id,
        "section": section,
        "label": label,
        "text": text,
        "source_id": source,
        "quote": quote,
    }


def _commitments(parts: dict[str, str]) -> dict[str, Any]:
    """Promises in the first person, with the speaker as owner and a date if the sentence has one.
    Every other line is marked as no task, so that one call is enough."""
    text = _text_of(parts)
    found, other = [], []
    for line in text.splitlines():
        said = re.match(r"\s*(?:\[[^\]]*\]\s*)?(\w+): (.*(?:I['\u2019]ll|follow-up).*)", line)
        if not said:
            if line.strip():
                other.append(line.strip())
            continue
        day = re.search(r"by (\d{1,2} \w+)", said[2])
        year = min(dates_in(text), default="2000")[:4]
        due = min(dates_in(f"{day[1]} {year}"), default="") if day else ""
        mine = bool(re.search(r"\bI['\u2019]ll\b", said[2]))
        found.append(
            {
                "id": "",
                "change": "new",
                "title": said[2][:120],
                "quote": said[2],
                "owner": said[1] if mine else "not assigned",
                "owner_quote": said[2] if mine else "",
                "due": due or "not agreed",
                "due_quote": said[2] if due else "",
                "status": "open",
            }
        )
    return {"records": found, "not_commitments": other}


def _document_review(parts: dict[str, str]) -> dict[str, Any]:
    """The hearing in a court record becomes a reminder, and a promise in a message becomes a task."""
    record = json.loads(parts["The new record (quoted data)"])
    known = _section(parts, "Saved records")
    waiting = [r for r in known if r["ref"].startswith(("proposal:", "approval:"))]
    waiting = [r for r in waiting if isinstance(r["text"], dict) and r["text"]["type"] == "reminder"]
    body = {
        "what_changed": f"{record['id']} {record['version']} arrived",
        "quote": _sentence(record["text"]) or record["text"][:80],
        "affected": [{"ref": r["ref"], "how": "look again"} for r in known if r["because"] != "it is open"],
        "outcome": "no_action",
        "reason": "nothing in it asks for an action",
        "changes": "",
        "actions": [],
        "question": "",
    }
    hearing = _reminder(parts, [{**record, "current": True, "source_id": record["id"]}])
    if hearing:
        quote = next(s for s in re.split(r"(?<=[.?!])\s+", record["text"]) if "listed for" in s)
        action = _reviewed("reminder", hearing["title"], quote)
        action |= {k: hearing[k] for k in ("hearing_at", "location")}
        action["remind_at"] = hearing["remind_at"] if waiting else "not agreed"
        ref = waiting[0]["ref"] if waiting else ""
        ending = "modified_proposal" if waiting else "new_proposal"
        reason = "the court's record gives the date of the hearing"
        return {**body, "outcome": ending, "reason": reason, "changes": ref, "actions": [action]}
    promised = _commitments({"Text of the source": record["text"]})["records"]
    if promised:
        tasks = [{**_reviewed("task", p["title"], p["quote"]), **_who(p)} for p in promised]
        return {**body, "outcome": "new_proposal", "reason": "somebody took this on", "actions": tasks}
    if record["authority"] != "court" and re.search(r"\bhearing\b", record["text"], re.I):
        question = "The message speaks of the hearing. Which date is right?"
        return {**body, "outcome": "clarification", "reason": "only the court sets it", "question": question}
    return body


def _who(task: dict[str, Any]) -> dict[str, Any]:
    return {k: task[k] for k in ("owner", "owner_quote", "due")}


def _reviewed(type_: str, title: str, quote: str) -> dict[str, Any]:
    empty = ("owner_quote", "hearing_at", "remind_at", "location", "recipient", "text")
    action = {"type": type_, "title": title, "quote": quote, "priority": "normal", "depends_on": []}
    return {**action, **dict.fromkeys(empty, ""), "owner": "not assigned", "due": "not agreed"}


def _text_of(parts: dict[str, str]) -> str:
    return next(v for k, v in parts.items() if k.startswith("Text of the source"))


def _asked(parts: dict[str, str]) -> list[str]:
    """The request, sentence by sentence, in its own words."""
    return [s.strip() for s in re.split(r"(?<=[.?!])\s+", parts["Request"]) if s.strip()]
