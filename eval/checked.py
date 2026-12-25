"""The supplied check.py on many cases, one case at a time, so that it can be stopped and go on.

    python -m eval.checked agent.py --cases FILE --expected FILE --output FILE [--repeat N] [--only ID ...]

Each run is one call of the unchanged check.py with its own time limit. Its result is kept in a folder
beside the output file. A result that is there is not made again. A run that was cut off because the
connection was lost is kept under another name and made again. The output file has the form of check.py.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from vaidh.core import connection
from vaidh.core.config import ROOT, RUNS_DIR, load_config
from vaidh.supervisor.quota import Quota

CHECKER = ROOT / "VAIDH_Agentic_AI_Data_230" / "common" / "check.py"
TRIES = 5


def saved(out: Path) -> dict[str, Any] | None:
    """The finished result, or None. A file that was cut off while it was written is none."""
    try:
        return json.loads(out.read_text("utf-8"))[0]
    except (OSError, ValueError, IndexError):
        return None


def one_case(case: str, out: Path, system: str, files: list[str], env: dict[str, str]) -> dict[str, Any]:
    """One result of check.py, made now or before."""
    if line := saved(out):
        return line
    out.parent.mkdir(parents=True, exist_ok=True)
    live = env.get("VAIDH_LLM_MODE") == "measure"
    command = [sys.executable, str(CHECKER), *files, "--output", str(out), "--only", case]
    command += ["--agent", sys.executable, str(ROOT / system)]
    for attempt in range(1, TRIES + 1):
        while live and not connection.online():
            time.sleep(15)
        began = time.time()
        subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, check=True)
        line = saved(out)
        if line is None:
            break
        if "result" in line or not live or attempt == TRIES or not _was_offline(began):
            return line
        os.replace(out, out.with_name(f"{out.stem}.cut-off-{attempt}.json"))
    raise SystemExit(f"check.py left no result for {case}")


def _was_offline(began: float) -> bool:
    return Quota(RUNS_DIR / "llm_limits.sqlite", load_config().limits).was_offline(began, time.time())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("system")
    parser.add_argument("--cases", required=True)
    parser.add_argument("--expected", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args(argv)
    files = ["--cases", args.cases, "--expected", args.expected]
    parts = args.output.with_name(f"{args.output.stem}.parts")
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    results = []
    for case in json.loads(Path(args.cases).read_text("utf-8")):
        if args.only and case["id"] not in args.only:
            continue
        for trial in range(1, args.repeat + 1):
            line = one_case(case["id"], parts / f"{case['id']}-{trial}.json", args.system, files, env)
            results.append({**line, "trial": trial})
            print(case["id"], trial, "PASS" if line["passed"] else "FAIL", flush=True)
    args.output.write_text(json.dumps(results, indent=2), "utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
