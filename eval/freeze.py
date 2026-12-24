"""Records the state of the code before the reference evidence is opened.

    python -m eval.freeze results/m3-investigation/frozen.json     write the record, once
    python -m eval.freeze --check results/m3-investigation/frozen.json     what has changed since

A result of code that differs from the record is a `post-fix` result.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from vaidh.core.config import ROOT
from vaidh.core.version import code_version

FOLDERS = ("src", "prompts", "config")


def hashes() -> dict[str, str]:
    """Every file of the agent. Line ends do not count, so the record holds on every system."""
    found = {}
    for folder in FOLDERS:
        for path in sorted((ROOT / folder).rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                text = path.read_bytes().replace(b"\r\n", b"\n")
                found[path.relative_to(ROOT).as_posix()] = hashlib.sha256(text).hexdigest()
    return found


def combined(files: dict[str, str]) -> str:
    return hashlib.sha256("".join(f"{n} {h}\n" for n, h in sorted(files.items())).encode()).hexdigest()


def changed(record: Path) -> list[str]:
    before, now = json.loads(record.read_text(encoding="utf-8"))["files"], hashes()
    return sorted(n for n in before.keys() | now.keys() if before.get(n) != now.get(n))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("record", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        names = changed(args.record)
        print("unchanged" if not names else "changed since the record: " + ", ".join(names))
        return
    if args.record.exists():
        raise SystemExit("the record exists already and is not written again")
    files = hashes()
    about = {
        "written": datetime.now(UTC).isoformat(timespec="seconds"),
        "why": "written before research/reference_evidence.json was opened for the first time",
        "code": code_version(),
        "sha256": combined(files),
        "files": files,
    }
    args.record.parent.mkdir(parents=True, exist_ok=True)
    args.record.write_text(json.dumps(about, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(about["written"], about["sha256"])


if __name__ == "__main__":
    main()
