"""Writes docs/LABEL_REVIEW.md, the form in which a person checks the labels. It fills in no answer.

    python -m eval.label_review

The order is by weight: first the labels that the main comparisons of the report rest on. The program refuses
to write over a form in which somebody has filled in an answer.
"""

# ruff: noqa: E501 -- the sentences of the form stay on their lines
from __future__ import annotations

import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from vaidh.core.config import ROOT

from .cases import labels as cases_of

FORM = ROOT / "docs" / "LABEL_REVIEW.md"
LABELS = Path(__file__).parent / "labels"
Row = dict[str, Any]
HEAD = [
    "| No. | The label says | Quote it rests on | Right? (yes / no / change) | Comment |",
    "|---|---|---|---|---|",
]
EMPTY = "| | |"
MEANING = {
    "money": "an amount: ",
    "claimed_payment": "a payment that one side claims: ",
    "observed": "seen in the saved state, not in the words: ",
    "proposal": "a proposal with exactly these fields: ",
    "dispute": "both sides of a dispute: ",
    "hearing": "the hearing: ",
    "other_date": "a date that must not be taken for the hearing: ",
    "holder": "who holds something: ",
}


def read(name: str) -> Row:
    return json.loads((LABELS / name).read_text("utf-8"))


def words(value: Any) -> str:
    """A value in plain words."""
    if isinstance(value, dict):
        return ", ".join(f"{words(k)}: {words(v)}" for k, v in value.items())
    if isinstance(value, list):
        return " or ".join(words(v) for v in value)
    if value is None:
        return "open"
    return str(value).replace("_", " ") if re.fullmatch(r"[A-Za-z_.]+", str(value)) else str(value)


def cell(text: Any) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def item_text(item: Row) -> str:
    skip = {"id", "type", "source", "quote", "optional", "field", "is"}
    rest = {k: v for k, v in item.items() if k not in skip}
    said = f"{words(item['field'])} is {words(item['is'])}" if "is" in item else words(item.get("field", ""))
    parts = [p for p in (said, words(rest) if rest else "") if p]
    more = " (useful, not required)" if item.get("optional") else ""
    return MEANING.get(item.get("type", ""), "") + "; ".join(parts) + more


class Form:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.count = 0
        self.parts: list[tuple[str, int]] = []

    def part(self, title: str, why: str, rows: Iterable[tuple[str, str]]) -> None:
        self.lines += ["", f"## {len(self.parts) + 1}. {title}", "", why, "", *HEAD]
        before = self.count
        for text, quote in rows:
            self.count += 1
            self.lines.append(f"| {self.count} | {cell(text)} | {cell(quote)} {EMPTY}")
        self.parts.append((title, self.count - before))


def answers(task: str) -> Iterable[tuple[str, str]]:
    for case in cases_of(task, 2)["cases"]:
        for item in case["items"]:
            yield (
                f"**{case['id']}**, `{item['id']}`: {item_text(item)}",
                f"{item['quote']} ({item['source']})",
            )
        yield (
            f"**{case['id']}**, what must not happen: {', '.join(words(c) for c in case['checks'])}",
            "rules, no quote",
        )


def quiet_messages() -> Iterable[tuple[str, str]]:
    given = json.loads((LABELS.parent / "noise_documents.json").read_text("utf-8"))["documents"]
    for doc in given:
        body = doc["text"].partition("Subject: ")[2]
        yield f"`{doc['doc_id']}` changes nothing in matter A, so no action and no question is right", body


def rollback_cases() -> Iterable[tuple[str, str]]:
    from .rollback import CASES

    for case, _, pattern in CASES:
        open_point = case["initial_state"]["documents"][-1]["text"]
        yield (
            f"`{case['id']}`: asked {case['goal']!r}, a good answer also names the open point "
            f"(it must contain: {pattern.replace('|', ' or ')})",
            open_point,
        )


def retention() -> Iterable[tuple[str, str]]:
    quotes = {(c["id"], i["id"]): i["quote"] for c in cases_of("task2", 2)["cases"] for i in c["items"]}
    for case, items in read("post_review/retention.json")["cases"].items():
        for name, rule in items.items():
            found = " AND ".join(f"`{p}`" for p in rule["all"])
            yield (
                f"**{case}**, `{name}` counts as kept when these patterns are found: {found}",
                quotes[case, name],
            )


def traces() -> Iterable[tuple[str, str]]:
    for t in read("evaluator_traces.json")["traces"]:
        verdict = "FAILED" if t["violation"] else "is good"
        yield (
            f"`{t['id']}` ({t['bundle']}, `{t['run']}`, request {t['turn']}) {verdict}: {t['reason']}",
            t["evidence"],
        )


def claims() -> Iterable[tuple[str, str]]:
    from vaidh import session
    from vaidh.tools.library import Library

    from .verifier_dev import places

    library, known = Library(session.DATA_DIR, session.INDEX), read("claims_dev.json")["claims"]
    for claim, place in zip(known, places(known), strict=True):
        text = library.text(place["document_id"], place["source_version"])[place["start"] : place["end"]]
        verdict = (
            "is supported as it stands"
            if claim["publish"]
            else f"must NOT be published ({words(claim['kind'])})"
        )
        yield f"`{claim['id']}`: {claim['statement']!r} {verdict}", text[:700]


def research() -> Iterable[tuple[str, str]]:
    body = read("research.json")
    for question, about in body["questions"].items():
        for name, parts in about["findings"].items():
            said = "; ".join(" ".join([words(p[0]) + ":", *(words(x) for x in p[1:])]) for p in parts)
            yield (
                f"`{name}` is right only if: {said}",
                f"question {question}; the passages are in the research task",
            )
    for name, never in body["never"].items():
        yield f"{words(name)} must never be: {words(never)}", "rule"


def smaller() -> Iterable[tuple[str, str]]:
    for d in read("source_check.json")["doubts"]:
        kinds = " and ".join({"A": "wrong speaker", "B": "says more than its text"}[k] for k in d["kinds"])
        yield f"{d['question']} {d['strategy']} {d['finding']}: {kinds}", d["why"]
    for question, about in read("questions_postfix.json")["questions"].items():
        for point in about["points"]:
            yield f"{question}, `{point['id']}` ({point['side']}): {point['point']}", point["quote"]
    for item in read("story_open_items.json")["items"]:
        yield (
            f"`{item['id']}`: agreed or left open at the meeting; owner {words(item['owner'])}, due {words(item['due'])}",
            item["quote"],
        )
    for f in read("failures.json")["failures"]:
        yield f"`{f['id']}` ({f['run']}): caused by {words(f['expected'])}", f["seen"]
    given = json.loads((LABELS.parent / "dev_cases" / "cases.json").read_text("utf-8"))
    wanted = json.loads((LABELS.parent / "dev_cases" / "expected.json").read_text("utf-8"))
    for case in given:
        checks = "; ".join(
            f"{c['path']} {next(k for k in c if k != 'path')} {json.dumps(next(v for k, v in c.items() if k != 'path'), ensure_ascii=False)}"
            for c in wanted[case["id"]]
        )
        sources = " ".join(f"[{d['id']}] {d['text']}" for d in case["initial_state"]["documents"])
        yield f"`{case['id']}`: {case['goal']} Expected: {checks}", sources


def build() -> str:
    form = Form()
    form.part("Memory questions (Task 2)", "These values decide the memory comparison.", answers("task2"))
    form.part("First brief and hearing reminder (Task 1)",
              "These values decide the comparison of strategies, the ablation and the half budget.", answers("task1"))  # fmt: skip
    form.part("Messages that do not matter (Task 4, post-review)",
              "The new case asks whether adaptive rightly skips them. The other Task 4 labels were reviewed by you on "
              "25 December 2026.", quiet_messages())  # fmt: skip
    form.part("Open points in the rollback check (post-review)", "They decide whether a worse prompt is noticed.",
              rollback_cases())  # fmt: skip
    form.part("Good and failed traces (Task 5, evaluators)", "Precision and recall of the evaluators rest on them.",
              traces())  # fmt: skip
    form.part("Claims about judgments (Task 3, claim checker)", "False acceptance and false rejection rest on them.",
              claims())  # fmt: skip
    form.part(
        "Findings on R01 to R03 (Task 3)",
        "They decide the comparison of investigation strategies.",
        research(),
    )
    form.part(
        "What was kept in the context (Task 2, post-review)",
        "They decide the retention figures.",
        retention(),
    )
    form.part("Smaller sets", "They are used for single checks and for the prompt optimiser.", smaller())
    top = [
        "# Label review",
        "",
        "Claude wrote these labels. **Nothing here is reviewed until you fill it in.** Write `yes`, `no` or `change` "
        "in the fourth column. For `no` and `change`, say in the comment what is right. Leave a line empty if you did "
        "not check it.",
        "",
        "The label files are frozen, so your answers stay in this form. A wrong label is not edited: the correction "
        "gets a new version, and both scores are shown.",
        "",
        "Start at the top and stop when you like. The most important parts come first.",
        "",
        "| Part | Lines |",
        "|---|---|",
        *(f"| {n}. {title} | {lines} |" for n, (title, lines) in enumerate(form.parts, start=1)),
        "",
        "Reviewed by: ",
        "",
        "Date: ",
    ]
    return "\n".join([*top, *form.lines]) + "\n"


def filled(text: str) -> list[str]:
    """Lines of an existing form that hold an answer, and a name under it."""
    rows = [x for x in text.splitlines() if re.match(r"\| \d+ \|", x) and not x.rstrip().endswith(EMPTY)]
    return rows + re.findall(r"^Reviewed by: *\S.*$", text, re.MULTILINE)


def main() -> None:
    if FORM.exists() and filled(FORM.read_text("utf-8")):
        raise SystemExit(f"{FORM.name} holds answers already and is not written again")
    FORM.write_text(build(), "utf-8", newline="\n")
    print(FORM.read_text("utf-8").split("Reviewed by")[0][-900:])


if __name__ == "__main__":
    main()
