"""Keeps and checks what a legal investigation finds. The model proposes; this code decides what counts.

Every issue, enquiry, piece of evidence, finding, challenge, conclusion and gap is a versioned row with
links to what it rests on. A quote must be in the source text word for word. A finding is published only
when it is verified. A conclusion must rest on verified findings, and it is reopened when a client record
under it changes. What a party says stays marked as that party's assertion.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from vaidh.core.authority import COURT, SIGNED, TRANSCRIPT
from vaidh.core.graph import Node, link
from vaidh.core.models import canonical
from vaidh.core.text import locate, search_form
from vaidh.research import verify
from vaidh.tools.base import ToolContext, ToolError
from vaidh.tools.citations import ABSENT, name_words
from vaidh.tools.documents import visible_documents
from vaidh.tools.library import Library, LibraryError

SETTLED = "settled_in_supplied_texts"
NEAR, WIDE = 400, 1600  # characters of surrounding text on each side: first look, second look
SIDES = ("for", "against")
SAME_WORDS = 0.85  # share of its words that a claim has in common with one it repeats
_CASE = re.compile(
    r"\b([A-Z][\w.&'\u2019()-]*(?:\s+(?:[A-Z][\w.&'\u2019()-]*|of|and|the|&)){0,7})\s+v(?:s|ersus)?\.?\s+"
    r"([A-Z][\w.&'\u2019()-]*(?:\s+(?:[A-Z][\w.&'\u2019()-]*|of|and|the|&)){0,7})"
)
HINTS = {
    "ANALYSIS": "court_reasoning",
    "RATIO": "court_reasoning",
    "RPC": "outcome",
    "ARG_PETITIONER": "party_submission",
    "ARG_RESPONDENT": "party_submission",
    "RLC": "other_court_view",
    "FAC": "facts_of_case",
}


# --- rows ------------------------------------------------------------------------------------------
def current(ctx: ToolContext, inquiry: int, *types: str) -> list[sqlite3.Row]:
    rows = ctx.store.all(
        "SELECT * FROM research WHERE inquiry = ? AND valid_to_seq IS NULL AND org = ? AND matter = ? "
        "ORDER BY rowid",
        inquiry,
        ctx.scope.org,
        ctx.scope.matter,
    )
    return [
        r
        for r in rows
        if (not types or r["type"] in types) and ctx.scope.permits(r["org"], r["matter"], r["visibility"])
    ]


def _uid(ctx: ToolContext, inquiry: int, item: str) -> str:
    return f"{ctx.scope.org}/{ctx.scope.matter}/inquiry-{inquiry}/{item}"


def _get(ctx: ToolContext, inquiry: int, item: str) -> sqlite3.Row | None:
    return ctx.store.current("research", _uid(ctx, inquiry, item))


def body_of(row: sqlite3.Row) -> dict[str, Any]:
    return json.loads(row["body"])


def save(
    ctx: ToolContext,
    inquiry: int,
    type_: str,
    item: str,
    body: dict[str, Any],
    status: str = "active",
    parents: list[tuple[Node, int]] | None = None,
) -> int:
    uid = _uid(ctx, inquiry, item)
    version = ctx.store.revise(
        "research",
        uid,
        inquiry=inquiry,
        type=type_,
        item=item,
        body=canonical(body),
        status=status,
        turn=ctx.store.turn,
        org=ctx.scope.org,
        matter=ctx.scope.matter,
        visibility=ctx.scope.work_class,
    )
    link(ctx.store, Node("research", uid), version, parents or [])
    return version


def _parent(ctx: ToolContext, inquiry: int, item: str) -> list[tuple[Node, int]]:
    row = _get(ctx, inquiry, item)
    return [(Node("research", row["uid"]), int(row["version"]))] if row else []


def _next(ctx: ToolContext, inquiry: int, letter: str) -> int:
    rows = ctx.store.all("SELECT DISTINCT item FROM research WHERE inquiry = ?", inquiry)
    numbers = [int(r["item"][len(letter) :]) for r in rows if re.fullmatch(rf"{letter}\d+", r["item"])]
    return max(numbers, default=0) + 1


# --- what the worker sends ---------------------------------------------------------------------------
def receive(ctx: ToolContext, message: dict[str, Any]) -> dict[str, Any]:
    inquiry = int(message.get("inquiry") or 0)
    handler = _ACTS.get(str(message.get("act")))
    if handler is None or not inquiry:
        raise ToolError("unknown_op", "unknown investigation step")
    with ctx.store.transaction():
        return handler(ctx, inquiry, _with_issue_numbers(ctx, inquiry, message))


def _with_issue_numbers(ctx: ToolContext, inquiry: int, message: dict[str, Any]) -> dict[str, Any]:
    """The model sometimes writes an issue's question where its number belongs. The question names the
    issue just as clearly, so it is read as the number. Anything else is left as it is, and refused."""
    issues = {r["item"]: body_of(r) for r in current(ctx, inquiry, "issue")}

    def number(value: Any) -> Any:
        if value in issues or not isinstance(value, str):
            return value
        if len(found := [i for i in issues if re.search(rf"\b{i}\b", value)]) == 1:
            return found[0]
        same = [i for i, b in issues.items() if search_form(str(b.get("question"))) == search_form(value)]
        return same[0] if len(same) == 1 else value

    def fixed(item: Any) -> Any:
        return (
            {**item, "issue": number(item["issue"])} if isinstance(item, dict) and "issue" in item else item
        )

    return {k: [fixed(x) for x in v] if isinstance(v, list) else v for k, v in message.items()}


def _dicts(message: dict[str, Any], name: str) -> list[dict[str, Any]]:
    return [x for x in message.get(name) or [] if isinstance(x, dict)]


def _issues(ctx: ToolContext, inquiry: int, message: dict[str, Any]) -> dict[str, Any]:
    for issue in _dicts(message, "issues"):
        save(ctx, inquiry, "issue", f"I{_next(ctx, inquiry, 'I')}", issue, "open")
    return {"issues": shown(ctx, inquiry, "issue")}


def _facts(ctx: ToolContext, inquiry: int, message: dict[str, Any]) -> dict[str, Any]:
    """Client facts, each with its words and its standing. The standing comes from the kind of record."""
    refused = []
    for fact in _dicts(message, "facts"):
        found = client_quote(ctx, str(fact.get("source_id")), str(fact.get("quote") or ""))
        if found is None:
            refused.append(f"{fact.get('statement')}: the quote is not in the current client records")
            continue
        row, quote = found
        body = {
            "statement": str(fact.get("statement")),
            "source_id": row["doc_id"],
            "version": row["label"],
            "quote": quote,
            "standing": standing(row),
            "proven": False,
        }
        same = [
            r
            for r in current(ctx, inquiry, "fact")
            if r["status"] == "active"
            and body_of(r)["quote"] == quote
            and body_of(r)["version"] == row["label"]
        ]
        if not same:
            parents = [(Node("document", row["uid"]), int(row["version"]))]
            save(ctx, inquiry, "fact", f"F{_next(ctx, inquiry, 'F')}", body, "active", parents)
    return {"facts": shown(ctx, inquiry, "fact"), "refused": refused}


def client_quote(ctx: ToolContext, source_id: str, quote: str) -> tuple[sqlite3.Row, str] | None:
    named = search_form(source_id)
    rows = sorted(visible_documents(ctx), key=lambda r: r["doc_id"].lower() not in named)
    for row in rows:
        if span := locate(quote, row["text"]):
            return row, row["text"][span[0] : span[1]]
    return None


def standing(row: sqlite3.Row) -> str:
    if row["authority"] == COURT:
        return "recorded by the court"
    if row["authority"] == SIGNED:
        return "asserted by a party in its own filing, not proven"
    if row["authority"] == TRANSCRIPT:
        return "said at a meeting, not proven"
    return "said in a message, not proven"


def _steps(ctx: ToolContext, inquiry: int, message: dict[str, Any]) -> dict[str, Any]:
    """New enquiries. One without a reason, or one that was made before, is not taken."""
    known = {_step_key(body_of(r)) for r in current(ctx, inquiry, "enquiry")}
    saved, refused = [], []
    for step in _dicts(message, "steps"):
        if not str(step.get("why") or "").strip() or not str(step.get("query") or "").strip():
            refused.append({"query": step.get("query"), "reason": "no query or no reason given"})
            continue
        if _step_key(step) in known:
            refused.append({"query": step.get("query"), "reason": "this enquiry was made before"})
            continue
        known.add(_step_key(step))
        item = f"S{_next(ctx, inquiry, 'S')}"
        body = {**step, "round": message.get("round"), "asked_by": message.get("by", "investigator")}
        save(ctx, inquiry, "enquiry", item, body, "open", _parent(ctx, inquiry, str(step.get("issue"))))
        saved.append({"id": item, **step})
    return {"steps": saved, "refused": refused}


def _step_key(step: dict[str, Any]) -> tuple[str, ...]:
    words = " ".join(sorted(set(re.findall(r"\w+", search_form(str(step.get("query")))))))
    return str(step.get("action")), words, str(step.get("document_id") or "")


def _step_done(ctx: ToolContext, inquiry: int, message: dict[str, Any]) -> dict[str, Any]:
    row = _get(ctx, inquiry, str(message.get("step")))
    if row is None:
        raise ToolError("not_found", "no such enquiry")
    body = {**body_of(row), "result": message.get("result")}
    save(ctx, inquiry, "enquiry", row["item"], body, str(message.get("status") or "done"))
    authority = message.get("authority")
    if isinstance(authority, dict):
        item = f"A{_next(ctx, inquiry, 'A')}"
        status = "unavailable" if authority.get("status") == ABSENT else str(authority.get("status"))
        save(ctx, inquiry, "authority", item, authority, status, _parent(ctx, inquiry, row["item"]))
    return {}


def _evidence(ctx: ToolContext, inquiry: int, message: dict[str, Any]) -> dict[str, Any]:
    """Quotes from passages that were shown. The stored words are cut from the source, never copied from
    the model's answer."""
    library, refused = _library(ctx), []
    new: dict[str, dict[str, Any]] = {}
    issues = {r["item"] for r in current(ctx, inquiry, "issue")}
    for piece in _dicts(message, "evidence"):
        place = piece.get("place") or {}
        found = exact_quote(ctx, library, place, str(piece.get("quote") or ""))
        if found is None or piece.get("issue") not in issues:
            reason = "no such issue" if found else "the quote is not in the passage that was shown"
            refused.append({"passage": piece.get("passage"), "quote": piece.get("quote"), "reason": reason})
            continue
        start, end, quote = found
        document_id, version = str(place["document_id"]), str(place["source_version"])
        if any(
            (b["document_id"], b["start"], b["end"], b["issue"]) == (document_id, start, end, piece["issue"])
            for b in map(body_of, current(ctx, inquiry, "evidence"))
        ):
            continue
        about = library.passage(document_id, version, start, end)
        body = {
            **{k: piece.get(k) for k in ("issue", "side", "role", "shows")},
            **{k: about[k] for k in ("document_id", "title", "decided", "source_version", "start", "end")},
            "source_text_sha256": about["source_text_sha256"],
            "quote": quote,
            "role_hint": role_hint(library, document_id, version, start, end),
            "round": message.get("round"),
            "found_by": message.get("by", "investigator"),
        }
        item = f"E{_next(ctx, inquiry, 'E')}"
        parents = [(Node("passage", f"{document_id}:{version}:{start}:{end}"), 1)]
        save(ctx, inquiry, "evidence", item, body, parents=parents + _parent(ctx, inquiry, piece["issue"]))
        new[item] = body
    material = sum(1 for body in new.values() if body["side"] != "background")
    return {"saved": new, "material": material, "refused": refused, "covered": coverage(ctx, inquiry)}


def exact_quote(
    ctx: ToolContext, library: Library, place: dict[str, Any], quote: str
) -> tuple[int, int, str] | None:
    """The quote inside a passage that this request was shown, as the raw characters of that version.
    Only the layout may differ (spaces, line breaks, kinds of quotation marks). Any other word does not."""
    row = ctx.store.one(
        "SELECT * FROM passages_shown WHERE turn = ? AND document_id = ? AND source_version = ? "
        "AND start <= ? AND stop >= ?",
        ctx.store.turn,
        str(place.get("document_id")),
        str(place.get("source_version")),
        int(place.get("start") or 0),
        int(place.get("end") or 0),
    )
    if row is None or len(quote.split()) < 4:
        return None
    text = library.text(row["document_id"], row["source_version"])
    span = locate(quote, text[row["start"] : row["stop"]])
    if span is None:
        return None
    start, end = row["start"] + span[0], row["start"] + span[1]
    return start, end, text[start:end]


def role_hint(library: Library, document_id: str, version: str, start: int, end: int) -> str | None:
    """What the generated labels say about these sentences. It is a hint and never decides."""
    if version != "clean_v1":
        return None
    try:
        record = library.unit("annotations/rhetorical_roles.jsonl", document_id)
    except LibraryError:
        return None
    found: dict[str, int] = {}
    for sentence in (record or {}).get("data") or []:
        shared = min(end, sentence["end"]) - max(start, sentence["start"])
        if shared > 0:
            found[sentence["label"]] = found.get(sentence["label"], 0) + shared
    return max(found, key=lambda k: found[k]) if found else None


def coverage(ctx: ToolContext, inquiry: int) -> dict[str, list[str]]:
    """For each issue the sides that still have no evidence. A limit on a position speaks against it.
    What happened between the client's own parties is not in any judgment, so a factual issue is left to
    the client facts and the gaps."""
    issues = {r["item"]: body_of(r) for r in current(ctx, inquiry, "issue")}
    sides: dict[str, set[str]] = {i: set() for i, body in issues.items() if body.get("kind") != "factual"}
    for row in current(ctx, inquiry, "evidence"):
        body = body_of(row)
        side = "against" if body["side"] == "qualifies" else body["side"]
        if body["issue"] in sides:
            sides[body["issue"]].add(side)
    return {issue: [s for s in SIDES if s not in found] for issue, found in sides.items()}


# --- findings and their verification -------------------------------------------------------------------
def _claims(ctx: ToolContext, inquiry: int, message: dict[str, Any]) -> dict[str, Any]:
    """Draft claims. Code refuses those without saved evidence, and those that describe a case nobody has
    read from anything but the judgment that cites it."""
    pieces = {r["item"]: body_of(r) for r in current(ctx, inquiry, "evidence")}
    saved, refused = [], []
    for claim in _dicts(message, "claims"):
        used = [e for e in dict.fromkeys(claim.get("evidence") or []) if e in pieces][:3]
        reason = None if used else "it rests on no saved evidence"
        if used and (absent := unavailable_named(ctx, inquiry, str(claim.get("statement")))):
            allowed = {a.get("cited_in") for a in absent}
            if not {pieces[e]["document_id"] for e in used} <= allowed:
                reason = "it describes a case that is not in the library, and not from the judgment citing it"
        if used and not reason and _another_case(pieces, used, str(claim.get("statement"))):
            reason = "it names another case than the one its quote comes from"
        if used and not reason and (known := _checked_before(ctx, inquiry, claim, used)):
            reason = f"the same claim was checked as {known}"
        if reason:
            refused.append({"statement": claim.get("statement"), "reason": reason})
            continue
        item = f"C{_next(ctx, inquiry, 'C')}"
        body = {**claim, "evidence": used, "round": message.get("round"), "checks": []}
        parents = [p for e in used for p in _parent(ctx, inquiry, e)]
        save(ctx, inquiry, "finding", item, body, "draft", parents)
        saved.append(item)
    return {"to_check": to_check(ctx, inquiry, saved, NEAR), "refused": refused}


def _another_case(pieces: dict[str, dict[str, Any]], used: list[str], statement: str) -> bool:
    """The statement names a case we have evidence from, but none of those that it cites."""
    words = name_words(statement)
    own = set().union(*(name_words(pieces[e]["title"]) for e in used))
    others = [name_words(p["title"]) - own for p in pieces.values()]
    return not words & own and any(words & other for other in others)


def _checked_before(ctx: ToolContext, inquiry: int, claim: dict[str, Any], used: list[str]) -> str | None:
    """A claim that says what an earlier one said, from the same words. A verdict is not asked for twice,
    so a rejected claim cannot come back in a shorter form until somebody accepts it."""
    words = set(re.findall(r"\w+", search_form(str(claim.get("statement")))))
    for row in current(ctx, inquiry, "finding"):
        body = body_of(row)
        shared = set(used) & set(body["evidence"])
        new_support = row["status"] != "supported" and not set(used) <= set(body["evidence"])
        if row["status"] == "draft" or not shared or new_support or not words:
            continue
        for said in filter(None, (body["statement"], body.get("first_statement"))):
            if len(words & set(re.findall(r"\w+", search_form(said)))) / len(words) >= SAME_WORDS:
                return f"{row['item']}, {row['status']}"
    return None


def unavailable_named(ctx: ToolContext, inquiry: int, text: str) -> list[dict[str, Any]]:
    words = name_words(text)
    found = []
    for row in current(ctx, inquiry, "authority"):
        body = body_of(row)
        name = name_words(str(body.get("name") or ""))
        if row["status"] == "unavailable" and len(name) >= 2 and name <= words:
            found.append(body)
    return found


def contexts(ctx: ToolContext, inquiry: int, items: list[str], width: int) -> list[dict[str, Any]]:
    library, found = _library(ctx), []
    for item in items:
        row = _get(ctx, inquiry, item)
        if row is None:
            continue
        e = body_of(row)
        text = library.text(e["document_id"], e["source_version"])
        start, end = max(0, e["start"] - width), min(len(text), e["end"] + width)
        found.append(
            {
                "case": e["title"],
                "decided": e["decided"],
                "quote": e["quote"],
                "surrounding_text": text[start:end],
                "generated_role_label": HINTS.get(e["role_hint"] or "", "none"),
            }
        )
    return found


def to_check(ctx: ToolContext, inquiry: int, items: list[str], width: int) -> list[dict[str, Any]]:
    """Claims as the verifier sees them: the statement and its sources, and nothing about how it came up."""
    found = []
    for item in items:
        row = _get(ctx, inquiry, item)
        if row:
            body = body_of(row)
            sources = contexts(ctx, inquiry, body["evidence"], width)
            found.append({"claim": item, "statement": body["statement"], "sources": sources})
    return found


def _verdicts(ctx: ToolContext, inquiry: int, message: dict[str, Any]) -> dict[str, Any]:
    """Join the language model's verdicts with the entailment model's and decide each claim."""
    last = bool(message.get("last"))
    given = {str(v.get("claim")): v for v in _dicts(message, "verdicts")}
    rows = [r for r in current(ctx, inquiry, "finding") if r["status"] in {"draft", "look_again", "narrow"}]
    rules = ctx.inquiry_rules
    if rules is None:
        raise ToolError("unavailable", "this workspace has no rules for verifying claims")
    readings = [verify.Nli("not_run", note="switched off") for _ in rows]
    if rules.nli:
        models = ctx.library.ranker.models if ctx.library and ctx.library.ranker else None
        width = WIDE if last else NEAR
        pairs = []
        for row in rows:
            sources = contexts(ctx, inquiry, body_of(row)["evidence"], width)
            pairs.append(([s["surrounding_text"] for s in sources], body_of(row)["statement"]))
        readings = verify.nli(models, pairs)
    again = []
    for row, reading in zip(rows, readings, strict=True):
        body, said = body_of(row), given.get(row["item"])
        verdict = said["verdict"] if said else "uncertain"
        decision = verify.decide(verdict, reading, last, rules.nli_silence_counts)
        check = {
            "statement": body["statement"],
            "context": "wide" if last else "near",
            "llm": verdict,
            "llm_reason": said.get("reason") if said else "no verdict was returned",
            "nli": reading.body(),
            "decision": decision,
        }
        body["checks"] = [*body["checks"], check]
        if said:
            body["role"] = said.get("role") or body["role"]
        if decision == "narrow":
            narrower = str((said or {}).get("narrower") or "").strip()
            if narrower and narrower != body["statement"]:
                body |= {"first_statement": body["statement"], "statement": narrower}
            else:
                decision = "rejected"
        save(ctx, inquiry, "finding", row["item"], body, decision, _links(ctx, row))
        if decision in {"look_again", "narrow"}:
            again.append(row["item"])
    return {
        "to_check": to_check(ctx, inquiry, again, WIDE),
        "findings": findings(ctx, inquiry),
    }


def _links(ctx: ToolContext, row: sqlite3.Row) -> list[tuple[Node, int]]:
    old = ctx.store.all(
        "SELECT parent_type, parent_id, parent_version FROM edges WHERE child_type = 'research' "
        "AND child_id = ? AND child_version = ?",
        row["uid"],
        row["version"],
    )
    return [(Node(p["parent_type"], p["parent_id"]), int(p["parent_version"])) for p in old]


def findings(ctx: ToolContext, inquiry: int) -> list[dict[str, Any]]:
    found = []
    pieces = {r["item"]: body_of(r) for r in current(ctx, inquiry, "evidence")}
    for row in current(ctx, inquiry, "finding"):
        body = body_of(row)
        sources = [pieces[e] for e in body["evidence"]]
        found.append(
            {
                "claim": row["item"],
                "status": row["status"],
                **{k: body.get(k) for k in ("issue", "side", "role", "statement")},
                "sources": [
                    {k: s[k] for k in ("document_id", "title", "source_version", "start", "end", "quote")}
                    for s in sources
                ],
                "reason": body["checks"][-1]["llm_reason"] if body["checks"] else None,
            }
        )
    return found


# --- challenges, conclusions and the end -----------------------------------------------------------------
def _challenges(ctx: ToolContext, inquiry: int, message: dict[str, Any]) -> dict[str, Any]:
    saved = []
    for challenge in _dicts(message, "challenges"):
        target = _get(ctx, inquiry, str(challenge.get("target")))
        if target is None or target["type"] not in {"finding", "conclusion"}:
            continue
        item = f"H{_next(ctx, inquiry, 'H')}"
        parents = _parent(ctx, inquiry, target["item"])
        save(ctx, inquiry, "challenge", item, challenge, "open", parents)
        saved.append({"id": item, "issue": body_of(target).get("issue"), **challenge})
    return {"challenges": saved}


def conclusion_problems(ctx: ToolContext, inquiry: int, message: dict[str, Any]) -> list[str]:
    rows = {r["item"]: r for r in current(ctx, inquiry)}
    good = {i for i, r in rows.items() if r["type"] == "finding" and r["status"] == "supported"}
    problems = []
    for number, c in enumerate(_dicts(message, "conclusions"), start=1):
        name = f"conclusion {number}"
        used = [*(c.get("claims") or []), *(c.get("contrary") or [])]
        if bad := [x for x in used if x not in good]:
            problems.append(f"{name} rests on {', '.join(bad)}, which are not verified findings")
        if not c.get("claims") and c.get("strength") != "open":
            problems.append(f"{name} names no finding it rests on, so its strength can only be open")
        facts = {i for i, r in rows.items() if r["type"] == "fact" and r["status"] == "active"}
        if bad := [f for f in c.get("facts") or [] if f not in facts]:
            problems.append(
                f"{name} names facts that are not on record or no longer current: {', '.join(bad)}"
            )
        if c.get("strength") == SETTLED and not _settled(ctx, inquiry, c):
            problems.append(f"{name} is called settled, but it has contrary claims or one judgment only")
        if c.get("issue") not in rows:
            problems.append(f"{name} belongs to no saved issue")
    covered = {c.get("issue") for c in _dicts(message, "conclusions")}
    answered = {a.get("challenge") for a in _dicts(message, "challenge_answers")}
    for item, row in rows.items():
        if row["type"] == "issue" and item not in covered:
            problems.append(f"issue {item} has no conclusion; if it stays open, say so in one")
        if row["type"] == "challenge" and row["status"] == "open" and item not in answered:
            problems.append(f"challenge {item} is not answered")
    return problems + unknown_cases(ctx, inquiry, str(message.get("answer") or ""))


def _settled(ctx: ToolContext, inquiry: int, conclusion: dict[str, Any]) -> bool:
    """Agreement needs at least two judgments, and nothing verified that points the other way."""
    used = conclusion.get("claims") or []
    sources = [s for f in findings(ctx, inquiry) if f["claim"] in used for s in f["sources"]]
    return not conclusion.get("contrary") and len({s["document_id"] for s in sources}) >= 2


def unknown_cases(ctx: ToolContext, inquiry: int, text: str) -> list[str]:
    """Cases that the answer names without a verified finding from them."""
    known = [name_words(str(s["title"])) for f in findings(ctx, inquiry) for s in f["sources"]]
    known += [name_words(str(body_of(r).get("name"))) for r in current(ctx, inquiry, "authority")]
    client = set().union(*(name_words(r["text"]) for r in visible_documents(ctx)), set())
    found = []
    for match in _CASE.finditer(text):
        words = name_words(match.group())
        if words and not words <= client and not any(len(words & k) >= min(2, len(words)) for k in known):
            found.append(f"the answer names {match.group()!r}, but no finding comes from that case")
    return found


def _conclusions(ctx: ToolContext, inquiry: int, message: dict[str, Any]) -> dict[str, Any]:
    wrong = conclusion_problems(ctx, inquiry, message)
    if wrong and not message.get("last"):
        ctx.store.trace("inquiry", "conclusions", output={"problems": wrong}, status="sent_back")
        return {"problems": wrong}
    good = {f["claim"] for f in findings(ctx, inquiry) if f["status"] == "supported"}
    facts = {r["item"] for r in current(ctx, inquiry, "fact") if r["status"] == "active"}
    issues = {r["item"] for r in current(ctx, inquiry, "issue")}
    for c in _dicts(message, "conclusions"):
        if c.get("issue") not in issues:
            continue
        body = {k: v for k, v in c.items() if k != "id"}
        body["claims"] = [x for x in c.get("claims") or [] if x in good]
        body["contrary"] = [x for x in c.get("contrary") or [] if x in good and x not in body["claims"]]
        body["facts"] = [x for x in c.get("facts") or [] if x in facts]
        if not body["claims"]:
            body["strength"] = "open"
        elif c.get("strength") == SETTLED and not _settled(ctx, inquiry, body):
            body["strength"] = "arguable"
        old = _get(ctx, inquiry, str(c.get("id") or ""))
        if old is None or old["type"] != "conclusion":
            same = [r for r in current(ctx, inquiry, "conclusion") if body_of(r)["issue"] == c["issue"]]
            old = same[0] if len(same) == 1 and same[0]["turn"] == ctx.store.turn else None
        if old:
            before = body_of(old)
            body["history"] = before.get("history", [])
            if before["statement"] != body["statement"]:
                body["history"] = [*body["history"], {"statement": before["statement"], "turn": old["turn"]}]
            if before.get("effect"):
                body["effect"] = before["effect"]
        item = old["item"] if old else f"K{_next(ctx, inquiry, 'K')}"
        used = [*body["claims"], *body["contrary"], *body["facts"], str(c["issue"])]
        parents = [p for x in used for p in _parent(ctx, inquiry, x)]
        save(ctx, inquiry, "conclusion", item, body, "active", parents)
    for answer in _dicts(message, "challenge_answers"):
        row = _get(ctx, inquiry, str(answer.get("challenge")))
        if row and row["type"] == "challenge" and row["status"] == "open":
            body = {**body_of(row), "answer": answer.get("why")}
            save(ctx, inquiry, "challenge", row["item"], body, str(answer.get("result")), _links(ctx, row))
    for gap in _dicts(message, "gaps"):
        same = [r for r in current(ctx, inquiry, "gap") if body_of(r)["missing"] == gap.get("missing")]
        if not same:
            parents = _parent(ctx, inquiry, str(gap.get("issue")))
            save(ctx, inquiry, "gap", f"G{_next(ctx, inquiry, 'G')}", gap, "open", parents)
    return {"problems": [], "conclusions": shown(ctx, inquiry, "conclusion")}


def _effects(ctx: ToolContext, inquiry: int, message: dict[str, Any]) -> dict[str, Any]:
    """For each reopened conclusion: does the change touch its substance or only its wording, and why."""
    for effect in _dicts(message, "effects"):
        row = _get(ctx, inquiry, str(effect.get("conclusion")))
        if row and row["type"] == "conclusion" and row["status"] == "stale":
            told = {"effect": effect.get("effect"), "why": effect.get("why"), "turn": ctx.store.turn}
            body = {**body_of(row), "effect": told}
            save(ctx, inquiry, "conclusion", row["item"], body, "stale", _links(ctx, row))
    return {"conclusions": shown(ctx, inquiry, "conclusion")}


def _stop(ctx: ToolContext, inquiry: int, message: dict[str, Any]) -> dict[str, Any]:
    body = {k: message.get(k) for k in ("reason", "note", "rounds")}
    save(ctx, inquiry, "stop", f"T{_next(ctx, inquiry, 'T')}", {**body, "uncovered": coverage(ctx, inquiry)})
    return {}


def shown(ctx: ToolContext, inquiry: int, type_: str) -> list[dict[str, Any]]:
    found = []
    for row in current(ctx, inquiry, type_):
        body = {k: v for k, v in body_of(row).items() if k not in {"id", "history"}}
        found.append({"id": row["item"], **body, "status": row["status"]})
    return found


def _library(ctx: ToolContext) -> Library:
    if ctx.library is None:
        raise ToolError("unavailable", "the court library is not available in this workspace")
    return ctx.library


def _state(ctx: ToolContext, inquiry: int, message: dict[str, Any]) -> dict[str, Any]:
    """Everything saved so far, so that a new worker or a later request goes on from it."""
    enquiries = shown(ctx, inquiry, "enquiry")
    return {
        "issues": shown(ctx, inquiry, "issue"),
        "facts": [f for f in shown(ctx, inquiry, "fact") if f["status"] == "active"],
        "old_facts": [f for f in shown(ctx, inquiry, "fact") if f["status"] == "stale"],
        "open_steps": [e for e in enquiries if e["status"] == "open"],
        "done_steps": [e for e in enquiries if e["status"] != "open"],
        "round": max((int(e.get("round") or 0) for e in enquiries), default=0),
        "evidence": shown(ctx, inquiry, "evidence"),
        "authorities": shown(ctx, inquiry, "authority"),
        "findings": findings(ctx, inquiry),
        "to_check": to_check(
            ctx,
            inquiry,
            [r["item"] for r in current(ctx, inquiry, "finding") if r["status"] == "draft"],
            NEAR,
        ),
        "conclusions": shown(ctx, inquiry, "conclusion"),
    }


_ACTS = {
    "state": _state,
    "issues": _issues,
    "facts": _facts,
    "steps": _steps,
    "step_done": _step_done,
    "evidence": _evidence,
    "claims": _claims,
    "verdicts": _verdicts,
    "challenges": _challenges,
    "conclusions": _conclusions,
    "effects": _effects,
    "stop": _stop,
}
