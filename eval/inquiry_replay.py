"""What the post-review rules for investigations would have done with the saved findings. No model runs.

    python -m eval.inquiry_replay

It reads the finished investigations in results/ and the two labelled sets of claims (unreviewed). It shows
three things: which conclusions left out a verified claim that points the other way, whether a challenge had
changed anything, and how often the new doubt about a claim is raised, for good claims and for bad ones. The
doubt only asks for a second reading. What that reading would have said is not known without a model.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from vaidh import session
from vaidh.core.config import ROOT
from vaidh.research import verify
from vaidh.tools.library import Library

from .verifier_dev import LABELS, places

OUT = ROOT / "results" / "post-review" / "investigation_replay.json"
DOUBTS = ROOT / "eval" / "labels" / "source_check.json"
NEAR = 1000, 400
Row = dict[str, Any]


def body(row: Row) -> Row:
    return json.loads(row["body"]) if isinstance(row["body"], str) else row["body"]


def conclusions(state: Path) -> tuple[list[Row], list[Row]]:
    rows = json.loads(state.read_text("utf-8"))["research"]
    now = [r for r in rows if r["valid_to_seq"] is None]
    good = {r["item"]: body(r) for r in now if r["type"] == "finding" and r["status"] == "supported"}
    found, final = [], [r for r in now if r["type"] == "conclusion"]
    for row in final:
        c = body(row)
        sides = {good[x]["side"] for x in c["claims"] if x in good} - {"background"}
        against = {"against", "qualifies"} if sides == {"for"} else {"for"} if sides == {"against"} else set()
        named = {
            x
            for r in final
            if body(r)["issue"] == c["issue"]
            for x in body(r)["claims"] + body(r)["contrary"]
        }
        left = [
            x for x, f in good.items() if f["issue"] == c["issue"] and f["side"] in against and x not in named
        ]
        settled = c["strength"] == "settled_in_supplied_texts"
        line = {"run": state.parent.name, "conclusion": row["item"], "strength": c["strength"]}
        now_is = "arguable" if left and settled else c["strength"]
        found.append({**line, "left_out": left, "strength_now": now_is})
    challenged = []
    for row in (r for r in now if r["type"] == "challenge"):
        target = next((body(r) for r in now if r["item"] == body(row)["target"]), {})
        versions = [
            (body(r)["strength"], sorted(body(r)["claims"]), sorted(body(r)["contrary"]))
            for r in rows
            if r["type"] == "conclusion" and body(r)["issue"] == target.get("issue")
        ]
        items = {r["item"] for r in final if body(r)["issue"] == target.get("issue")}
        changed = len({json.dumps(v) for v in versions}) > len(items)
        challenged.append({"run": state.parent.name, "challenge": row["item"], "said": row["status"],
                           "claims_or_strength_changed": changed})  # fmt: skip
    return found, challenged


def claims(library: Library) -> list[Row]:
    """Labelled claims of the development set, and the published findings that were read by hand."""

    def line(origin: str, id_: str, label: str, statement: str, place: Row) -> Row:
        text = library.text(place["document_id"], place["source_version"])
        quote = text[place["start"] : place["end"]]
        near = text[max(0, place["start"] - NEAR[0]) : place["end"] + NEAR[1]]
        return {
            "from": origin,
            "claim": id_,
            "label": label,
            "doubt": verify.overreach(statement, quote, near),
        }

    known = json.loads(LABELS.read_text("utf-8"))["claims"]
    found = [
        line("claims_dev", c["id"], "good" if c["kind"] == "supported" else c["kind"], c["statement"], p)
        for c, p in zip(known, places(known), strict=True)
    ]
    doubts = json.loads(DOUBTS.read_text("utf-8"))["doubts"]
    kinds = {(d["question"], d["strategy"], d["finding"]): d["kinds"] for d in doubts}
    for state in sorted((ROOT / "results" / "m3-investigation" / "runs").glob("inv-R0[12]-*/state.json")):
        _, question, strategy, _ = state.parent.name.split("-")
        rows = [r for r in json.loads(state.read_text("utf-8"))["research"] if r["valid_to_seq"] is None]
        pieces = {r["item"]: body(r) for r in rows if r["type"] == "evidence"}
        for row in rows:
            if row["type"] != "finding" or row["status"] != "supported":
                continue
            said = kinds.get((question, strategy, row["item"]), [])
            label = "says more than its text" if "B" in said else "wrong speaker" if said else "good"
            claim = body(row)
            found.append(line("published in round 1", f"{question} {strategy} {row['item']}", label,
                              claim["statement"], pieces[claim["evidence"][0]]))  # fmt: skip
    return found


def main() -> None:
    states = sorted((ROOT / "results").glob("*/runs/inv-*/state.json"))
    ended, challenged = [], []
    for state in states:
        one, two = conclusions(state)
        ended, challenged = ended + one, challenged + two
    read = claims(Library(session.DATA_DIR, session.INDEX))
    count: dict[str, Counter[str]] = {}
    for row in read:
        count.setdefault(f"{row['from']}: {row['label']}", Counter())[
            "doubt" if row["doubt"] else "none"
        ] += 1
    report = {
        "label": "post-review, no model; labels unreviewed",
        "conclusions": {
            "checked": len(ended),
            "left_out_a_verified_contrary_claim": [e for e in ended if e["left_out"]],
        },
        "challenges": {
            "answered": len(challenged),
            "called_reopened_by_the_model": sum(c["said"] == "reopened" for c in challenged),
            "claims_or_strength_changed": sum(c["claims_or_strength_changed"] for c in challenged),
            "all": challenged,
        },
        "doubts": {k: f"{c['doubt']}/{sum(c.values())}" for k, c in sorted(count.items())},
        "claims": read,
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")
    left = report["conclusions"]["left_out_a_verified_contrary_claim"]
    asked = report["challenges"]
    lines = [
        "# Investigation rules, tried on saved findings",
        "",
        *(__doc__ or "").split("\n\n", 2)[2].strip().splitlines(),
        "",
        f"- Conclusions that left out a verified claim pointing the other way: {len(left)} of {len(ended)}.",
    ]
    for e in left:
        change = f"strength {e['strength']}, now {e['strength_now']}"
        lines.append(f"  - `{e['run']}` {e['conclusion']}: {', '.join(e['left_out'])}; {change}")
    lines += [
        f"- Challenges: {asked['answered']}. "
        f"The model called {asked['called_reopened_by_the_model']} "
        f"reopened. The claims or the strength of the conclusion did change in "
        f"{asked['claims_or_strength_changed']}.",
        "",
        "| Claims | A second reading is asked for |",
        "|---|---|",
        *(f"| {k} | {v} |" for k, v in report["doubts"].items()),
    ]
    OUT.with_suffix(".md").write_text("\n".join(lines) + "\n", "utf-8", newline="\n")
    print("\n".join(lines[-22:]))


if __name__ == "__main__":
    main()
