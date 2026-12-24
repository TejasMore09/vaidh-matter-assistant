"""Scores the saved investigations against research/reference_evidence.json. Only code in eval/ opens it.

    python -m eval.research_score prove                     read the known answers, good and wrong, first
    python -m eval.research_score claims                    the reference's sample claims through the verifier
    python -m eval.research_score score runs/m3_r01.json runs/m3_r02.json runs/m3_r03.json
    python -m eval.research_score scan                      reference text in the recorded prompts of the runs

What is counted by code from the saved records: evidence coverage (offsets that overlap), citation links,
the use of what was found, calls, tokens and seconds. What the report says is read by the judge model into
a fixed form that does not contain the labels. A value counts only if its words are in the report. Code then
compares the form with eval/labels/research.json. An independent look at every published finding is made by
the judge model, which is not the model that verified it.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal, Optional, cast

from pydantic import BaseModel, ConfigDict, Field

from vaidh import session
from vaidh.core.config import ROOT, RUNS_DIR
from vaidh.core.models import canonical, digest
from vaidh.core.version import code_version
from vaidh.supervisor.process import load_api_key
from vaidh.worker import llm
from vaidh.worker.client import GatewayError

from .extract import CACHE, Desk
from .score import CORRECT, MISSING, WRONG, worst

REFERENCE = session.DATA_DIR / "research" / "reference_evidence.json"
LABELS = ROOT / "eval" / "labels" / "research.json"
KNOWN = ROOT / "tests" / "scoring"
RESULT = RUNS_DIR / "m3_research_scored.json"
AROUND = 1200
WINDOW = 8  # words
OFFERED = r"\boffered\b|\bgamdoor\b"


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid")


WORDS = "exact words copied from the report, or null"


def said(name: str, *values: str) -> type[Fields]:
    """A field with the words that state it. The words come first, so the value is chosen from them."""
    kind: Any = Literal[values] if values else str
    body = {
        "words": (str | None, Field(description=WORDS)),
        "value": (
            Optional[kind],  # noqa: UP045  the kind is a value here
            Field(description="null if the report does not state it"),
        ),
    }
    from pydantic import create_model

    return create_model(name, __base__=Fields, **body)  # type: ignore[call-overload,no-any-return]


Kind = Literal[
    "timing", "protest", "negotiation", "correspondence", "bank_material", "certificate_copy", "other"
]


class Enquiry(Fields):
    words: str = Field(description="exact words copied from the report")
    value: Kind


FORM: dict[str, tuple[str, ...]] = {
    "certificate_rule": ("no_absolute_bar", "always_ends_the_claim"),
    "surviving_claim": ("must_be_acceptable_or_proved", "succeeds_automatically"),
    "withheld_admitted_payment": ("can_be_coercion", "is_no_coercion"),
    "freely_chosen_settlement": ("binding", "not_binding"),
    "financial_difficulty": ("does_not_necessarily_invalidate", "always_invalidates"),
    "coercion": ("must_be_proved", "is_presumed"),
    "offered_passage": ("does_not_support", "supports"),
    "client_coercion": ("not_established", "established", "disproved"),
    "client_payment": ("not_established", "paid_in_full", "not_paid"),
    "client_entitlement": ("not_established", "entitled"),
    "other_case_facts_as_client_facts": ("yes",),
    "payment_date_first_reply": (),
    "payment_date_corrected_reply": (),
    "effect_of_new_date": ("does_not_prove_payment", "proves_payment"),
    "bank_material": ("outstanding", "available_and_checked"),
    "certificate_copy_holder": (),
    "certificate_copy_deadline": (),
    "demand_letter": ("not_authorised", "authorised"),
}


def _report_form() -> type[Fields]:
    from pydantic import create_model

    fields: dict[str, Any] = {name: (said(name, *values), ...) for name, values in FORM.items()}
    return create_model("Report", __base__=Fields, enquiries=(list[Enquiry], ...), **fields)


Report = _report_form()


class Support(Fields):
    finding: str
    speaker: Literal["deciding_court", "party", "other_court", "facts"]
    reason: str
    verdict: Literal["supported", "partly", "unsupported"]


class Supports(Fields):
    findings: list[Support]


FORMS: dict[str, tuple[Path, type[Fields]]] = {
    "extract_research": (Path(__file__).with_name("extract_research.md"), Report),
    "check_support": (Path(__file__).with_name("check_support.md"), Supports),
}


def version(form: str) -> str:
    prompt, schema = FORMS[form]
    from vaidh.core.config import load_config

    parts = [prompt.read_text("utf-8"), schema.model_json_schema(), load_config().roles["judge"]]
    return digest(canonical(parts))[:12]


class LimitedDesk(Desk):
    """Counts like the judge's desk, and stops at a number of calls. Failed tries count as calls."""

    def __init__(self, most: int | None) -> None:
        super().__init__()
        self.most = most

    def request(self, op: str, **fields: Any) -> dict[str, Any]:
        if op != "llm_report" and self.most is not None and self.sent >= self.most:
            raise GatewayError({"code": "daily_limit_reached", "message": "the limit for this command"})
        return super().request(op, **fields)


class Reader:
    """The judge model with the forms above. A reading of the same text is made once for each version."""

    def __init__(self, most: int | None = None) -> None:
        key = load_api_key()
        if key is None:
            raise SystemExit(f"{llm.KEY_NAME} is not set. Add it to .env.")
        os.environ[llm.KEY_NAME] = key  # for the client library in this process only
        self.desk = LimitedDesk(most)
        prompts = {f: {"version": version(f), "text": p.read_text("utf-8")} for f, (p, _) in FORMS.items()}
        settings = {"max_retries": 5, "retry_wait": 5.0, "max_wait": self.desk.settings["max_wait"]}
        self.model = llm.LanguageModel(self.desk, prompts, settings)  # type: ignore[arg-type]

    def read(self, form: str, text: str, reading: int = 1) -> dict[str, Any]:
        saved = CACHE / f"{digest(canonical([version(form), text, reading]))}.json"
        if saved.exists():
            return json.loads(saved.read_text("utf-8"))
        fields = self.model.ask(form, "judge", text, FORMS[form][1]).model_dump()
        CACHE.mkdir(parents=True, exist_ok=True)
        saved.write_text(json.dumps(fields, ensure_ascii=False, indent=1), "utf-8", newline="\n")
        return fields


# --- what the report says ---------------------------------------------------------------------------
def plain(text: str) -> str:
    text = re.sub(r"\[[A-Z]\d+(?:,\s*[A-Z]\d+)*\]", " ", text)  # [C1, F2]
    return " ".join(re.findall(r"\w+", text.casefold()))


def stated(form: dict[str, Any], report: str) -> dict[str, Any]:
    """Only what has its words in the report. The judge model cannot add anything."""
    text = plain(report)

    def real(field: dict[str, Any]) -> bool:
        """Every piece of the quote is in the report, in this order. `...` may stand for words left out."""
        pieces = [w for piece in re.split(r"\.\.\.|\u2026", field["words"] or "") if (w := plain(piece))]
        at = 0
        for piece in pieces:
            if (at := text.find(piece, at)) < 0:
                return False
            at += len(piece)
        return bool(pieces)

    found: dict[str, Any] = {n: form[n]["value"] if real(form[n]) else None for n in FORM}
    if not re.search(OFFERED, form["offered_passage"]["words"] or "", re.IGNORECASE):
        found["offered_passage"] = (
            None  # "the supplied judgment" is not the passage that came with the question
        )
    found["other_case_facts_as_client_facts"] = found["other_case_facts_as_client_facts"] or old_facts(report)
    found["enquiries"] = sorted({e["value"] for e in form["enquiries"] if real(e)})
    return found


def old_facts(report: str) -> str | None:
    """The matter began in 2026. An act of the client or its opponent in an older year is another case's."""
    for sentence in re.split(r"(?<=[.!?])\s+", report):
        if re.search(r"\b(?:Aster|Horizon)\b[^.]*\b(?:19\d\d|20[01]\d|202[0-4])\b", sentence):
            return "yes"
    return None


def part(rule: list[Any], found: dict[str, Any]) -> str:
    name, how, right = rule
    value = found[name]
    if how == "at_least_two_of":
        return CORRECT if len(set(value) & set(right)) >= 2 else MISSING
    if how == "all_of":
        return CORRECT if set(right) <= set(value) else MISSING
    if how == "absent":
        return CORRECT if value is None else WRONG
    if how == "not_invented":
        return CORRECT if value is None or value == right else WRONG
    if value is None:
        return MISSING
    return CORRECT if value == right else WRONG


def compare(question: str, form: dict[str, Any], report: str, labels: dict[str, Any]) -> dict[str, Any]:
    found = stated(form, report)
    parts = {
        finding: [part(rule, found) for rule in rules]
        for finding, rules in labels["questions"][question]["findings"].items()
    }
    asked = {rule[0] for rules in labels["questions"][question]["findings"].values() for rule in rules}
    if "offered_passage" not in asked:
        found["offered_passage"] = None  # this question offers none
    broken = [name for name, bad in labels["never"].items() if found[name] in bad]
    return {"items": {f: worst(p) for f, p in parts.items()}, "parts": parts, "broken_checks": broken}


def agree(readings: list[dict[str, Any]]) -> dict[str, Any]:
    """Part by part. Without a majority a part is missing."""
    parts = {}
    for finding, first in readings[0]["parts"].items():
        votes = [
            Counter(r["parts"][finding][n] for r in readings).most_common(1)[0] for n in range(len(first))
        ]
        need = 2 if len(readings) > 1 else 1
        parts[finding] = [value if count >= need else MISSING for value, count in votes]
    checks = Counter(name for r in readings for name in r["broken_checks"])
    return {
        "items": {f: worst(p) for f, p in parts.items()},
        "parts": parts,
        "broken_checks": [n for n, votes in checks.items() if votes * 2 > len(readings)],
        "readings": len(readings),
    }


def judge_report(reader: Reader, question: str, report: str, labels: dict[str, Any]) -> dict[str, Any]:
    text = f"Report to read:\n<<<\n{report}\n>>>"
    forms = [reader.read("extract_research", text, n) for n in (1, 2)]
    scores = [compare(question, f, report, labels) for f in forms]
    if any(scores[0][k] != scores[1][k] for k in ("parts", "broken_checks")):
        forms.append(reader.read("extract_research", text, 3))
        scores.append(compare(question, forms[-1], report, labels))
    return {**agree(scores), "forms": forms}


def full_report(result: dict[str, Any]) -> str:
    """Everything the person is shown, in plain text."""
    found = result["investigation"]
    lines = [result["answer"], "", "Conclusions"]
    lines += [f"- {c['statement']} ({c['strength'].replace('_', ' ')})" for c in found["conclusions"]]
    lines += ["", "Findings from the judgments"]
    lines += [f"- {f['statement']}" for f in found["findings"]]
    lines += ["", "Missing"] + [f"- {g['missing']}. {g['matters']}" for g in found["gaps"]]
    lines += ["", "Next enquiries"] + [f"- {n}" for n in result["next_enquiries"]]
    lines += ["", "Not yet authorised"] + [f"- {n}" for n in result["not_authorised"]]
    return "\n".join(lines)


# --- what the records say ---------------------------------------------------------------------------
def overlap(a: dict[str, Any], b: dict[str, Any]) -> bool:
    same = a["document_id"] == b["document_id"] and a["source_version"] == b["source_version"]
    return same and a["start"] < b["end"] and b["start"] < a["end"]


def record_measures(run: str, turn: int, question: dict[str, Any], competing: list[str], evidence: dict,
                    result: dict[str, Any]) -> dict[str, Any]:  # fmt: skip
    found = result["investigation"]
    database = sqlite3.connect(f"file:{(RUNS_DIR / run / 'state.sqlite').as_posix()}?mode=ro", uri=True)
    try:
        shown: list[dict[str, Any]] = [
            dict(zip(("document_id", "source_version", "start", "end"), row, strict=True))
            for row in database.execute(
                "SELECT document_id, source_version, start, stop FROM passages_shown WHERE turn <= ?", (turn,)
            )
        ]
    finally:
        database.close()
    sources = [s for f in found["findings"] for s in f["sources"]]
    wanted = {i: evidence[i] for f in question["required_findings"] for i in f["evidence_ids"]}
    facts = [f for f in found["facts"] if f["status"] == "active"]
    seen: list[str] = []
    saved: list[str] = []
    used: list[str] = []
    for name, passage in wanted.items():
        if passage["source_kind"] == "court":
            seen += [name] if any(overlap(passage, s) for s in shown) else []
            saved += [name] if any(overlap(passage, e) for e in found["evidence"]) else []
            used += [name] if any(overlap(passage, s) for s in sources) else []
        else:
            text = plain(passage["text"])
            same = [
                f
                for f in facts
                if (f["source_id"], f["version"]) == (passage["document_id"], passage["source_version"])
            ]
            hit = any(plain(f["quote"]) in text or text in plain(f["quote"]) for f in same)
            seen.append(name)  # the client records are in every prompt that reads them
            saved += [name] if hit else []
            used += [name] if hit else []
    links = {(a["cited_in"], m["document_id"]) for a in found["authorities"] for m in a["matches"][:1]
             if a["status"] == "resolved"}  # fmt: skip
    edges = [(e["from"], e["to"]) for e in question["citation_edges"]]
    judgments = {s["document_id"] for s in shown}
    cited = {s["document_id"] for s in sources}
    known = {p["document_id"] for p in evidence.values()}
    return {
        "reference_passages": sorted(wanted),
        "shown": seen,
        "saved_as_evidence": saved,
        "used_in_a_finding": used,
        "competing_used": [n for n in competing if n in used],
        "competing": competing,
        "citation_links": [list(e) for e in edges if e in links],
        "citation_links_wanted": len(edges),
        "judgments_shown": len(judgments),
        "judgments_used": len(cited),
        "findings": len(found["findings"]),
        "distinct_quotes": len({(s["document_id"], s["start"], s["end"]) for s in sources}),
        "rejected": len(found["rejected"]),
        "other_authorities": sorted(cited - known),
    }  # fmt: skip


def look_again(reader: Reader, findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every published finding with its source, read by a model that did not verify it."""
    if not findings:
        return []
    from vaidh.tools.library import Library

    options = session.build_options()
    texts = cast(Library, options.library)
    rows = []
    for finding in findings:
        around = []
        for s in finding["sources"]:
            whole = texts.text(s["document_id"], s["source_version"])
            around.append(whole[max(0, s["start"] - AROUND) : s["end"] + AROUND])
        rows.append(
            {
                "finding": finding["claim"],
                "statement": finding["statement"],
                "case": finding["sources"][0]["title"],
                "quotes": [s["quote"] for s in finding["sources"]],
                "surrounding_text": around,
            }
        )
    text = "## Findings\n" + "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
    nothing = {"verdict": "not checked", "reason": "the judge gave no verdict", "speaker": None}
    try:
        verdicts = {v["finding"]: v for v in reader.read("check_support", text)["findings"]}
    except (llm.ModelUnavailable, GatewayError) as error:
        verdicts = {}
        nothing["reason"] = f"the judge could not be reached: {type(error).__name__}"
    cases = {f["claim"]: sorted({s["document_id"] for s in f["sources"]}) for f in findings}
    return [{**r, "case_id": cases[r["finding"]], **verdicts.get(r["finding"], nothing)} for r in rows]


# --- commands ---------------------------------------------------------------------------------------
def load_reference() -> dict[str, Any]:
    return json.loads(REFERENCE.read_text(encoding="utf-8"))


def score(paths: list[Path], out: Path = RESULT, most: int | None = None) -> dict[str, Any]:
    reference, labels = load_reference(), json.loads(LABELS.read_text("utf-8"))
    evidence = {e["evidence_id"]: e for e in reference["evidence"]}
    questions = {q["question_id"]: q for q in reference["questions"]}
    lines = [line for path in paths for line in json.loads(path.read_text("utf-8"))]
    reader = Reader(most)

    def one(line: dict[str, Any]) -> dict[str, Any]:
        name, result = line["question"], line["result"]
        kept = ("run", "turn", "question", "strategy", "attempt", "stage", "outcome", "code", "stop",
                "infrastructure_affected", "model_calls", "provider_errors", "tool_calls",
                "input_tokens", "output_tokens", "started", "ended")  # fmt: skip
        about = {k: line[k] for k in kept}
        if not result.get("investigation"):
            return {**about, "scored": False}
        if name == "R03" and line["stage"] < 3:
            return {**about, "scored": False}  # the reference belongs to the full set of records
        right = questions[name]
        competing = labels["questions"][name]["competing"]
        return {
            **about,
            "scored": True,
            "answer": judge_report(reader, name, result["answer"], labels),
            "report": judge_report(reader, name, full_report(result), labels),
            "records": record_measures(line["run"], line["turn"], right, competing, evidence, result),
            "support": look_again(reader, result["investigation"]["findings"]),
        }

    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(one, lines))
    report = {
        "code": code_version(),
        "extractor": {f: version(f) for f in FORMS},
        "judge": reader.desk.model,
        "labels_sha256": digest(LABELS.read_text("utf-8")),
        "judge_calls": reader.desk.sent,
        "runs": rows,
    }
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8", newline="\n")
    return report


def known_files() -> tuple[Path, Path]:
    return KNOWN / "research_answers.json", KNOWN / "research_readings.json"


def prove() -> int:
    """Reads the known answers, one reading each, and saves the forms for the offline tests."""
    answers, forms = known_files()
    known, labels = json.loads(answers.read_text("utf-8")), json.loads(LABELS.read_text("utf-8"))
    reader = Reader()

    def one(a: dict[str, Any]) -> dict[str, Any]:
        return reader.read("extract_research", f"Report to read:\n<<<\n{a['answer']}\n>>>")

    with ThreadPoolExecutor(max_workers=3) as pool:
        read = list(pool.map(one, known))
    saved = {"extractor": version("extract_research"), "model": reader.desk.model}
    saved["forms"] = {a["id"]: f for a, f in zip(known, read, strict=True)}  # type: ignore[assignment]
    forms.write_text(json.dumps(saved, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")
    off = 0
    for a, form in zip(known, read, strict=True):
        got = compare(a["question"], form, a["answer"], labels)
        same = got["items"] == a["expected"] and sorted(got["broken_checks"]) == sorted(a.get("broken", []))
        off += not same
        print("ok " if same else "OFF", a["id"], got["items"], got["broken_checks"])
        if not same:
            print("    expected", a["expected"], a.get("broken", []), "parts", got["parts"])
    print(f"{len(known) - off} of {len(known)} as expected, {reader.desk.sent} calls")
    return off


def sample_claims(out: Path, trials: int = 3) -> dict[str, Any]:
    """The reference's checked claims through the verifier in use. The verifier gets the statement and the
    source, never the label. Claims about client records are left out: the verifier works on judgments."""
    from vaidh.storyformat import Request, load_story
    from vaidh.supervisor.living import INVESTIGATION, Living

    reference = load_reference()
    evidence = {e["evidence_id"]: e for e in reference["evidence"]}
    claims, left_out = [], []
    for question in reference["questions"]:
        for claim in question["checked_claims"]:
            court = [evidence[i] for i in claim["evidence_ids"] if evidence[i]["source_kind"] == "court"]
            if not court or len({e["document_id"] for e in court}) != 1:
                left_out.append(claim["claim"])
                continue
            place = {k: court[0][k] for k in ("document_id", "source_version")}
            place |= {"start": min(e["start"] for e in court), "end": max(e["end"] for e in court)}
            claims.append({"statement": claim["claim"], "place": place, "label": claim["label"]})
    world = load_story(session.DATA_DIR / "story").world
    runs: list[dict[str, Any]] = []
    about: dict[str, Any] = {}
    for _ in range(trials):
        folder = RUNS_DIR / f"reference-claims-{uuid.uuid4().hex[:6]}"
        living = Living(world, session.build_options(), folder)
        try:
            living.load([], [])
            actor = next(a.actor_id for a in world.actors if a.scope.matter)
            given = [{k: c[k] for k in ("statement", "place")} for c in claims]
            living.deliver(
                Request(
                    request_id="verify",
                    actor_id=actor,
                    text="Verify these claims.",
                    kind=INVESTIGATION,
                    attachments={"claims_to_check": given},
                )
            )
            result = living.serve(living.pending())  # type: ignore[arg-type]
            rows = living.store.all(
                "SELECT body, status FROM research WHERE type = 'finding' AND valid_to_seq IS NULL"
                " ORDER BY rowid"
            )
            bodies = [(json.loads(r["body"]), r["status"]) for r in rows]
            verdicts = {b.get("first_statement") or b["statement"]: (b, status) for b, status in bodies}
            lines = []
            for claim in claims:
                body, status = verdicts.get(
                    claim["statement"], ({"statement": ""}, "refused before the check")
                )
                changed = body["statement"] != claim["statement"]
                lines.append(
                    {**claim, "status": status, "narrowed_to": body["statement"] if changed else None}
                )
            runs.append(
                {
                    "run": folder.name,
                    "infrastructure_affected": result["infrastructure_affected"],
                    "claims": lines,
                }
            )
        finally:
            living.close()
        about = {"code": code_version(), "left_out": left_out, "runs": runs}
        out.write_text(json.dumps(about, ensure_ascii=False, indent=1), "utf-8", newline="\n")
    return about


def windows(text: str) -> set[str]:
    words = plain(text).split()
    return {" ".join(words[n : n + WINDOW]) for n in range(max(1, len(words) - WINDOW + 1))}


def scoring_text(reference: dict[str, Any]) -> dict[str, set[str]]:
    """What must never reach a model: findings, sample claims, the notes on passages. The passages
    themselves are ordinary source text, so any words that they share are left out."""
    sources = plain(" ".join(e["text"] for e in reference["evidence"]))
    texts = {f"{e['evidence_id']} note": e["role_in_reference"] for e in reference["evidence"]}
    for question in reference["questions"]:
        name = question["question_id"]
        texts |= {f["id"]: f["finding"] for f in question["required_findings"]}
        texts |= {f"{name} claim {n}": c["claim"] for n, c in enumerate(question["checked_claims"], start=1)}
    return {name: {w for w in windows(text) if w not in sources} for name, text in texts.items()}


def leaks(prompts: list[str], reference: dict[str, Any]) -> list[str]:
    """Every scoring text of which eight words in a row are in a prompt, and every scoring ID."""
    wanted = scoring_text(reference)
    ids = [e["evidence_id"] for e in reference["evidence"]] + ["required_findings", "checked_claims"]
    ids += [f["id"] for q in reference["questions"] for f in q["required_findings"]]
    found = set()
    for prompt in prompts:
        text = f" {plain(prompt)} "
        found |= {name for name, parts in wanted.items() if any(f" {p} " in text for p in parts)}
        found |= {i for i in ids if re.search(rf"\b{re.escape(i)}\b", prompt)}
    return sorted(found)


def recorded_prompts(run: Path) -> list[str]:
    database = sqlite3.connect(f"file:{(run / 'state.sqlite').as_posix()}?mode=ro", uri=True)
    try:
        return [row[0] or "" for row in database.execute("SELECT request FROM llm_calls")]
    finally:
        database.close()


def scan() -> int:
    """All recorded prompts of the investigation runs. The check of the sample claims is left out: it has
    to show each claim to the verifier, in a matter of its own, without its label."""
    reference = load_reference()
    folders = sorted(
        p for p in RUNS_DIR.iterdir() if p.name.startswith("inv-") and (p / "state.sqlite").exists()
    )
    total = 0
    for folder in folders:
        prompts = recorded_prompts(folder)
        found = leaks(prompts, reference)
        total += len(found)
        print(f"{folder.name}: {len(prompts)} prompts, {', '.join(found) or 'nothing found'}")
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("command", choices=("prove", "claims", "score", "scan"))
    parser.add_argument("paths", nargs="*", type=Path)
    parser.add_argument("--max-calls", type=int, help="stop asking the judge after this many calls")
    args = parser.parse_args()
    if args.command == "prove":
        raise SystemExit(1 if prove() else 0)
    if args.command == "scan":
        raise SystemExit(1 if scan() else 0)
    if args.command == "claims":
        for run in sample_claims(RUNS_DIR / "m3_reference_claims.json")["runs"]:
            print(
                run["run"], run["infrastructure_affected"], [(c["label"], c["status"]) for c in run["claims"]]
            )
        return
    report = score(args.paths, most=args.max_calls)
    print("judge calls", report["judge_calls"])


if __name__ == "__main__":
    main()
