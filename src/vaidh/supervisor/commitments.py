"""Lists every commitment in a new meeting or message, one record each, before the request is served.

The model lists; this code checks. A record is saved only if its quote is in the source. Its owner and
date are kept only if quoted words state them, and are otherwise stored as open. Sentences that read like
a task but are in no record go back to the model once. What was listed and could not be saved is
remembered, so that no answer can say that everything was recorded.

The step sees one source at a time and nothing else. Its records therefore take the class of that source:
the client can see their own task from a meeting they attended, and never the team's internal work.
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from vaidh.core.authority import CLIENT_MESSAGE, TRANSCRIPT
from vaidh.core.catalogue import dates_in, month_days_in, parse_date
from vaidh.core.graph import Node, document, link, turn_node
from vaidh.core.scope import strictest
from vaidh.core.text import locate, normalise
from vaidh.tools import proposals
from vaidh.tools.base import ToolContext, ToolError
from vaidh.tools.documents import visible_documents

NO_OWNER, NO_DUE = "not assigned", "not agreed"
PART = 20000  # characters of a source that one model call reads
MAX_TITLE = 300
# Words with which people take on, ask for, or put off a task. They only decide what is looked at twice.
_CUES = re.compile(
    r"\b(?:I|we|you|they|he|she)(?:['\u2019]ll|\s+(?:will|shall|must|need|should|can|undertake|promise|agree))\b"
    r"|\bplease\b|\b(?:can|could|would|will)\s+(?:you|we|someone|somebody|anyone)\b|\blet['\u2019]s\b"
    r"|\bneeds?\s+(?:to|a|an|the)\b|\b(?:hold|assign|send|prepare|arrange|obtain|collect|submit)\b"
    r"|\bto do\b|\baction\b|\bworking towards\b|\bstill (?:to|being)\b",
    re.I,
)
# Words that say something is missing or still has to be done, by whomever.
_NEED = re.compile(
    r"\b(?:we|they|someone|somebody)\s+(?:still\s+)?(?:need|must|have\s+to)\b|\bneeds?\s+to\s+be\b"
    r"|\bstill\s+(?:has|have|needs?)\s+to\b|\b(?:we|they)(?:['\u2019]ll|\s+will)\s+assign\b",
    re.I,
)
_YES = re.compile(
    r"\s*(?:yes|sure|ok(?:ay)?|agreed|certainly|of course|will do|no problem)\b(?!\s*,?\s*but\b)"
    r"[^.!?\n]*[.!]?",
    re.I,
)
_SPEAKER = re.compile(r"\s*(?:\[[^\]\n]*\]\s*)?([A-Z][^:\n.?!]{0,39}):")
_SELF = re.compile(r"\b(?:I|me|my|mine|I['\u2019]ll|I['\u2019]m|I['\u2019]ve)\b")


# --- what has to be read -------------------------------------------------------------------------
def waiting(ctx: ToolContext) -> list[sqlite3.Row]:
    """Meetings and messages of this matter, as this person may see them, that were never listed."""
    seen = {
        (r["uid"], r["version"]) for r in ctx.store.all("SELECT uid, version FROM scans WHERE complete = 1")
    }
    return [
        row
        for row in visible_documents(ctx)
        if row["authority"] in {TRANSCRIPT, CLIENT_MESSAGE}
        and row["matter"] == ctx.scope.matter
        and (row["uid"], row["version"]) not in seen
    ]


def parts(text: str) -> list[tuple[int, str]]:
    """The text in pieces that one call can read, cut at line ends."""
    found, start = [], 0
    while start < len(text):
        end = min(len(text), start + PART)
        if end < len(text) and (cut := text.rfind("\n", start, end)) > start:
            end = cut + 1
        found.append((start, text[start:end]))
        start = end
    return found


def assignments(ctx: ToolContext, row: sqlite3.Row) -> list[dict[str, Any]]:
    """One worker assignment for each part of a source."""
    _carry_over(ctx, row)
    link(ctx.store, turn_node(ctx.store.turn), 1, [(Node("document", row["uid"]), row["version"])])
    source = {"uid": row["uid"], "version": row["version"]}
    pieces = parts(row["text"])
    return [
        {
            "phase": "commitments",
            "mode": "workspace",
            "source": {**source, "part": number, "parts": len(pieces)},
            "about": {"source_id": row["doc_id"], "version": row["label"], "kind": row["kind"]},
            "text": text,
            "saved": [_shown(r) for r in saved_for(ctx, row["visibility"])],
        }
        for number, (_, text) in enumerate(pieces, start=1)
    ]


def saved_for(ctx: ToolContext, visibility: str) -> list[sqlite3.Row]:
    """Open commitments whose class is not stricter than the source, so that none leaks into it."""
    rows = ctx.store.all(
        "SELECT * FROM followups WHERE valid_to_seq IS NULL AND org = ? AND matter = ? ORDER BY rowid",
        ctx.scope.org,
        ctx.scope.matter,
    )
    return [r for r in rows if strictest([r["visibility"], visibility]) == visibility]


def _shown(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": short_id(row["uid"]),
        "title": row["title"],
        "owner": row["owner"] or NO_OWNER,
        "due": row["due"] or NO_DUE,
        "status": row["status"],
    }


def short_id(uid: str) -> str:
    return uid.rsplit("followup-", 1)[-1]


def _carry_over(ctx: ToolContext, row: sqlite3.Row) -> None:
    """A new version of a source keeps the commitments whose words are still in it. The others end."""
    store = ctx.store
    for old in store.all(
        "SELECT * FROM followups WHERE valid_to_seq IS NULL AND source_uid = ? AND source_version <> ?",
        row["uid"],
        row["version"],
    ):
        quotes = [old["quote"], old["owner_quote"], old["due_quote"]]
        node = Node("followup", old["uid"])
        if all(locate(q, row["text"]) for q in quotes if q):
            status = "open" if old["status"] == "stale" else old["status"]
            version = store.revise(
                "followups", old["uid"], source_version=row["version"], status=status, turn=store.turn
            )
            link(store, node, version, [(Node("document", row["uid"]), row["version"])])
        else:
            store.db.execute(
                "UPDATE followups SET valid_to_seq = ? WHERE uid = ? AND version = ?",
                (store.seq, old["uid"], old["version"]),
            )
            store.trace(
                "commitment", "ended", input={"id": short_id(old["uid"])}, status="no_longer_in_source"
            )


# --- what the model listed -----------------------------------------------------------------------
def receive(ctx: ToolContext, message: dict[str, Any]) -> dict[str, Any]:
    """Check the list. Send it back once with what is wrong, and save it the second time."""
    source = message.get("source") or {}
    row = document(ctx.store, str(source.get("uid")), int(source.get("version") or 0))
    if row is None or not ctx.scope.permits(row["org"], row["matter"], row["visibility"]):
        raise ToolError("not_found", "no such source")
    listed = [r for r in message.get("records") or [] if isinstance(r, dict)]
    other = [str(line) for line in message.get("not_commitments") or []]
    pieces = parts(row["text"])
    text = pieces[int(source.get("part") or 1) - 1][1]
    wrong = problems(ctx, row, listed) + uncovered(text, listed, other) + dismissed(text, listed, other)
    if wrong and not message.get("final"):
        ctx.store.trace(
            "commitment", "list_check", input={"source": row["doc_id"]}, output=wrong, status="sent_back"
        )
        return {"problems": wrong}
    with ctx.store.transaction():
        unsaved = [str(r.get("title"))[:MAX_TITLE] for r in listed if not _save(ctx, row, r)]
        ctx.store.insert(
            "scans",
            uid=row["uid"],
            version=row["version"],
            part=int(source.get("part") or 1),
            turn=ctx.store.turn,
            listed=len(listed),
            unsaved="\n".join(unsaved),
            unexplained="\n".join(uncovered(text, listed, other) + dismissed(text, listed, other)),
            complete=int(int(source.get("part") or 1) == len(pieces)),
        )
    ctx.store.trace(
        "commitment",
        "listed",
        input={"source": row["doc_id"], "version": row["label"], "part": source.get("part")},
        output={"listed": len(listed), "saved": len(listed) - len(unsaved), "unsaved": unsaved},
        status="incomplete" if unsaved else "ok",
    )
    return {"problems": [], "listed": len(listed), "saved": len(listed) - len(unsaved)}


def uncovered(text: str, listed: list[dict[str, Any]], other: list[str]) -> list[str]:
    """Sentences that read like a task but are neither quoted by a record nor marked as no task."""
    covered = []
    for quote in [
        *(str(r.get(n) or "") for r in listed for n in ("quote", "owner_quote", "due_quote")),
        *other,
    ]:
        if span := locate(quote, text):
            covered.append(span)
    found = []
    for sentence in re.finditer(r"[^\n.?!]+(?:[.?!]+|\n|$)", text):
        if not _CUES.search(sentence.group()) or len(sentence.group().split()) < 4:
            continue
        if not any(start < sentence.end() and end > sentence.start() for start, end in covered):
            found.append(
                f"no record quotes this, and it is not in not_commitments: {sentence.group().strip()!r}"
            )
    return found


def dismissed(text: str, listed: list[dict[str, Any]], other: list[str]) -> list[str]:
    """Sentences set aside as no task although they say that something is needed. They are asked about."""
    spans = [s for r in listed if (s := locate(_text(r, "quote"), text))]
    found = []
    for sentence in other:
        span = locate(sentence, text)
        if span and _NEED.search(sentence) and not any(a < span[1] and b > span[0] for a, b in spans):
            found.append(
                f"not_commitments holds {sentence.strip()!r}, which says that something is needed. List it "
                f"as a record, with owner {NO_OWNER!r} if nobody took it, unless another record already "
                "stands for the same task"
            )
    return found


def problems(ctx: ToolContext, row: sqlite3.Row, listed: list[dict[str, Any]]) -> list[str]:
    found = []
    known = {short_id(r["uid"]) for r in saved_for(ctx, row["visibility"])}
    for number, item in enumerate(listed, start=1):
        name = f"record {number} ({_text(item, 'title')[:50]})"
        span = locate(_text(item, "quote"), row["text"])
        if span is None:
            found.append(f"{name}: the quote is not in the source")
            continue
        if _text(item, "change") != "new" and _slug(item.get("id")) not in known:
            found.append(f"{name}: there is no saved commitment {item.get('id')!r}; use change new")
        owner, due = _owner(row["text"], item), _due(row["text"], item)
        if owner is None and _text(item, "owner").lower() not in {"", NO_OWNER}:
            found.append(
                f"{name}: owner_quote does not show that {_text(item, 'owner')} takes this on. Quote the "
                f"words in which that person accepts or is given the task, or write {NO_OWNER!r}"
            )
        speaker = speaker_at(row["text"], span[0])
        if speaker and _text(item, "owner").lower() == NO_OWNER and _undertakes(_text(item, "quote")):
            found.append(f"{name}: {speaker} says I will. Is {speaker} the owner?")
        if due is None and _text(item, "due").lower() not in {"", NO_DUE}:
            found.append(f"{name}: due_quote does not contain the date {_text(item, 'due')}")
        if _text(item, "due").lower() == NO_DUE and len(month_days_in(_text(item, "quote"))) == 1:
            found.append(f"{name}: the quote contains a date. Is it the due date?")
    return found


def _undertakes(quote: str) -> bool:
    return bool(re.search(r"\bI(?:['\u2019]ll| will| shall| undertake| promise)\b", quote))


def _save(ctx: ToolContext, row: sqlite3.Row, item: dict[str, Any]) -> bool:
    store, text = ctx.store, row["text"]
    title, quote = _text(item, "title")[:MAX_TITLE], locate(_text(item, "quote"), text)
    if not title or quote is None:
        return False
    old = None
    if _text(item, "change") != "new":
        uid = f"{row['org']}/{row['matter']}/followup-{_slug(item.get('id'))}"
        known = {r["uid"] for r in saved_for(ctx, row["visibility"])}
        old = store.current("followups", uid) if uid in known else None
    if old and _text(item, "change") == "same":
        return True  # it is on record already, and this source does not change it
    old = old or same_words(ctx, row["uid"], row["version"], title, quote)
    owner, due = _owner(text, item), _due(text, item)
    asked = {"owner": (_text(item, "owner").lower(), NO_OWNER), "due": (_text(item, "due").lower(), NO_DUE)}
    dropped = [
        n
        for n, kept in (("owner", owner), ("due", due))
        if kept is None and asked[n][0] not in {"", asked[n][1]}
    ]
    if dropped:
        store.trace("commitment", "fields_withheld", input={"title": title}, output={"fields": dropped})
    parents = [(Node("document", row["uid"]), int(row["version"]))]
    new: dict[str, Any] = {
        "title": title,
        "owner": owner[0] if owner else None,
        "owner_quote": owner[1] if owner else None,
        "due": due[0] if due else None,
        "due_quote": due[1] if due else None,
        "status": "done" if item.get("status") == "done" else "open",
        "source_uid": row["uid"],
        "source_version": int(row["version"]),
        "quote": text[quote[0] : quote[1]],
    }
    if old and old["source_uid"] != row["uid"]:
        # The new source changes only what it speaks about. The rest still rests on the earlier one.
        for name in ("owner", "due"):
            if new[name] is None and old[name] is not None:
                new |= {name: old[name], f"{name}_quote": old[f"{name}_quote"]}
        parents.append((Node("document", old["source_uid"]), int(old["source_version"])))
    uid = old["uid"] if old else _new_uid(ctx, row, title)
    if old and all(old[k] == v for k, v in new.items()):
        return True
    version = store.revise(
        "followups",
        uid,
        **new,
        turn=store.turn,
        org=row["org"],
        matter=row["matter"],
        visibility=strictest([row["visibility"], *([old["visibility"]] if old else [])]),
    )
    link(store, Node("followup", uid), version, parents)
    proposals.agreed(ctx, uid, title, new["owner"], new["due"])
    return store.current("followups", uid) is not None


def same_words(
    ctx: ToolContext, uid: str, version: int, title: str, span: tuple[int, int]
) -> sqlite3.Row | None:
    """A saved commitment from the same words of the same source with nearly the same title."""
    source = document(ctx.store, uid, version)
    wanted = _title_words(title)
    for row in ctx.store.all(
        "SELECT * FROM followups WHERE valid_to_seq IS NULL AND source_uid = ? AND source_version = ?",
        uid,
        version,
    ):
        found = locate(row["quote"], source["text"]) if source else None
        shared = wanted & _title_words(row["title"])
        close = len(shared) * 2 >= max(1, min(len(wanted), len(_title_words(row["title"]))))
        if found and found[0] < span[1] and span[0] < found[1] and close:
            return row
    return None


def _title_words(title: str) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z]{4,}", normalise(title).lower())}


def _new_uid(ctx: ToolContext, row: sqlite3.Row, title: str) -> str:
    base, number = f"{row['org']}/{row['matter']}/followup-{_slug(title)[:48].strip('-')}", 1
    uid = base
    while ctx.store.one("SELECT 1 FROM followups WHERE uid = ?", uid):
        number += 1
        uid = f"{base}-{number}"
    return uid


# --- owner and date: only as stated --------------------------------------------------------------
def _owner(text: str, item: dict[str, Any]) -> tuple[str, str] | None:
    """The person, and the words that show it. None when no quoted words do."""
    owner = _text(item, "owner")
    if not owner or owner.lower() == NO_OWNER:
        return None
    for quote in (_text(item, "owner_quote"), _text(item, "quote")):
        if (span := locate(quote, text)) and names_owner(owner, text, span):
            return owner, text[span[0] : span[1]]
    said = accepted(owner, text, _text(item, "quote"))
    return (owner, said) if said else None


def accepted(owner: str, text: str, request: str) -> str | None:
    """The words with which this person says yes to a request, in the reply that follows it directly.

    A request that is addressed to somebody else by name is not accepted by this."""
    span = locate(request, text)
    asker = speaker_at(text, span[0]) if span else None
    if span is None or not asker or asker.lower() == owner.lower():
        return None
    called = re.match(r"\s*([A-Z][\w-]+),", text[span[0] : span[1]])
    if called and called.group(1).lower() not in owner.lower().split():
        return None
    end = text.find("\n", span[1])
    reply = (
        re.compile(r"\s*(?:\[[^\]\n]*\]\s*)?([A-Z][^:\n.?!]{0,39}):").match(text, end) if end >= 0 else None
    )
    if reply is None or reply.group(1).strip().lower() != owner.lower():
        return None
    yes = _YES.match(text, reply.end())
    return yes.group().strip() if yes else None


def _due(text: str, item: dict[str, Any]) -> tuple[str, str] | None:
    due = _text(item, "due")
    if not due or due.lower() == NO_DUE:
        return None
    for quote in (_text(item, "due_quote"), _text(item, "quote")):
        if (span := locate(quote, text)) and (value := stated_due(due, quote, text)):
            return value, text[span[0] : span[1]]
    return None


def speaker_at(text: str, position: int) -> str | None:
    """Who speaks at this place: the name before the colon in a transcript, or the sender of a message."""
    line = text.rfind("\n", 0, position) + 1
    said = re.match(r"\s*(?:\[[^\]\n]*\]\s*)?([A-Z][^:\n.?!]{0,39}):\s", text[line:])
    if said:
        return said.group(1).strip()
    sender = re.search(r"^From:\s*([^.\n<,(]{1,40})", text, re.M | re.I)
    return sender.group(1).strip() if sender else None


def names_owner(owner: str, text: str, span: tuple[int, int]) -> bool:
    """True when the words name the person as the one who acts, or the person says it of themselves."""
    quote = text[span[0] : span[1]]
    speaker = speaker_at(text, span[0])
    if speaker and speaker.lower() == owner.lower():
        return bool(_SELF.search(quote) or re.search(rf"\b{re.escape(owner)}\b", quote, re.I))
    return bool(re.search(rf"\b{re.escape(owner)}\b", quote, re.I))


def stated_due(due: str, quote: str, text: str) -> str | None:
    """The date if the quote states it. A missing year is taken from the same document."""
    value = parse_date(due)
    if value is None:
        return None
    if value in dates_in(quote):
        return value
    years = {found[:4] for found in dates_in(text)}
    stated = (int(value[5:7]), int(value[8:])) in month_days_in(quote)
    return value if stated and years == {value[:4]} else None


def _text(item: dict[str, Any], name: str) -> str:
    return str(item.get(name) or "").strip()


def _slug(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")[:60].removeprefix("followup-")


# --- for the answer ------------------------------------------------------------------------------
def unsaved(ctx: ToolContext) -> list[dict[str, Any]]:
    """Sources this person may see whose list could not be saved in full, and sources never listed."""
    found = []
    for row in ctx.store.all("SELECT * FROM scans WHERE unsaved <> ''"):
        source = document(ctx.store, row["uid"], row["version"])
        if source and ctx.scope.permits(source["org"], source["matter"], source["visibility"]):
            found.append({"source": source["doc_id"], "titles": row["unsaved"].split("\n")})
    return found
