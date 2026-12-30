"""Observation windows: a bounded pause after new documents and before the next request.

    reactive   waits; the next request will find the documents
    proactive  a model reviews every new document
    adaptive   code looks first (triage.py); a model reviews only the documents that touch something

A window belongs to the last trusted person who was active. It approves nothing and carries nothing out.
Whatever it suggests is an ordinary proposal that waits for an exact approval. The review of one document
ends in exactly one outcome, which this code checks before it is saved.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from vaidh.core.authority import COURT, LABELS
from vaidh.core.catalogue import dates_in
from vaidh.core.db import now
from vaidh.core.graph import Node, document, link, turn_node, turn_visibility
from vaidh.core.models import Payload, SourceRef, canonical, digest
from vaidh.core.scope import strictest
from vaidh.core.text import locate, normalise
from vaidh.tools import proposals
from vaidh.tools.actions import FIELDS, make_payload, parse_moment, save_proposal
from vaidh.tools.base import ToolContext, ToolError

from .commitments import NO_DUE, NO_OWNER, names_owner, stated_due
from .questions import is_empty
from .triage import PRIVATE, court_records, previous, related, triage
from .values import another_hearing_day

STRATEGIES = ("reactive", "proactive", "adaptive")
REVIEW = "document_review"  # kind of the turn in which a window's documents are reviewed
OUTCOMES = ("new_proposal", "modified_proposal", "cancelled_proposal", "clarification", "no_action")
PRIORITIES = ("high", "normal", "low")
UNKNOWN = {"", NO_OWNER, NO_DUE, "unknown", "none", "not stated"}
MAX_ACTIONS = 5
NEAR = 3000  # characters of another record that a review is shown


# --- opening ---------------------------------------------------------------------------------------
def open_window(
    ctx: ToolContext, strategy: str, event_id: str, arrived: list[tuple[SourceRef, list[str]]]
) -> dict[str, Any]:
    """Decide what the window does, and record why. Every document gets its reasons, reviewed or not."""
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown workflow strategy {strategy!r}")
    looked = []
    for ref, stale in arrived:
        row = document(ctx.store, ref.uid, ref.version)
        if row is None or not _concerns(ctx, row):
            continue  # not this person's: the window does not say that it exists
        line = {"uid": ref.uid, "version": ref.version, "doc_id": row["doc_id"], "stale": stale}
        if strategy == "reactive":
            looked.append({**line, "review": False})
            continue
        found = triage(ctx, row, stale)
        review = strategy == "proactive" or found["material"]
        looked.append({**line, "review": review, "material": found["material"], "reasons": found["reasons"]})
    decision = "review" if any(d["review"] for d in looked) else "no_review" if looked else "wait"
    if strategy == "reactive":
        decision = "wait"
    return {"decision": decision, "reason": _why(strategy, looked), "documents": looked, "event": event_id}


def _why(strategy: str, looked: list[dict[str, Any]]) -> str:
    if not looked:
        return "none of the new documents belongs to the matter of the last active person"
    if strategy == "reactive":
        return "the reactive strategy waits for the next request"
    if strategy == "proactive":
        return "the proactive strategy reviews every new document"
    parts = []
    for item in looked:
        rules = [r for r in item["reasons"] if r["material"] == item["review"]]
        parts.append(f"{item['doc_id']}: {'; '.join(r['why'] for r in rules)}")
    return " | ".join(parts)


def save_window(ctx: ToolContext, strategy: str, found: dict[str, Any], turn: int | None) -> int:
    return ctx.store.insert(
        "windows",
        event_id=found["event"],
        strategy=strategy,
        actor_id=ctx.scope.actor_id,
        turn=turn,
        decision=found["decision"],
        reason=found["reason"],
        documents=canonical(found["documents"]),
        seq=ctx.store.seq,
        org=ctx.scope.org,
        matter=ctx.scope.matter,
        visibility=ctx.scope.work_class,
        opened=now(),
    )


def _concerns(ctx: ToolContext, row: sqlite3.Row) -> bool:
    same = row["org"] == ctx.scope.org and row["matter"] == ctx.scope.matter
    return (
        same
        and row["visibility"] != PRIVATE
        and ctx.scope.permits(row["org"], row["matter"], row["visibility"])
    )


# --- one review ------------------------------------------------------------------------------------
def receive(ctx: ToolContext, message: dict[str, Any]) -> dict[str, Any]:
    window = ctx.store.one("SELECT * FROM windows WHERE turn = ?", ctx.store.turn)
    if window is None:
        raise ToolError("no_window", "no observation window is open")
    row = _next(ctx, window)
    if message.get("act") == "next":
        return {"brief": brief(ctx, window, row) if row is not None else None}
    if row is None:
        raise ToolError("nothing_to_review", "every document of this window has been reviewed")
    given = message.get("review") or {}
    if message.get("document") != f"{row['doc_id']}@{row['version']}":
        raise ToolError("wrong_document", "this is not the document under review")
    judged = Judgment(ctx, window, row, given)
    if judged.wrong and not message.get("final"):
        ctx.store.trace("window", "review_check", output={"problems": judged.wrong}, status="sent_back")
        return {"problems": judged.wrong}
    return {"problems": [], "saved": judged.save()}


def _next(ctx: ToolContext, window: sqlite3.Row) -> sqlite3.Row | None:
    """The first document of the window without a saved review. A new worker goes on from here."""
    for item in json.loads(window["documents"]):
        done = ctx.store.one(
            "SELECT 1 FROM document_reviews WHERE turn = ? AND uid = ? AND version = ?",
            window["turn"],
            item["uid"],
            item["version"],
        )
        if item["review"] and not done:
            return document(ctx.store, item["uid"], item["version"])
    return None


def _stale(window: sqlite3.Row, row: sqlite3.Row) -> list[str]:
    listed = json.loads(window["documents"])
    return next(d["stale"] for d in listed if (d["uid"], d["version"]) == (row["uid"], row["version"]))


def brief(ctx: ToolContext, window: sqlite3.Row, row: sqlite3.Row) -> dict[str, Any]:
    """Everything the model sees for one document. Each record shown is linked to this turn."""
    found = triage(ctx, row, _stale(window, row))
    before = previous(ctx, row)
    arrived = [document(ctx.store, d["uid"], d["version"]) for d in json.loads(window["documents"])]
    others = [d for d in arrived if d is not None and d["uid"] != row["uid"]]
    others += [d for d in court_records(ctx) if d["uid"] not in {row["uid"], *(o["uid"] for o in others)}]
    shown = [row, *([before] if before is not None else []), *others]
    link(ctx.store, turn_node(ctx.store.turn), 1, [(Node("document", d["uid"]), d["version"]) for d in shown])
    return {
        "document": {**_head(row), "text": row["text"]},
        "earlier_version": {**_head(before), "text": before["text"]} if before is not None else None,
        "other_records": [{**_head(d), "text": d["text"][:NEAR]} for d in others],
        "records": related(ctx, row, _stale(window, row)),
        "found_by_code": [{"rule": r["rule"], "why": r["why"]} for r in found["reasons"]],
        "earlier_requests": _asked(ctx),
        "key": f"{row['doc_id']}@{row['version']}",
    }


def _head(row: sqlite3.Row) -> dict[str, Any]:
    names = {"id": row["doc_id"], "version": row["label"], "kind": row["kind"]}
    return {**names, "authority": LABELS[row["authority"]]}


def _asked(ctx: ToolContext) -> list[dict[str, Any]]:
    """The last requests of this matter, because a standing wish such as a rule for dates is in them."""
    clause, params = ctx.scope.where()
    rows = ctx.store.all(
        f"SELECT * FROM turns WHERE kind <> ? AND status <> 'queued' AND {clause} "  # noqa: S608
        "ORDER BY turn DESC LIMIT 4",
        REVIEW,
        *params,
    )
    rows = [r for r in rows if r["matter"] == ctx.scope.matter and r["visibility"] != PRIVATE]
    return [
        {"from": r["actor_id"], "text": r["text"], "attached": json.loads(r["attachments"])}
        for r in rows[::-1]
    ]


class Judgment:
    """The model's review of one document, checked field by field. What fails goes back once; the second
    time it is left out, and the review ends in the outcome that the rest still supports."""

    def __init__(
        self, ctx: ToolContext, window: sqlite3.Row, row: sqlite3.Row, given: dict[str, Any]
    ) -> None:
        self.ctx, self.row, self.given = ctx, row, given
        self.records = {r["ref"]: r for r in related(ctx, row, _stale(window, row))}
        self.wrong: list[str] = []
        self.outcome = str(given.get("outcome"))
        self.reason, self.question = _text(given, "reason"), _text(given, "question")
        self.target = self._target()
        self.actions = [a for raw in given.get("actions") or [] if (a := self._action(raw))][:MAX_ACTIONS]
        self._check()

    # --- checks ------------------------------------------------------------------------------
    def _problem(self, text: str) -> None:
        self.wrong.append(text)

    def _target(self) -> sqlite3.Row | None:
        """The waiting proposal that the review changes or cancels."""
        ref = _text(self.given, "changes")
        if not ref:
            return None
        type_, _, name = ref.partition(":")
        if ref not in self.records or type_ not in {"proposal", "approval"}:
            self._problem(f"changes: {ref!r} is not a waiting proposal or approval in the list of records")
            return None
        if type_ == "approval":
            approval = self.ctx.store.one("SELECT action_id FROM approvals WHERE approval_id = ?", name)
            name = approval["action_id"] if approval else ""
        found = self.ctx.store.current("proposals", name)
        if found is None:
            self._problem(f"changes: no proposal is saved for {ref!r}; make a new_proposal instead")
        return found

    def _check(self) -> None:
        if locate(_text(self.given, "quote"), self.row["text"]) is None:
            self._problem("quote: these words are not in the new document; copy them exactly")
        if self.outcome not in OUTCOMES:
            self._problem(f"outcome must be one of {', '.join(OUTCOMES)}")
        if not self.reason:
            self._problem("reason is empty")
        for item in self.given.get("affected") or []:
            if _text(item, "ref") not in self.records:
                self._problem(f"affected: {_text(item, 'ref')!r} is not in the list of records")
        changing = self.outcome in {"modified_proposal", "cancelled_proposal"}
        if changing and self.target is None and "changes" not in " ".join(self.wrong):
            self._problem(f"{self.outcome} needs the ref of the waiting proposal in `changes`")
        if changing and self.target is not None and self._outranked(self.target):
            self._problem(
                f"a record of authority {LABELS[self.row['authority']]!r} cannot change or cancel an action "
                "that rests on a higher one. Ask with a clarification instead"
            )
        if self.outcome == "new_proposal" and not self.actions:
            self._problem("new_proposal needs at least one action that passes the checks")
        if self.outcome == "modified_proposal" and len(self.actions) != 1:
            self._problem("modified_proposal needs exactly one action, the new form of the waiting one")
        if self.outcome == "clarification" and not self.question:
            self._problem("a clarification needs a question")
        if self.outcome == "clarification" and self.question and is_empty(self.question):
            self._problem("the question names nothing: say what exactly a person must decide or confirm")
        if self.outcome == "no_action" and (day := self._other_hearing_day()):
            self._problem(
                f"the document puts the hearing on another day ({day}) than the court record. No action may "
                "follow from it, but its sender has the wrong date. Ask with a clarification"
            )
        if self.outcome in {"cancelled_proposal", "clarification", "no_action"} and self.given.get("actions"):
            self._problem(f"{self.outcome} has no actions; one review ends in one outcome")

    def _other_hearing_day(self) -> str:
        """A less reliable record that puts the hearing on another day than the court does. Nothing may
        follow from it, but its sender believes the wrong date, so somebody has to be asked."""
        if self.row["authority"] >= COURT:
            return ""
        return another_hearing_day(self.row["text"], [d["text"] for d in court_records(self.ctx)])

    def _outranked(self, target: sqlite3.Row) -> bool:
        refs = [
            document(self.ctx.store, s["uid"], s["version"]) for s in json.loads(target["source_versions"])
        ]
        return any(r is not None and r["authority"] > self.row["authority"] for r in refs)

    def _action(self, raw: dict[str, Any]) -> dict[str, Any] | None:
        """One action with only the owner, date and time that the documents support. The rest stays open."""
        name = f"action {_text(raw, 'title')[:50]!r}"
        type_, open_fields = _text(raw, "type"), []
        if type_ not in FIELDS:
            self._problem(f"{name}: type must be one of {', '.join(FIELDS)}")
            return None
        span = locate(_text(raw, "quote"), self.row["text"])
        if span is None:
            self._problem(f"{name}: the quote is not in the new document")
            return None
        quote = self.row["text"][span[0] : span[1]]
        old = json.loads(self.target["fields"]) if self.target is not None else {}
        fields = {n: _text(raw, n) for n in ("title", "location", "recipient", "text") if n in _own(type_)}
        fields = {n: v for n, v in fields.items() if v.lower() not in UNKNOWN}
        if type_ == "message" and not (fields.get("recipient") and fields.get("text")):
            self._problem(f"{name}: a message needs a recipient and a text")
            return None
        if "owner" in _own(type_):
            fields["owner"] = self._owner(raw, name, span, old)
        if type_ == "task":
            fields["due"] = self._due(raw, name, quote, old)
        if type_ == "reminder":
            hearing = self._hearing(raw, name)
            if hearing is None:
                return None
            fields["hearing_at"] = hearing
            fields["remind_at"] = self._remind(raw, name, hearing, old)
        open_fields = [n for n, v in fields.items() if not v]
        try:
            payload = make_payload(type_, fields)
        except ToolError as error:
            self._problem(f"{name}: {error}")
            return None
        priority = _text(raw, "priority").lower()
        about = {
            "priority": priority if priority in PRIORITIES else "normal",
            "depends_on": [str(d) for d in raw.get("depends_on") or [] if str(d).strip()],
            "open_fields": open_fields,
            "quote": quote,
            "reason": self.reason[:500],
            "from_window": self.ctx.store.turn,
        }
        return {"payload": payload, "about": about}

    def _owner(self, raw: dict[str, Any], name: str, span: tuple[int, int], old: dict[str, str]) -> str:
        owner = _text(raw, "owner")
        if owner.lower() in UNKNOWN:
            return ""
        said = locate(_text(raw, "owner_quote"), self.row["text"]) or span
        named = names_owner(owner, self.row["text"], span) or names_owner(owner, self.row["text"], said)
        if named or owner.lower() == old.get("owner", "").lower():
            return owner
        self._problem(f"{name}: no quoted words give it to {owner}; write {NO_OWNER!r}")
        return ""

    def _due(self, raw: dict[str, Any], name: str, quote: str, old: dict[str, str]) -> str:
        due = _text(raw, "due")
        if due.lower() in UNKNOWN:
            return ""
        if value := stated_due(due, quote, self.row["text"]) or (due if due == old.get("due") else None):
            return value
        self._problem(f"{name}: the quote does not state the date {due}; write {NO_DUE!r}")
        return ""

    def _hearing(self, raw: dict[str, Any], name: str) -> str | None:
        """The hearing of a reminder has to be stated by a court record, never by a message about it."""
        given = _text(raw, "hearing_at")
        try:
            hearing = parse_moment("hearing_at", given)
        except ToolError as error:
            self._problem(f"{name}: {error}")
            return None
        if self.row["authority"] < COURT:
            self._problem(f"{name}: only a court record can set a hearing; ask with a clarification")
            return None
        if hearing[:10] not in dates_in(self.row["text"]):
            self._problem(f"{name}: the new document states no hearing on {hearing[:10]}")
            return None
        return hearing

    def _remind(self, raw: dict[str, Any], name: str, hearing: str, old: dict[str, str]) -> str:
        """A time to be reminded at counts if a rule stands behind it: the waiting action's own distance
        to its hearing, or a time that an earlier request asked for. Otherwise it stays open."""
        given = _text(raw, "remind_at")
        if given.lower() in UNKNOWN:
            return ""
        try:
            wanted = parse_moment("remind_at", given)
        except ToolError as error:
            self._problem(f"{name}: {error}")
            return ""
        if (rule := _distance(old)) and rule == _distance({"remind_at": wanted, "hearing_at": hearing}):
            return wanted
        clock = datetime.fromisoformat(wanted)
        forms = {
            f"{clock:%H:%M}",
            f"{clock.hour % 12 or 12}:{clock:%M %p}",
            f"{clock.hour % 12 or 12} {clock:%p}",
        }
        asked = " ".join(f"{a['text']} {canonical(a['attached'])}" for a in _asked(self.ctx)).lower()
        if not rule and any(form.lower() in asked for form in forms):
            return wanted
        why = (
            "the waiting action kept another distance to its hearing"
            if rule
            else "nobody has asked for this time"
        )
        self._problem(f"{name}: remind_at: {why}; keep the rule, or write {NO_DUE!r}")
        return ""

    # --- saving ------------------------------------------------------------------------------
    def save(self) -> dict[str, Any]:
        """Save the outcome that the checks leave. One transaction: a crash leaves nothing or all of it."""
        self._settle()
        ctx, row = self.ctx, self.row
        with ctx.store.transaction():
            made = self._save_actions() if self.outcome in {"new_proposal", "modified_proposal"} else []
            if self.outcome == "modified_proposal" and self.target is not None and made:
                self._end(self.target, "replaced", {"replaced_by": made[0]["action_id"]})
            if self.outcome == "cancelled_proposal" and self.target is not None:
                here = [{"uid": row["uid"], "version": row["version"]}]
                self._end(self.target, "cancelled", {"cancelled_because": self.reason, "cancelled_on": here})
            if self.outcome == "new_proposal" and not any(m["status"] == "proposed" for m in made):
                self.outcome = "no_action"
                self.reason = f"nothing new to propose: {'; '.join(m['why'] for m in made)}"
            span = locate(_text(self.given, "quote"), row["text"])
            saved = {
                "outcome": self.outcome,
                "what_changed": _text(self.given, "what_changed")[:500],
                "quote": row["text"][span[0] : span[1]] if span else "",
                "reason": self.reason[:800],
                "question": self.question[:500] if self.outcome == "clarification" else "",
                "affected": self._affected(),
                "proposals": made,
                "corrected": self.wrong,
            }
            number = ctx.store.insert(
                "document_reviews",
                turn=ctx.store.turn,
                uid=row["uid"],
                version=row["version"],
                **{k: canonical(v) if isinstance(v, list) else v for k, v in saved.items()},
                seq=ctx.store.seq,
                org=ctx.scope.org,
                matter=ctx.scope.matter,
                visibility=strictest([turn_visibility(ctx.store, ctx.scope.work_class), row["visibility"]]),
            )
            parents = [(Node("document", row["uid"]), int(row["version"]))]
            link(ctx.store, Node("document_review", str(number)), 1, parents)
            ctx.store.trace(
                "window",
                "document_reviewed",
                input={"document": row["doc_id"], "version": row["label"]},
                output={k: saved[k] for k in ("outcome", "reason", "question", "proposals", "affected")},
                status="corrected" if self.wrong else "ok",
            )
            ctx.faults.hit("during_document_review")
        return saved

    def _settle(self) -> None:
        """The outcome that is left when some of it failed the checks twice."""
        if not self.wrong:
            return
        if self.outcome == "no_action" and (day := self._other_hearing_day()):
            self.outcome = "clarification"
            self.question = (
                f"This record puts the hearing on another day ({day}) than the court record does. "
                "Who tells its sender which date holds?"
            )
            return
        outcome, usable = self.outcome, self.target is not None and not self._outranked(self.target)
        if outcome == "modified_proposal" and usable and self.actions:
            self.actions = self.actions[:1]
        elif (
            (outcome == "cancelled_proposal" and usable)
            or (outcome == "new_proposal" and self.actions)
            or (outcome == "no_action" and self.reason)
        ):
            pass
        elif self.question:
            self.outcome = "clarification"
        else:
            self.outcome = "no_action"
            self.reason = f"the review did not pass the checks: {'; '.join(self.wrong)}"

    def _save_actions(self) -> list[dict[str, Any]]:
        """Each action once. One that waits already, was cancelled on the same facts, is agreed on record or
        was carried out is not proposed again."""
        ctx, made = self.ctx, []
        here = SourceRef(uid=self.row["uid"], version=self.row["version"])
        for action in self.actions:
            payload: Payload = action["payload"]
            action_id = "act-" + digest([payload.hash, [here.model_dump()]])[:10]
            line = {"action_id": action_id, "type": payload.type, "fields": payload.fields}
            line |= {k: action["about"][k] for k in ("priority", "depends_on", "open_fields")}
            if known := self._known(payload, here):
                made.append({**line, **known})
                continue
            about = action["about"]
            if self.outcome == "modified_proposal" and self.target is not None:
                about = {**about, "replaces": self.target["uid"]}
            save_proposal(ctx, action_id, payload, [here], about)
            made.append({**line, "status": "proposed", "why": self.reason[:200]})
        return made

    def _known(self, payload: Payload, here: SourceRef) -> dict[str, str] | None:
        ctx = self.ctx
        if done := proposals.carried_out(ctx, payload):
            return {"action_id": done, "status": "on_record", "why": "it is approved or carried out already"}
        for row in proposals.alike(ctx, payload, ("proposed",)):
            if set(payload.fields.items()) <= set(json.loads(row["fields"]).items()):
                return {
                    "action_id": row["uid"],
                    "status": "waiting",
                    "why": "the same proposal waits already",
                }
        if row := proposals.cancelled_before(ctx, payload, [here]):
            return {"action_id": row["uid"], "status": "cancelled_before", "why": "it was cancelled earlier"}
        if payload.type == "task":
            for ref, record in self.records.items():
                task = Payload(type="task", fields={"title": str(record["text"])})
                if ref.startswith("followup:") and proposals.same_act(task, payload):
                    return {"action_id": ref, "status": "on_record", "why": "this task is agreed already"}
        return None

    def _end(self, target: sqlite3.Row, status: str, note: dict[str, Any]) -> None:
        if target["status"] in {"replaced", "cancelled", "executed"}:
            return
        about = {**json.loads(target["about"] or "{}"), **note}
        self.ctx.store.revise("proposals", target["uid"], status=status, about=canonical(about))

    def _affected(self) -> list[dict[str, str]]:
        """What code found through the graph, and what the model named from the same list."""
        found = {
            ref: {"ref": ref, "how": str(r["because"]), "by": "code"}
            for ref, r in self.records.items()
            if r["because"] == "its source changed" or r.get("status") == "needs_approval"
        }
        for item in self.given.get("affected") or []:
            ref = _text(item, "ref")
            if ref in self.records:
                found.setdefault(ref, {"ref": ref, "how": _text(item, "how")[:300], "by": "review"})
        if self.row["version"] > 1:
            before = f"document:{self.row['doc_id']}@{int(self.row['version']) - 1}"
            found[before] = {"ref": before, "how": "replaced by the new version", "by": "code"}
        for replaced in self.ctx.store.all(
            "SELECT doc_id, version FROM documents WHERE superseded_by = ?", self.row["uid"]
        ):
            name = f"document:{replaced['doc_id']}@{replaced['version']}"
            found[name] = {"ref": name, "how": "replaced by the new document", "by": "code"}
        return list(found.values())


def _own(type_: str) -> tuple[str, ...]:
    return FIELDS[type_]  # type: ignore[index]


def _distance(fields: dict[str, str]) -> tuple[int, str] | None:
    """How many days before the hearing, and at what time of day."""
    try:
        remind = datetime.fromisoformat(fields["remind_at"])
        hearing = datetime.fromisoformat(fields["hearing_at"])
    except (KeyError, ValueError):
        return None
    return (hearing.date() - remind.date()).days, f"{remind:%H:%M %z}"


def _text(item: dict[str, Any], name: str) -> str:
    return str(item.get(name) or "").strip()


# --- closing ---------------------------------------------------------------------------------------
def result(ctx: ToolContext, turn: int) -> dict[str, Any]:
    """The end of a window's turn in the form of a request's result. Every sentence is written from the
    saved rows."""
    rows = ctx.store.all("SELECT * FROM document_reviews WHERE turn = ? ORDER BY review_id", turn)
    lines, asked, sources, made = [], [], [], []
    for row in rows:
        doc = document(ctx.store, row["uid"], row["version"])
        name = f"{doc['doc_id']} {doc['label']}" if doc else "a document"
        sources.append(doc["doc_id"] if doc else "")
        new = [p for p in json.loads(row["proposals"]) if p["status"] == "proposed"]
        made += new
        ending = row["outcome"].replace("_", " ")
        lines.append(f"{name}: {ending}. {normalise(row['reason'])}")
        if row["question"]:
            asked.append(row["question"])
    return {
        "outcome": "needs_approval" if made else "success",
        "answer": "\n".join(lines),
        "facts": {},
        "clarification_questions": asked,
        "evidence_ids": [s for s in sources if s],
        "rejected_evidence_ids": [],
        "deliverables": [],
        "reviewed": len(rows),
    }
