"""Follows a cited name or citation to a judgment of the supplied library, if it is there.

Names and reporter citations are written in many ways, so a match has a confidence and the words that
matched. Two cases that fit about equally well are reported as ambiguous. For a case that is not in the
library, all that can be said about it is what the citing judgment says.
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from vaidh.core.text import normalise, search_form

from .base import Args, ToolContext, ToolError, ToolResult, ToolSpec
from .library import TEXTS, Library, LibraryError, _library, _remember

ABSENT = "cited, not available in the library"
SURE, LEAD = 0.7, 0.15  # needed confidence, and needed distance to the next different case
AROUND = 350
_NOISE_WORDS = (
    "the of and or in on for by a an m s ms mr mrs smt shri sri dr prof messrs co company "
    "corporation corp ltd limited pvt private anr another ors others etc vs v versus through its "
    "lrs lr dead deceased union state india govt government"
)
_NOISE = frozenset(_NOISE_WORDS.split(" "))
_YEAR = re.compile(r"\b(1[89]\d\d|20\d\d)\b")


def reporter_key(citation: str) -> tuple[str, frozenset[int]] | None:
    """The reporter and its numbers, whatever their order: `(2001) 3 SCC 5` equals `2001 (3) SCC 5`."""
    text = normalise(citation).upper().replace(".", "")
    text = re.sub(r"\bSUPREME COURT\b", "SC", text)
    text = re.sub(r"\bSUPP?L?E?M?E?N?T?A?R?Y?\b", "SUPP", text)
    numbers = frozenset(int(n) for n in re.findall(r"\d+", text))
    letters = [w for w in re.findall(r"[A-Z]+", re.sub(r"\(L&S\)", "LS", text))]
    if "AIR" in letters and "SCW" not in letters:
        letters = ["AIR"]
    name = "".join(letters)
    return (name, numbers) if name and len(numbers) >= 2 and _YEAR.search(text) else None


def _pieces(citations: str) -> list[str]:
    return [p.strip() for p in re.split(r",|;", citations or "") if p.strip()]


def name_words(name: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{2,}", search_form(name)) if w not in _NOISE}


def _sides(name: str) -> tuple[set[str], set[str]]:
    parts = re.split(r"\bv(?:s|ersus)?\b\.?", search_form(name), maxsplit=1)
    return name_words(parts[0]), name_words(parts[1]) if len(parts) > 1 else set()


def _name_score(wanted: str, title: str) -> float:
    """How well two case names agree. Both parties have to fit; titles can be cut short."""
    (a, b), (x, y) = _sides(wanted), _sides(title)
    if not a or not x:
        return 0.0

    def part(p: set[str], q: set[str]) -> float:
        if not p or not q:
            return 0.3  # nothing but common words, such as a state against another
        same = sum(1 for w in p if any(w == v or (len(w) > 4 and _near(w, v)) for v in q))
        return same / min(len(p), len(q))

    return min(1.0, (part(a, x) + part(b, y)) / 2 if b or y else part(a, x) / 2)


def _near(a: str, b: str) -> bool:
    """One letter more, less or different."""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(p != q for p, q in zip(a, b, strict=True)) <= 1
    long, short = (a, b) if len(a) > len(b) else (b, a)
    return any(long[:i] + long[i + 1 :] == short for i in range(len(long)))


def resolve(
    library: Library, name: str = "", citation: str = "", year: str = "", court: str = "", citing: str = ""
) -> dict[str, Any]:
    path = TEXTS["clean_v1"]
    library._ensure(path)
    wanted = reporter_key(citation) if citation else None
    stated = _YEAR.search(year or "")
    found = []
    for row in library.db.execute("SELECT * FROM records WHERE path = ?", (path,)):
        if row["document_id"] == citing:
            continue
        matched, by_citation = [], False
        for piece in _pieces(row["citations"]) if wanted else []:
            key = reporter_key(piece)
            if key and key[0] == wanted[0] and wanted[1] <= key[1]:  # type: ignore[index]
                by_citation = True
                matched.append(piece)
                break
        by_name = _name_score(name, row["title"] or "") if name else 0.0
        if by_name >= 0.5:
            matched.append(row["title"])
        score = 0.9 + 0.09 * (by_name >= 0.5) if by_citation else 0.8 * by_name
        if by_citation and name and by_name < 0.3:
            score = 0.6  # the numbers fit and the names do not: one of them is wrong
        decided = (row["decided"] or "")[:4]
        if stated and decided and not by_citation:
            gap = abs(int(stated.group()) - int(decided))
            score += 0.12 if gap == 0 else 0.0 if gap == 1 else -0.35
        if court and row["court"] and not name_words(court) <= name_words(row["court"]) | {"court"}:
            score -= 0.2
        if score >= 0.4:
            found.append((round(min(score, 0.99), 2), row, matched))
    found.sort(key=lambda f: (-f[0], f[1]["document_id"]))
    matches = [
        {
            "document_id": row["document_id"],
            "title": row["title"],
            "decided": row["decided"],
            "confidence": score,
            "matched_text": matched,
        }
        for score, row, matched in found[:3]
    ]
    if not found or found[0][0] < SURE:
        return {"status": ABSENT, "matches": matches}
    rivals = [f for f in found[1:] if f[1]["family"] != found[0][1]["family"] or not f[1]["family"]]
    if rivals and found[0][0] - rivals[0][0] < LEAD:
        return {"status": "ambiguous", "matches": matches}
    return {"status": "resolved", "matches": matches[:1]}


def said_there(library: Library, citing: str, name: str, citation: str) -> dict[str, Any] | None:
    """The words around the place where the citing judgment names the other case."""
    text = library.text(citing, "clean_v1")
    first = [w for w in re.findall(r"[A-Za-z]{4,}", name) if w.lower() not in _NOISE]
    marks = [m for m in (citation.strip(), name.strip(), " ".join(first[:2]), *first[:1]) if len(m) > 3]
    for mark in marks:
        pattern = r"\s+".join(re.escape(part) for part in mark.split())
        if found := re.search(pattern, text, re.I):
            start, end = max(0, found.start() - AROUND), min(len(text), found.end() + AROUND)
            return library.passage(citing, "clean_v1", start, end)
    return None


def follow_citation(ctx: ToolContext, args: Args) -> ToolResult:
    name, citation = args.get("name", "").strip(), args.get("citation", "").strip()
    if not name and not citation:
        raise ToolError("missing_argument", "give the case name, its citation, or both")
    citing = args.get("cited_in", "").strip()
    library = _library(ctx)
    try:
        found = resolve(library, name, citation, args.get("year", ""), args.get("court", ""), citing)
        said = said_there(library, citing, name, citation) if citing else None
    except LibraryError as error:
        raise ToolError("unavailable", str(error)) from None
    if said:
        _remember(ctx, [said])
        found["said_in_citing_judgment"] = said
    if found["status"] == ABSENT:
        found["rule"] = "Say only what the citing judgment says about this case, and that it is not available"
    known = {k: v for k, v in args.items() if v}
    short = [{k: m[k] for k in ("document_id", "confidence")} for m in found["matches"]]
    return ToolResult(found | {"asked": known}, summary={"status": found["status"], "matches": short})


def title_of(library: Library, document_id: str) -> sqlite3.Row | None:
    library._ensure(TEXTS["clean_v1"])
    return library.db.execute(
        "SELECT * FROM records WHERE path = ? AND document_id = ?", (TEXTS["clean_v1"], document_id)
    ).fetchone()


SPECS = {
    "follow_citation": ToolSpec(
        "Find a case that a judgment cites in the court library, by name, citation, year and court.",
        {
            "name": "case name as cited",
            "citation": "optional: reporter citation as cited",
            "year": "optional: year of the decision",
            "court": "optional: court",
            "cited_in": "optional: ID of the judgment that cites it",
        },
        follow_citation,
    )
}
