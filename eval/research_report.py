"""Writes results/m3_investigation.md from the saved scores. No number in it is typed by hand.

python -m eval.research_report
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from vaidh.core.config import ROOT, RUNS_DIR

from .research_score import RESULT

OUT = ROOT / "results" / "m3_investigation.md"
DOUBTS = ROOT / "eval" / "labels" / "source_check.json"
CLAIMS = RUNS_DIR / "m3_reference_claims.json"
FROZEN = ROOT / "results" / "m3-investigation" / "frozen.json"
NAMES = {"one_shot": "I-A one-shot", "iterative": "I-B iterative", "adversarial": "I-C adversarial"}


def seconds(row: dict[str, Any]) -> int:
    start, end = (datetime.fromisoformat(row[k]) for k in ("started", "ended"))
    return round((end - start).total_seconds())


def share(part: int, whole: int) -> str:
    return f"{part}/{whole}"


def parts(judged: dict[str, Any]) -> str:
    every = [p for group in judged["parts"].values() for p in group]
    return share(every.count("correct"), len(every))


def items(judged: dict[str, Any]) -> str:
    return share(list(judged["items"].values()).count("correct"), len(judged["items"]))


def table(head: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return [*lines, *("| " + " | ".join(row) + " |" for row in rows), ""]


def quality(row: dict[str, Any], doubts: list[dict[str, Any]]) -> list[str]:
    found, support = row["records"], row["support"]
    good = sum(s["verdict"] == "supported" for s in support)
    mine = [d for d in doubts if (d["question"], d["strategy"]) == (row["question"], row["strategy"])]
    wrong = sum(v == "wrong" for v in row["report"]["items"].values())
    return [
        row["question"],
        NAMES[row["strategy"]],
        items(row["answer"]),
        items(row["report"]),
        str(wrong),
        parts(row["report"]),
        share(len(found["used_in_a_finding"]), len(found["reference_passages"])),
        share(len(found["competing_used"]), len(found["competing"])) if found["competing"] else "none set",
        share(good, len(support)),
        share(len(support) - len(mine), len(support)),
        share(len(found["citation_links"]), found["citation_links_wanted"])
        if found["citation_links_wanted"]
        else "none set",
        share(found["judgments_used"], found["judgments_shown"]),
    ]


def cost(row: dict[str, Any]) -> list[str]:
    return [
        row["question"],
        NAMES[row["strategy"]],
        f"{row['model_calls']} ({row['provider_errors']} failed)",
        str(row["tool_calls"]),
        f"{row['input_tokens']:,}",
        f"{row['output_tokens']:,}",
        str(seconds(row)),
        f"{row['stop']['reason'].replace('_', ' ')}, {row['stop']['rounds']}",
        "yes" if row["infrastructure_affected"] else "no",
    ]


def main() -> None:
    saved = json.loads(RESULT.read_text("utf-8"))
    claims = json.loads(CLAIMS.read_text("utf-8"))
    read = json.loads(DOUBTS.read_text("utf-8"))
    frozen = json.loads(FROZEN.read_text("utf-8"))
    runs = [r for r in saved["runs"] if r["scored"]]
    main_runs = [r for r in runs if r["question"] != "R03"]
    out = [
        "# Investigation strategies on R01 and R02",
        "",
        "One trial for each cell, live, `measure` mode, uncommitted code. The hash of `src/`, `prompts/` "
        f"and `config/` was saved at {frozen['written']} (`{frozen['sha256'][:16]}`), before the reference "
        "evidence was opened. All runs below were finished before that.",
        "",
        "The labels in `eval/labels/research.json` were written by Claude from the reference, after it had "
        "read the answers. They are **unreviewed**. The form is filled in by "
        f"`{saved['judge']}`, two or three readings, and code compares it with the labels.",
        "",
        "## Quality",
        "",
    ]
    head = [
        "Question",
        "Strategy",
        "Findings, answer only",
        "Findings, full report",
        "Wrong",
        "Parts, full report",
    ]
    head += [
        "Reference passages used",
        "Competing passages used",
        "Claims supported, judge model",
        "Claims supported, read by Claude",
    ]
    head += ["Citation links", "Judgments used / shown"]
    out += table(head, [quality(r, read["doubts"]) for r in main_runs])
    out += [f"- {kind}: {text}." for kind, text in read["kinds"].items()]
    out += ["", "| Question | Strategy | Finding | Doubt | Why |", "|---|---|---|---|---|"]
    for d in read["doubts"]:
        cells = [d["question"], NAMES[d["strategy"]], d["finding"], " and ".join(d["kinds"]), d["why"]]
        out.append("| " + " | ".join(cells) + " |")
    out += ["", read["same_words_elsewhere"], "", "Scores to check by hand:", ""]
    out += [f"- {text}" for text in read["scoring_to_check_by_hand"]] + [""]
    out += ["## Cost", ""]
    head = ["Question", "Strategy", "Model calls", "Tool calls", "Input tokens", "Output tokens", "Seconds"]
    head += ["Why it stopped, rounds", "Affected by provider errors"]
    out += table(head, [cost(r) for r in main_runs])
    out += ["## Each required finding, full report", ""]
    rows = []
    for r in runs:
        for name, result in r["report"]["items"].items():
            detail = ", ".join(r["report"]["parts"][name])
            rows.append([name, NAMES[r["strategy"]], result, detail, r["answer"]["items"][name]])
    out += table(["Finding", "Strategy", "Full report", "Its parts", "Answer only"], sorted(rows))
    out += ["## Reference passages", ""]
    rows = []
    for r in runs:
        f = r["records"]
        missed = [n for n in f["reference_passages"] if n not in f["used_in_a_finding"]]
        seen = [n for n in missed if n in f["shown"]]
        never = [n for n in missed if n not in seen]
        names = [", ".join(group) or "none" for group in (f["used_in_a_finding"], seen, never)]
        rows.append([r["question"], NAMES[r["strategy"]], *names])
    out += table(["Question", "Strategy", "Used", "Shown to the model, not used", "Never shown"], rows)
    out += ["## Findings that the second look did not fully support", ""]
    doubts = [(r, s) for r in runs for s in r["support"] if s["verdict"] != "supported"]
    out += [
        f"- {r['question']} {NAMES[r['strategy']]} {s['finding']}, {s['verdict']}: {s['statement']} "
        f"**Reason:** {s['reason']}"
        for r, s in doubts
    ] or ["None."]
    out += ["", "## Authorities outside the reference, for your review", ""]
    out.append(
        "These judgments are not in the reference for the question. Credit depends on your source check."
    )
    out.append("")
    rows = []
    for r in runs:
        for s in r["support"]:
            if any(d in s["case_id"] for d in r["records"]["other_authorities"]):
                rows.append([r["question"], NAMES[r["strategy"]], s["case"], s["statement"], s["verdict"]])
    out += (
        table(["Question", "Strategy", "Judgment", "Finding", "Second look"], rows) if rows else ["None.", ""]
    )
    out += ["## The verifier on the reference's sample claims", ""]
    lines = [c for run in claims["runs"] for c in run["claims"]]
    bad = [c for c in lines if c["label"] == "unsupported"]
    good_ = [c for c in lines if c["label"] == "supported"]
    out += [
        f"{len(claims['runs'])} trials of {len(claims['runs'][0]['claims'])} claims. False acceptance "
        f"{share(sum(c['status'] == 'supported' for c in bad), len(bad))}, false rejection "
        f"{share(sum(c['status'] != 'supported' for c in good_), len(good_))}. "
        f"{len(claims['left_out'])} claims are about client records and not about judgments. The verifier "
        "does not read those, so they were not measured.",
        "",
    ]
    OUT.write_text("\n".join(out), "utf-8", newline="\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
