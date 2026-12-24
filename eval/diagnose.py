"""Where did the facts of a saved answer come from? Reads saved runs only. No model is called.

    python -m eval.diagnose SCORED.json [--labels 1]

For every labelled fact of a Task 2 run it looks at what the model was given while it answered:

    earlier work   the fact stood in the slots that the memory strategy supplies
    read again     the fact stood in records that this same request opened
    both, neither  as the names say

A fact counts as given if its value stands there (dates and amounts in any spelling), or else the words
of its source. If every fact was read again, the run says nothing about the memory strategy.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from vaidh.core.catalogue import dates_in
from vaidh.core.config import RUNS_DIR
from vaidh.core.db import Store
from vaidh.core.text import normalise
from vaidh.testing.fake_model import sections

from .cases import all_cases

# Every other part of a prompt that comes before the tools is a slot of the memory strategy.
OWN_PARTS = ("Request", "About this request", "Deliverable names", "Brief sections", "Calls left")
VALUES = ("date", "due", "is", "amount", "owner", "person", "status")


def given(store: Store, turn: int) -> tuple[str, str]:
    """What the model calls of this request were shown: earlier work, and records that were opened."""
    earlier, records = [], []
    for row in store.all("SELECT request FROM llm_calls WHERE turn = ? AND module <> 'summary'", turn):
        parts, before_tools = sections(json.loads(row["request"])["user"]), True
        for title, body in parts.items():
            before_tools = before_tools and title != "Tools"
            if before_tools and not title.startswith(OWN_PARTS):
                earlier.append(body)
            elif title.startswith("Records ("):
                records.append(body)
    return "\n".join(earlier), "\n".join(records)


def stands_in(item: dict[str, Any], text: str) -> bool:
    plain = normalise(text).casefold()
    if any(normalise(part).casefold() in plain for part in item["quote"].split(" / ")):
        return True
    values = [str(item[name]) for name in VALUES if name in item and item[name] != "open"]
    dates = {v for v in values if re.fullmatch(r"\d{4}-\d\d-\d\d", v)}
    if dates:
        return dates <= dates_in(text)
    if "amount" in item:
        return f"{item['amount']:,}" in text or str(item["amount"]) in text
    return False


def diagnose(run: str, case: dict[str, Any]) -> dict[str, Any]:
    store = Store(RUNS_DIR / run / "state.sqlite", run, readonly=True)
    try:
        row = store.one("SELECT MAX(turn) AS n FROM turns")
        turn = int(row["n"]) if row else 0
        earlier, records = given(store, turn)
        opened = store.all(
            "SELECT DISTINCT d.doc_id FROM edges e JOIN documents d ON d.uid = e.parent_id AND "
            "d.version = e.parent_version WHERE e.child_type = 'turn' AND e.child_id = ? "
            "AND e.parent_type = 'document'",
            str(turn),
        )
        recalled = store.all(
            "SELECT 1 FROM trace WHERE turn = ? AND kind = 'tool' AND name = 'read_memory' AND status = 'ok'",
            turn,
        )
    finally:
        store.close()
    where = {}
    for item in case["items"]:
        if "quote" not in item or item["type"] in {"observed", "proposal"}:
            continue
        found = (stands_in(item, earlier), stands_in(item, records))
        names = {(True, True): "both", (True, False): "earlier work", (False, True): "read again"}
        where[item["id"]] = names.get(found, "neither")
    return {
        "facts": where,
        "documents_opened": len(opened),
        "memory_reads": len(recalled),
        "earlier_work_chars": len(earlier),
        "memory_needed": any(place == "earlier work" for place in where.values()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Where the facts of saved Task 2 answers came from")
    parser.add_argument("scored", type=Path, nargs="+")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    lines = []
    names = ("Case", "Memory", "Model", "In both", "Only in earlier work", "Only read again")
    names += ("In neither", "Documents opened", "Memory needed")
    print(f"| {' | '.join(names)} |\n|{'---|' * len(names)}")
    for path in args.scored:
        report = json.loads(path.read_text("utf-8"))
        known = all_cases(report.get("labels_version", 1))
        for a in report["attempts"]:
            if a.get("not_run"):
                continue
            found = diagnose(a["run"], known[a["case"]])
            n = Counter(found["facts"].values())
            lines.append({"case": a["case"], "memory": a["memory"], "run": a["run"], **found})
            counts = [n[place] for place in ("both", "earlier work", "read again", "neither")]
            needed = "yes" if found["memory_needed"] else "no"
            cells = [
                a["case"],
                a["memory"],
                ", ".join(a["models"]),
                *counts,
                found["documents_opened"],
                needed,
            ]
            print(f"| {' | '.join(map(str, cells))} |")
    if args.out:
        args.out.write_text(json.dumps(lines, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")


if __name__ == "__main__":
    main()
