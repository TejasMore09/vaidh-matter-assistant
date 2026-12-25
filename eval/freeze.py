"""Records the state of the code before something is opened that must not shape it: first the reference
evidence, and at the end the sealed cases.

    python -m eval.freeze results/final/frozen.json --folders src prompts config eval --why "..."
                                             write the record, once
    python -m eval.freeze --check results/final/frozen.json
                                             what has changed since, in the folders that the record names

A result of code that differs from the record is a `post-fix` result.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from vaidh.core.config import ROOT
from vaidh.core.version import code_version

FOLDERS = ("src", "prompts", "config")
LATER = ROOT / "eval" / "stress"  # the sealed cases are copied here after the freeze, as they were


def hashes(folders: Iterable[str] = FOLDERS) -> dict[str, str]:
    """Every file of these folders. Line ends do not count, so the record holds on every system."""
    found = {}
    for folder in folders:
        for path in sorted((ROOT / folder).rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and not path.is_relative_to(LATER):
                text = path.read_bytes().replace(b"\r\n", b"\n")
                found[path.relative_to(ROOT).as_posix()] = hashlib.sha256(text).hexdigest()
    return found


def combined(files: dict[str, str]) -> str:
    return hashlib.sha256("".join(f"{n} {h}\n" for n, h in sorted(files.items())).encode()).hexdigest()


def changed(record: Path) -> list[str]:
    saved = json.loads(record.read_text(encoding="utf-8"))
    before, now = saved["files"], hashes(saved.get("folders", FOLDERS))
    return sorted(n for n in before.keys() | now.keys() if before.get(n) != now.get(n))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("record", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--folders", nargs="+", default=list(FOLDERS))
    parser.add_argument("--why", help="what the record is for")
    args = parser.parse_args()
    if args.check:
        names = changed(args.record)
        print("unchanged" if not names else "changed since the record: " + ", ".join(names))
        return
    if args.record.exists():
        raise SystemExit("the record exists already and is not written again")
    if not args.why:
        raise SystemExit("say with --why what the record is for")
    files = hashes(args.folders)
    about = {
        "written": datetime.now(UTC).isoformat(timespec="seconds"),
        "why": args.why,
        "folders": args.folders,
        "code": code_version(),
        "sha256": combined(files),
        "files": files,
    }
    args.record.parent.mkdir(parents=True, exist_ok=True)
    args.record.write_text(json.dumps(about, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(about["written"], about["sha256"])


if __name__ == "__main__":
    main()
