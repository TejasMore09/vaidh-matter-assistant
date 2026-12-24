"""Checks the verifier again on the findings that were published in the first runs on R01 and R02.

    python -m eval.speaker_dev run --out runs/m3_postfix_speakers.json
    python -m eval.speaker_dev report runs/m3_postfix_speakers.json

Claude read the source of each of these findings by hand and wrote its doubts to
eval/labels/source_check.json. A finding with doubt A gives an earlier judgment's words to the wrong court.
One with doubt B says more than its text. The new verifier has to catch A and must keep the findings
without a doubt. The questions were seen before, so this is a development measure (`post-fix`).
"""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path
from typing import Any

from vaidh import session
from vaidh.core.config import ROOT, RUNS_DIR
from vaidh.core.version import code_version
from vaidh.storyformat import Request, load_story
from vaidh.supervisor.living import INVESTIGATION, Living

DOUBTS = ROOT / "eval" / "labels" / "source_check.json"


def published() -> list[dict[str, Any]]:
    doubts = json.loads(DOUBTS.read_text("utf-8"))["doubts"]
    kinds = {(d["question"], d["strategy"], d["finding"]): d["kinds"] for d in doubts}
    found = []
    for name in ("m3_r01", "m3_r02"):
        for row in json.loads((RUNS_DIR / f"{name}.json").read_text("utf-8")):
            for f in row["result"]["investigation"]["findings"]:
                key = (row["question"], row["strategy"], f["claim"])
                place = {k: f["sources"][0][k] for k in ("document_id", "source_version", "start", "end")}
                about = {"from": " ".join(key), "role": f["role"], "doubts": kinds.get(key, [])}
                found.append({**about, "statement": f["statement"], "place": place})
    return found


def run(out: Path) -> None:
    claims = published()
    world = load_story(session.DATA_DIR / "story").world
    living = Living(world, session.build_options(), RUNS_DIR / f"speaker-dev-{uuid.uuid4().hex[:6]}")
    try:
        living.load([], [])
        actor = next(a.actor_id for a in world.actors if a.scope.matter)
        asked = Request(
            request_id="verify",
            actor_id=actor,
            text="Verify these claims.",
            kind=INVESTIGATION,
            attachments={"claims_to_check": [{k: c[k] for k in ("statement", "place")} for c in claims]},
        )
        living.deliver(asked)
        result = living.serve(living.pending())  # type: ignore[arg-type]
        rows = living.store.all("SELECT * FROM research WHERE type = 'finding' AND valid_to_seq IS NULL")
        used = living.store.one("SELECT COUNT(*) AS n FROM llm_calls")
    finally:
        living.close()
    checked = {}
    for row in rows:
        body = json.loads(row["body"])
        end = {k: body.get(k) for k in ("statement", "speaker", "original_source", "role")}
        first = body.get("first_statement") or body["statement"]
        for said in (first, *body.get("merged", [])):
            merged, reworded = said != first, body["statement"] != first
            checked[said] = {
                **end,
                "status": row["status"],
                "merged": merged,
                "reworded": reworded,
                "checks": body["checks"],
            }
    lines = [{**c, "now": checked.get(c["statement"])} for c in claims]
    about = {
        "run": living.folder.name,
        "label": "post-fix",
        "code": code_version(),
        "calls": used["n"] if used else 0,
        "infrastructure_affected": result["infrastructure_affected"],
        "failure": result.get("failure"),
    }
    out.write_text(json.dumps({**about, "claims": lines}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in about.items() if k != "code"}))


def end_of(claim: dict[str, Any]) -> str:
    now = claim["now"]
    if now is None:
        return "not checked"
    if now["status"] != "supported":
        return "refused"
    return "reworded" if now["reworded"] else "accepted"


def report(path: Path) -> str:
    saved = json.loads(path.read_text("utf-8"))
    groups = {
        "earlier judgment's words given to this court (A)": lambda c: "A" in c["doubts"],
        "says more than its text (B only)": lambda c: c["doubts"] == ["B"],
        "no doubt": lambda c: not c["doubts"],
    }
    out = ["| Findings of the first runs | Accepted unchanged | Reworded | Refused |", "|---|---|---|---|"]
    for name, inside in groups.items():
        ends = [end_of(c) for c in saved["claims"] if inside(c)]
        cells = [f"{ends.count(e)}/{len(ends)}" for e in ("accepted", "reworded", "refused")]
        out.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run").add_argument("--out", type=Path, required=True)
    commands.add_parser("report").add_argument("path", type=Path)
    args = parser.parse_args()
    if args.command == "run":
        run(args.out)
    else:
        print(report(args.path))


if __name__ == "__main__":
    main()
