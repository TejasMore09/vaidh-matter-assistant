"""What would change a conclusion: missing evidence, the premise each piece would test, and its reach.

Only recorded premises and gaps are used. The order says how many open conclusions a piece bears on. It
says what to look for, and never what will be found or how the matter will end.
"""

from __future__ import annotations

import json
import re
from typing import Any

from vaidh.core.db import Store
from vaidh.core.scope import Scope
from vaidh.core.text import search_form
from vaidh.supervisor.inquiry import SETTLED

Row = dict[str, Any]
GENERAL = frozenset(
    re.findall(
        r"\w+",
        "the and for with from that between showing about any other evidence document record party partie "
        "copy verified verification relevant relating regarding whether confirming proof original",
    )
)
DIRECTIONS = ("strengthen", "weaken", "reverse")


def _records(store: Store, scope: Scope | None) -> dict[int, dict[str, Row]]:
    """The current research of every inquiry, by its short name."""
    if not store.one("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'research'"):
        return {}
    found: dict[int, dict[str, Row]] = {}
    for row in store.all("SELECT * FROM research WHERE valid_to_seq IS NULL ORDER BY rowid"):
        if scope is None or scope.permits(row["org"], row["matter"], row["visibility"]):
            line = {"type": row["type"], "status": row["status"], **json.loads(row["body"])}
            found.setdefault(row["inquiry"], {})[row["item"]] = line
    return found


def is_open(conclusion: Row) -> bool:
    return conclusion["status"] == "stale" or conclusion.get("strength") != SETTLED


def _premises(conclusion: Row) -> dict[str, str]:
    """What a conclusion rests on, and on which side each premise stands."""
    sides = {name: "for" for name in [*conclusion.get("claims", []), *conclusion.get("facts", [])]}
    return {**sides, **{name: "against" for name in conclusion.get("contrary", [])}}


def _tested(gap: Row, premises: dict[str, str]) -> list[str]:
    """The premises of this conclusion that a gap names."""
    return [t for t in gap.get("tests") or [] if t in premises]


def _unproven(conclusion: Row, records: dict[str, Row]) -> list[str]:
    """For a gap that names no premise: the client facts under the conclusion that nobody has proved."""
    return [f for f in conclusion.get("facts", []) if f in records and not records[f].get("proven")]


def _could(gap: Row, tested: list[str], premises: dict[str, str]) -> tuple[list[str], str]:
    """What the missing piece could do. The recorded direction counts; else it follows from the premises:
    a tested premise can hold or fall, and if nothing else carries the conclusion, it falls with it."""
    recorded = gap.get("could")
    if recorded in DIRECTIONS:
        return [recorded], "recorded"
    carrying = [name for name, side in premises.items() if side == "for"]
    if not carrying or (tested and set(carrying) <= set(tested)):
        return list(DIRECTIONS), "rule: no other premise carries the conclusion"
    return ["strengthen", "weaken"], "rule: other premises carry it as well"


def _words(text: str) -> frozenset[str]:
    found = {word.rstrip("s") for word in re.findall(r"[^\W_]{3,}", search_form(text))}
    return frozenset(found - GENERAL)


def _same_piece(one: frozenset[str], other: frozenset[str]) -> bool:
    """Two wordings of one missing piece: they share at least two telling words, and at least half of
    the shorter one. Every wording stays visible, so a wrong match can be seen."""
    shared = len(one & other)
    return one == other or (shared >= 2 and 2 * shared >= min(len(one), len(other)))


def missing_evidence(store: Store, scope: Scope | None = None, inquiry: int | None = None) -> Row:
    pieces: list[Row] = []
    conclusions = []
    for number, records in _records(store, scope).items():
        if inquiry not in {None, number}:
            continue
        gaps = {n: r for n, r in records.items() if r["type"] == "gap" and r["status"] == "open"}
        for name, conclusion in records.items():
            if conclusion["type"] != "conclusion" or not is_open(conclusion):
                continue
            premises, ref = _premises(conclusion), f"{number}-{name}"
            hits = [
                (gap_name, gap, _tested(gap, premises))
                for gap_name, gap in gaps.items()
                if gap.get("issue") == conclusion.get("issue")
                or name in (gap.get("tests") or [])
                or _tested(gap, premises)
            ]
            conclusions.append(
                {
                    "ref": ref,
                    "statement": conclusion["statement"],
                    "strength": conclusion.get("strength"),
                    "status": conclusion["status"],
                    "would_change": conclusion.get("would_change") or None,
                    "gaps": [f"{number}-{gap_name}" for gap_name, _, _ in hits],
                }
            )
            for gap_name, gap, tested in hits:
                named = bool(tested)
                tested = tested or _unproven(conclusion, records)
                could, basis = _could(gap, tested, premises)
                about = {
                    "conclusion": ref,
                    "statement": conclusion["statement"],
                    "tests": [_premise(records, t, premises[t]) for t in tested],
                    "premises_from": "recorded" if named else "rule: the unproven client facts under it",
                    "could": could,
                    "basis": basis,
                }
                _add(pieces, f"{number}-{gap_name}", gap, about)
    pieces.sort(key=lambda p: (-len({a["conclusion"] for a in p["bears_on"]}), p["gaps"][0]))
    ranked = [
        {
            "rank": n,
            "missing": p["missing"],
            "matters": p["matters"],
            "also_named": p["also_named"],
            "gaps": p["gaps"],
            "conclusions": len({a["conclusion"] for a in p["bears_on"]}),
            "bears_on": p["bears_on"],
        }
        for n, p in enumerate(pieces, start=1)
    ]
    unnamed = [c["ref"] for c in conclusions if not c["gaps"]]
    return {"open_conclusions": conclusions, "missing": ranked, "without_a_named_gap": unnamed, "note": NOTE}


NOTE = "This says what to look for. It does not say what will be found, or how the matter will end."


def _premise(records: dict[str, Row], name: str, side: str) -> Row:
    return {"ref": name, "side": side, "text": records.get(name, {}).get("statement", "")}


def _add(pieces: list[Row], ref: str, gap: Row, about: Row) -> None:
    """The same missing piece, named for two questions, is one piece with a longer reach."""
    words = _words(str(gap.get("missing")))
    same = next((p for p in pieces if ref in p["gaps"] or _same_piece(p["words"], words)), None)
    if same is None:
        same = {"missing": gap.get("missing"), "matters": gap.get("matters"), "words": words}
        same |= {"gaps": [], "bears_on": [], "also_named": []}
        pieces.append(same)
    if ref not in same["gaps"]:
        same["gaps"].append(ref)
        if gap.get("missing") != same["missing"]:
            same["also_named"].append(gap.get("missing"))
    if all(a["conclusion"] != about["conclusion"] for a in same["bears_on"]):
        same["bears_on"].append(about)


def as_text(found: Row) -> str:
    if not found["open_conclusions"]:
        return "No open conclusions are recorded."
    lines = [f"{len(found['open_conclusions'])} open conclusions, {len(found['missing'])} missing pieces"]
    for piece in found["missing"]:
        lines += ["", f"{piece['rank']}. {piece['missing']}  (bears on {piece['conclusions']})"]
        lines += [f"   also named: {'; '.join(piece['also_named'])}"] if piece["also_named"] else []
        for about in piece["bears_on"]:
            lines.append(f"   {about['conclusion']}: {about['statement']}")
            tests = [f"{t['ref']} ({t['side']}): {t['text']}" for t in about["tests"]]
            lines.append("     would test " + ("; ".join(tests) or "the open question itself"))
            lines.append(f"     could {', '.join(about['could'])} it ({about['basis']})")
    if found["without_a_named_gap"]:
        lines += ["", "No missing piece is recorded for: " + ", ".join(found["without_a_named_gap"])]
    return "\n".join([*lines, "", found["note"]])
