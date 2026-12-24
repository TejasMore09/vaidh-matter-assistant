"""Measures the library search on known items, without any model provider call.

    python -m eval.search_dev                 writes results/search_dev.md and .json

What was measured is kept in runs/, so a measure that was interrupted goes on where it stopped.

A query is a case name, a reporter citation or an issue sentence taken from one judgment. It is answered
when that case comes back. Versions of one case (a family) count as one, and all queries of a family are on
the same side of the split: the defaults are chosen on side A, and side B shows whether the choice holds.
The first three kinds are copied from the judgment, which favours keyword search. The fourth kind keeps only
those words of an issue sentence that many judgments use, so it is nearer to a question in one's own words.
Issue sentences come from generated annotations, which nobody has checked. The measure therefore says
which ranking finds a known case again. It does not say which passages are legally relevant.
"""

from __future__ import annotations

import json
import random
import re
import statistics
import time
from collections import Counter
from typing import Any

from vaidh import session
from vaidh.core.config import ROOT, RUNS_DIR, load_config
from vaidh.tools.library import Library

SEED, PER_KIND = 20301, 24
HARD = "issue, common words"
KINDS = ("case name", "citation", "issue sentence", HARD)
COMMON = 0.1  # share of the judgments that has to contain a word of a hard query
SETUPS = {
    "plain": ("plain",),
    "metadata": ("metadata",),
    "BM25": ("bm25",),
    "fused": ("plain", "metadata", "bm25"),
    "plain + BM25": ("plain", "bm25"),
    "fused + rerank": ("plain", "metadata", "bm25", "rerank"),
}
OUT = ROOT / "results"
PART = RUNS_DIR / "search_dev_part.jsonl"
TRIES = 3  # for one query, when the computer is busy and a model misses its time limit


def rows(name: str) -> list[dict[str, Any]]:
    with (session.DATA_DIR / name).open(encoding="utf-8") as file:
        return [json.loads(line) for line in file]


def queries() -> list[dict[str, Any]]:
    """The same list every time. Each family gives at most one query of each kind."""
    judgments = rows("documents/judgments.jsonl")
    issues = {
        r["document_id"]: [
            s["text"] for s in r["data"] if s["label"] == "ISSUE" and 80 <= len(s["text"]) <= 320
        ]
        for r in rows("annotations/rhetorical_roles.jsonl")
    }
    counts = Counter(w for j in judgments for w in set(re.findall(r"[a-z]{3,}", j["text"].lower())))
    shared = {w for w, n in counts.items() if n >= COMMON * len(judgments)}
    pick = random.Random(SEED)  # noqa: S311
    pick.shuffle(judgments)
    found: list[dict[str, Any]] = []
    for kind in KINDS[:3]:
        used: set[str] = set()
        for j in judgments:
            family = j["case_family_id"]
            if family in used or len(used) == PER_KIND:
                continue
            if kind == "case name":
                text = j["title"]
            elif kind == "citation":
                parts = [c.strip() for c in (j["citations"] or "").split(",")]
                parts = [
                    c for c in parts if re.search(r"\d{4}.*[A-Z].*\d|[A-Z].*\d{4}.*\d", c) and len(c) < 40
                ]
                text = pick.choice(parts) if parts else ""
            else:
                text = pick.choice(issues[j["document_id"]]) if issues.get(j["document_id"]) else ""
            if text:
                used.add(family)
                found.append({"kind": kind, "query": text, "family": family})
    for item in [q for q in found if q["kind"] == "issue sentence"]:
        words = [w for w in re.findall(r"[a-z]{3,}", item["query"].lower()) if w in shared]
        found.append({**item, "kind": HARD, "query": " ".join(words)})
    side = {f: "AB"[i % 2] for i, f in enumerate(sorted({q["family"] for q in found}))}
    return [{**q, "side": side[q["family"]]} for q in found]


def ranked_cases(library: Library, path: str, found: list[int]) -> list[str]:
    """The families of the first passages, with at most `per_case` from one family, as the tool does."""
    assert library.ranker  # noqa: S101
    limit, kept = library.ranker.settings.per_case, []
    for row in found:
        family = library._family(library._chunk(path, row)["document_id"])
        if kept.count(family) < limit:
            kept.append(family)
    return kept


def measure(library: Library, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    assert library.ranker  # noqa: S101
    lines = [json.loads(x) for x in PART.read_text(encoding="utf-8").splitlines()] if PART.exists() else []
    known = {(x["query"], x["setup"]) for x in lines}
    settings = library.ranker.settings
    for profile in ("plain", "metadata"):
        library._ensure(f"rag/{profile}/chunks.jsonl")
    encoding = {}
    for item in items:  # all vectors first, so that the two large models never have to share the memory
        started = time.perf_counter()
        library.ranker.vectors.models.encode([item["query"]])
        encoding[item["query"]] = (time.perf_counter() - started) * 1000
        library.ranker.vectors.of(item["query"])
    library.ranker.models.rerank("warm up", ["warm up"])  # loading is reported apart
    for name, stages in SETUPS.items():  # the slow setup comes last
        for item in items:
            words = library.words(item["query"])
            for keyword_profile in ("plain", "metadata") if name == "BM25" else (settings.keyword_profile,):
                path = f"rag/{keyword_profile}/chunks.jsonl"
                label = f"BM25 on {keyword_profile}" if name == "BM25" else name
                if (item["query"], label) in known:
                    continue
                found, notes, took = [], ["not run"], 0.0
                for _ in range(TRIES):
                    started = time.perf_counter()
                    found, _, notes = library.ranker.rank(
                        item["query"],
                        lambda n, w=words, p=path: library._keywords(w, p, n),
                        lambda some, p=path: [library._chunk_text(p, row) for row in some],
                        stages,
                    )
                    took = (time.perf_counter() - started) * 1000
                    if not notes:
                        break
                if notes:
                    raise SystemExit(f"a stage was skipped, so nothing is measured: {notes}")
                cases = ranked_cases(library, path, found)
                place = cases.index(item["family"]) + 1 if item["family"] in cases else None
                uses_vectors = {"plain", "metadata"} & set(stages)
                ms = took + encoding[item["query"]] * bool(uses_vectors)
                lines.append({**item, "setup": label, "place": place, "ms": ms})
                with PART.open("a", encoding="utf-8") as file:
                    file.write(json.dumps(lines[-1], ensure_ascii=False) + "\n")
    return lines


def table(lines: list[dict[str, Any]], side: str | None) -> list[str]:
    out = ["| Setup | " + " | ".join(f"{k}: @5 / @20" for k in KINDS) + " | All @5 | All @20 | Median ms |"]
    out.append("|---" * (len(KINDS) + 4) + "|")
    for setup in dict.fromkeys(x["setup"] for x in lines):
        mine = [x for x in lines if x["setup"] == setup and side in (None, x["side"])]

        def hits(some: list[dict[str, Any]], k: int) -> int:
            return sum(1 for x in some if x["place"] and x["place"] <= k)

        cells = []
        for kind in KINDS:
            some = [x for x in mine if x["kind"] == kind]
            cells.append(f"{hits(some, 5)} / {hits(some, 20)} of {len(some)}")
        every = [f"{hits(mine, k)}/{len(mine)} ({hits(mine, k) / len(mine):.0%})" for k in (5, 20)]
        ms = statistics.median(x["ms"] for x in mine)
        out.append(f"| {setup} | " + " | ".join([*cells, *every, f"{ms:,.0f}"]) + " |")
    return out


CHOICE = """## Default stages: plain vectors + BM25 + merging

- **Reranking is off.** It takes almost 7 seconds for each query. In the top 5 it finds 4 cases more than
  plain + BM25, because it is better on citations, and in the top 20 it finds 3 fewer.
- **Metadata vectors are off.** They rank worst, and adding them to the fusion lowers it.
- **Plain vectors stay on**, although BM25 alone is best in this table. Every query here is made of words from
  the judgment itself, so the measure cannot credit a passage that is found by its meaning. The vectors cost
  about 60 ms. The places that the fusion loses are mostly citations, and `follow_citation` looks those up.

Side A was used for the choice and side B gives the same order.""".splitlines()


def main() -> None:
    config = load_config()
    library = Library(session.DATA_DIR, session.INDEX, session.ranker(config))
    items = queries()
    lines = measure(library, items)
    OUT.mkdir(exist_ok=True)
    (OUT / "search_dev.json").write_text(json.dumps(lines, indent=1, ensure_ascii=False), encoding="utf-8")
    body = ["# Search: known-item measure", "", *(__doc__ or "").split("\n\n", 3)[3].strip().splitlines(), ""]
    body.append(f"{len(items)} queries: {PER_KIND} of each kind, seed {SEED}. No provider calls.")
    body.append("Time is one query on this machine, processor only, with the models loaded.")
    body += ["", *CHOICE]
    for title, side in (("Side A (choose)", "A"), ("Side B (check)", "B"), ("Both sides", None)):
        body += ["", f"## {title}", "", *table(lines, side)]
    (OUT / "search_dev.md").write_text("\n".join(body) + "\n", encoding="utf-8")
    print("\n".join(body))


if __name__ == "__main__":
    main()
