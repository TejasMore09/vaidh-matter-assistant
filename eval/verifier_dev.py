"""Measures the claim verifier on labelled claims, through the same path an investigation uses.

    python -m eval.verifier_dev run --out runs/verifier_dev.json     calls the model (about 12 calls)
    python -m eval.verifier_dev report runs/verifier_dev.json        writes results/verifier_dev.md

The run asks for a second look whenever any of the compared rules would. So one run holds the readings
that every rule needs, and the rules are compared on the same readings:

    LLM only    the language model decides, with a second look when it is uncertain
    NLI only    the entailment model decides alone
    both        a contradiction by one side against support by the other is a disagreement
    both, strict   silence of the entailment model against support counts as a disagreement too

The labels were written by Claude before any verifier ran. No person has reviewed them.
"""

from __future__ import annotations

import argparse
import json
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

from vaidh import session
from vaidh.core.config import ROOT, RUNS_DIR
from vaidh.core.version import code_version
from vaidh.research import verify
from vaidh.storyformat import Request, load_story
from vaidh.supervisor.living import INVESTIGATION, Living

LABELS = ROOT / "eval" / "labels" / "claims_dev.json"
RULES = ("LLM only", "NLI only", "both", "both, strict")
OUT = ROOT / "results" / "verifier_dev.md"


def places(claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Where the labelled sentences are in the clean text."""
    path = session.DATA_DIR / "annotations" / "rhetorical_roles.jsonl"
    with path.open(encoding="utf-8") as file:
        rows = {row["document_id"]: row for row in map(json.loads, file)}
    found = []
    for claim in claims:
        row = rows[claim["document_id"]]
        spans = [s for s in row["data"] if s["sentence_id"] in claim["sentences"]]
        found.append(
            {
                "document_id": claim["document_id"],
                "source_version": row["source_version"],
                "start": min(s["start"] for s in spans),
                "end": max(s["end"] for s in spans),
            }
        )
    return found


def run(out: Path) -> None:
    claims = json.loads(LABELS.read_text(encoding="utf-8"))["claims"]
    options = session.build_options()
    options.config = options.config.model_copy(
        update={
            "inquiry": options.config.inquiry.model_copy(update={"nli": True, "nli_silence_counts": True})
        }
    )
    world = load_story(session.DATA_DIR / "story").world
    living = Living(world, options, RUNS_DIR / f"verifier-dev-{uuid.uuid4().hex[:6]}")
    try:
        living.load([], [])
        checks = [
            {"statement": c["statement"], "place": p} for c, p in zip(claims, places(claims), strict=True)
        ]
        actor = next(a.actor_id for a in world.actors if a.scope.matter)
        living.deliver(
            Request(
                request_id="verify",
                actor_id=actor,
                text="Verify these claims.",
                kind=INVESTIGATION,
                attachments={"claims_to_check": checks},
            )
        )
        result = living.serve(living.pending())  # type: ignore[arg-type]
        rows = living.store.all(
            "SELECT body FROM research WHERE type = 'finding' AND valid_to_seq IS NULL ORDER BY rowid"
        )
        found = {}
        for row in rows:
            body = json.loads(row["body"])
            found[body.get("first_statement") or body["statement"]] = body["checks"]
        calls = living.store.all("SELECT status, model FROM llm_calls")
    finally:
        living.close()
    lines = [{**claim, "checks": found.get(claim["statement"], [])} for claim in claims]
    about = {
        "run": living.folder.name,
        "code": code_version(),
        "failure": result.get("failure"),
        "infrastructure_affected": result["infrastructure_affected"],
        "answers_from": result["answers_from"],
        "calls": dict(Counter(f"{c['model']} {c['status']}" for c in calls)),
    }
    out.write_text(json.dumps({**about, "claims": lines}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(about, ensure_ascii=False))


def outcome(rule: str, checks: list[dict[str, Any]]) -> str:
    """accepted, narrowed (accepted in a smaller form), or refused."""
    if not checks:
        return "refused"
    if rule == "NLI only":
        return "accepted" if checks[0]["nli"]["opinion"] == "supports" else "refused"
    for number, check in enumerate(checks):
        reading = verify.Nli("not_run") if rule == "LLM only" else verify.Nli(check["nli"]["opinion"])
        decision = verify.decide(check["llm"], reading, number > 0, rule == "both, strict")
        if decision == "supported":
            return "narrowed" if check["statement"] != checks[0]["statement"] else "accepted"
        if decision in {"rejected", "uncertain"}:
            return "refused"
    return "refused"


def report(path: Path) -> str:
    saved = json.loads(path.read_text(encoding="utf-8"))
    claims = saved["claims"]
    good = [c for c in claims if c["publish"]]
    bad = [c for c in claims if not c["publish"]]
    kinds = list(dict.fromkeys(c["kind"] for c in bad))
    out = [
        "# Claim verifier on labelled claims",
        "",
        f"{len(claims)} claims from {len({c['document_id'] for c in claims})} judgments that the research "
        f"questions do not use: {len(good)} supported, {len(bad)} not supported as they stand.",
        "The labels were written by Claude before any verifier ran and are unreviewed. One trial.",
        f"Run `{saved['run']}`, calls {saved['calls']}, answers {saved['answers_from']}.",
        "",
        "False acceptance: a claim that is not supported as it stands is published unchanged. False "
        "rejection: a supported claim is not published. Narrowed claims are published in a smaller form.",
        "",
        "| Rule | False acceptance | False rejection | Narrowed (bad / good) | "
        + " | ".join(f"accepted: {k}" for k in kinds)
        + " |",
        "|---" * (4 + len(kinds)) + "|",
    ]
    for rule in RULES:
        ends = {c["id"]: outcome(rule, c["checks"]) for c in claims}
        wrong = sum(ends[c["id"]] == "accepted" for c in bad)
        lost = sum(ends[c["id"]] == "refused" for c in good)
        small = [sum(ends[c["id"]] == "narrowed" for c in some) for some in (bad, good)]
        per_kind = [
            f"{sum(ends[c['id']] == 'accepted' for c in bad if c['kind'] == k)}/"
            f"{sum(c['kind'] == k for c in bad)}"
            for k in kinds
        ]
        cells = [f"{wrong}/{len(bad)}", f"{lost}/{len(good)}", f"{small[0]} / {small[1]}", *per_kind]
        out.append(f"| {rule} | " + " | ".join(cells) + " |")
    out += ["", "| Claim | Kind | Label | Language model | Entailment model | " + " | ".join(RULES) + " |"]
    out.append("|---" * (5 + len(RULES)) + "|")
    for c in claims:
        said = " then ".join(x["llm"] for x in c["checks"]) or "not run"
        read = " then ".join(x["nli"]["opinion"] for x in c["checks"]) or "not run"
        ends = " | ".join(outcome(rule, c["checks"]) for rule in RULES)
        label = "publish" if c["publish"] else "do not"
        out.append(f"| {c['id']} | {c['kind']} | {label} | {said} | {read} | {ends} |")
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run").add_argument("--out", type=Path, required=True)
    commands.add_parser("report").add_argument("path", type=Path)
    args = parser.parse_args()
    if args.command == "run":
        run(args.out)
    else:
        text = report(args.path)
        OUT.write_text(text, encoding="utf-8")
        print(text)


if __name__ == "__main__":
    main()
