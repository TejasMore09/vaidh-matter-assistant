"""The saved states that the comparisons start from, supplied with the repository.

    python -m eval.states                     unpack those that are missing here (the runners do it too)
    python -m eval.states save RUN POINT      add one, for example: save live-story-2 E05-event
    python -m eval.states save RUN state      add the state in which a run ended

A comparison starts every trial from a copy of the same state. Those states were left behind by two runs
with the real model, before the freeze. They hold only the supplied fictional story and what the system saved
about it. Each is a compressed SQLite file, and `index.json` has its SHA-256, so a trial on a clean copy
starts from the same bytes as the submitted one. A run folder that exists already is never changed.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

from vaidh.core.config import RUNS_DIR

STATES = Path(__file__).parent / "states"
INDEX = STATES / "index.json"
ENDED = "state.sqlite"
MARK = "supplied.json"  # in a run folder that this program made
SECRET = re.compile(rb"AIza[0-9A-Za-z_-]{20}|[A-Za-z]:[\\/]{1,2}Users|@gmail\.", re.IGNORECASE)


def index() -> dict[str, dict[str, str]]:
    return json.loads(INDEX.read_text("utf-8")) if INDEX.exists() else {}


def ensure(run: str, runs: Path | None = None) -> list[str]:
    """The supplied states of this run, unpacked where the run would have left them. Nothing happens if
    the run is here already."""
    folder = (runs or RUNS_DIR) / run
    known = {name: about for name, about in index().items() if about["run"] == run}
    if not known or (folder.exists() and not (folder / MARK).exists()):
        return []
    made = []
    for name, about in known.items():
        target = folder / about["file"] if about["file"] == ENDED else folder / "snapshots" / about["file"]
        if target.exists():
            continue
        body = gzip.decompress((STATES / name).read_bytes())
        if hashlib.sha256(body).hexdigest() != about["sha256"]:
            raise SystemExit(f"eval/states/{name} is not the file that index.json describes")
        target.parent.mkdir(parents=True, exist_ok=True)
        (folder / MARK).write_text('{"from": "eval/states"}\n', "utf-8")
        target.write_bytes(body)
        made.append(about["file"])
    return made


def _whole(path: Path) -> bytes:
    """The database as one file, with what may still wait in its log."""
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "copy.sqlite"
        with (
            closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as old,
            closing(sqlite3.connect(copy)) as new,
        ):
            old.backup(new)
        return copy.read_bytes()


def save(run: str, point: str) -> str:
    """Compresses the newest state that `run` saved at `point`."""
    found = sorted((RUNS_DIR / run / "snapshots").glob(f"*-{point}.sqlite"))
    if point == "state":
        found = [p for p in [RUNS_DIR / run / ENDED] if p.exists()]
    if not found:
        raise SystemExit(f"{run} has no saved state {point}")
    body = _whole(found[-1])
    if hit := SECRET.search(body):
        raise SystemExit(f"{found[-1].name} holds something private near byte {hit.start()}; not saved")
    name = f"{run}-{point}.sqlite.gz"
    STATES.mkdir(exist_ok=True)
    (STATES / name).write_bytes(gzip.compress(body, 9, mtime=0))
    entry = {"run": run, "file": found[-1].name, "sha256": hashlib.sha256(body).hexdigest()}
    INDEX.write_text(json.dumps(index() | {name: entry}, indent=1) + "\n", "utf-8", newline="\n")
    return name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("action", nargs="?", choices=["save"])
    parser.add_argument("run", nargs="?")
    parser.add_argument("point", nargs="?")
    args = parser.parse_args(argv)
    if args.action:
        print(save(args.run, args.point))
        return 0
    runs: dict[str, Any] = {about["run"]: None for about in index().values()}
    for run in runs:
        made = ensure(run)
        print(f"{run}: {f'{len(made)} states unpacked' if made else 'is here already'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
