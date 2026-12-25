"""Default search against the same search with the metadata profile added. No model provider call.

    python -m eval.retrieval_profiles          writes results/retrieval_profiles.json and .md

Two measures. The known-item queries were measured before and are only read again (results/search_dev.json).
New are the queries that the agent itself wrote in the recorded investigations of the published questions:
does the search show the reference passage, or at least its judgment? The reference is read here, for
scoring only. A question whose reference names no court passage is left out. The queries were written in
runs that used the default search, and later ones react to what it showed, which favours the default.
"""

from __future__ import annotations

import json
import statistics
import time
from typing import Any

from vaidh import session
from vaidh.core.config import ROOT, load_config
from vaidh.tools.library import Library

from .research_score import load_reference, overlap

SETUPS = {"default": ("plain", "bm25", "merge"), "with metadata": ("plain", "metadata", "bm25", "merge")}
OUT = ROOT / "results"
DEEP, TOP = 20, (4, 10, 20)  # the agent asks for 4 passages
Row = dict[str, Any]


def recorded_queries(wanted: set[str]) -> dict[str, list[str]]:
    """Free queries of the saved investigations, by question. A search inside one judgment uses no ranking
    of the library, so it is left out."""
    found: dict[str, list[str]] = {}
    for path in sorted(OUT.glob("m3-*/runs/inv-*/trace.jsonl")):
        question = path.parent.name.split("-")[1]
        for line in path.read_text("utf-8").splitlines():
            row = json.loads(line)
            if question in wanted and row["kind"] == "tool" and row["name"] == "search_library":
                query = (row["input"] or {}).get("query")
                if query and not row["input"].get("document_id") and query not in found.get(question, []):
                    found.setdefault(question, []).append(query)
    return found


def first_place(passages: list[Row], hit: Any) -> int | None:
    return next((n for n, p in enumerate(passages, start=1) if hit(p)), None)


def measure() -> list[Row]:
    reference = load_reference()
    evidence = {e["evidence_id"]: e for e in reference["evidence"] if e["source_kind"] == "court"}
    wanted = {
        q["question_id"]: sorted(
            {i for f in q["required_findings"] for i in f["evidence_ids"]} & set(evidence)
        )
        for q in reference["questions"]
    }
    wanted = {question: items for question, items in wanted.items() if items}
    library = Library(session.DATA_DIR, session.INDEX, session.ranker(load_config()))
    library.find("warm up the models", k=DEEP, stages=SETUPS["with metadata"])
    lines = []
    for question, queries in recorded_queries(set(wanted)).items():
        for query in queries:
            for name, stages in SETUPS.items():
                started = time.perf_counter()
                found = library.find(query, k=DEEP, stages=stages)
                ms = (time.perf_counter() - started) * 1000
                if found["notes"]:
                    raise SystemExit(f"a stage was skipped, so nothing is measured: {found['notes']}")
                hits = found["passages"]
                places = {}
                for item in wanted[question]:
                    target = evidence[item]
                    places[item] = {
                        "passage": first_place(hits, lambda p, t=target: overlap(t, p)),
                        "judgment": first_place(
                            hits, lambda p, t=target: p["document_id"] == t["document_id"]
                        ),
                    }
                shown = [f"{p['document_id']}:{p['start']}" for p in hits]
                lines.append({"question": question, "query": query, "setup": name, "places": places,
                              "shown": shown, "ms": round(ms, 1)})  # fmt: skip
    return lines


def summary(lines: list[Row]) -> list[str]:
    out = [
        "| Question | Setup | Queries | Reference passages found by any query: @4 / @10 / @20 "
        "| Their judgments: @4 / @10 / @20 | Median ms |",
        "|---|---|---|---|---|---|",
    ]
    for question in dict.fromkeys(x["question"] for x in lines):
        for setup in SETUPS:
            some = [x for x in lines if (x["question"], x["setup"]) == (question, setup)]
            total = len(some[0]["places"])
            counts = []
            for kind in ("passage", "judgment"):
                hit = [
                    len({i for x in some for i, p in x["places"].items() if (p[kind] or 99) <= k})
                    for k in TOP
                ]
                counts.append(" / ".join(map(str, hit)) + f" of {total}")
            ms = statistics.median(x["ms"] for x in some)
            out.append(f"| {question} | {setup} | {len(some)} | {counts[0]} | {counts[1]} | {ms:.0f} |")
    return out


def main() -> None:
    saved = OUT / "retrieval_profiles.json"
    if not saved.exists():  # delete it to measure again
        text = json.dumps(measure(), ensure_ascii=False, indent=1)
        saved.write_text(text + "\n", "utf-8", newline="\n")
    lines = json.loads(saved.read_text("utf-8"))
    pairs = [(a, b) for a, b in zip(lines[::2], lines[1::2], strict=True)]
    same = [len({*a["shown"][:4]} & {*b["shown"][:4]}) for a, b in pairs]
    better = sum(_best(b) < _best(a) for a, b in pairs)
    worse = sum(_best(b) > _best(a) for a, b in pairs)
    known = json.loads((OUT / "search_dev.json").read_text("utf-8"))
    old = {}
    for name, setup in (("default", "plain + BM25"), ("with metadata", "fused")):
        some = [x for x in known if x["setup"] == setup]
        old[name] = [sum((x["place"] or 99) <= k for x in some) for k in (5, 20)] + [len(some)]
    body = [
        "# Retrieval profiles: default search against the same search with metadata added",
        "",
        *(__doc__ or "").split("\n\n", 2)[2].strip().splitlines(),
        "",
        "## Queries that the agent wrote",
        "",
        *summary(lines),
        "",
        f"Over {len(pairs)} queries, the first reference passage came earlier with metadata in {better}, "
        f"later in {worse}, and at the same place or not at all in {len(pairs) - better - worse}. Of the 4 "
        f"passages the agent sees, {statistics.mean(same):.1f} are the same on average.",
        "",
        "## Known items (measured before, results/search_dev.md)",
        "",
        "| Setup | Case found in the first 5 | in the first 20 |",
        "|---|---|---|",
        *(f"| {n} | {a}/{t} | {b}/{t} |" for n, (a, b, t) in old.items()),
        "",
        "**Decision:** the metadata profile stays out of the default search. It finds no reference passage "
        "that the default misses, and more often moves the first one down.",
    ]
    (OUT / "retrieval_profiles.md").write_text("\n".join(body) + "\n", "utf-8", newline="\n")
    print("\n".join(body))


def _best(line: Row) -> int:
    return min((p["passage"] or 99 for p in line["places"].values()), default=99)


if __name__ == "__main__":
    main()
