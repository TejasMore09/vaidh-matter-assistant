"""Records the state of the code before something is opened that must not shape it: first the reference
evidence, and at the end the sealed cases.

    python -m eval.freeze results/final/frozen.json --folders src prompts config eval --why "..."
                                             write the record, once
    python -m eval.freeze --check results/final/frozen.json
                                             what has changed since, in the folders that the record names

    python -m eval.freeze --which            for every known version: does its record still describe its tag,
                                             and is it the version of the files here?

There are two versions. `final-freeze` is the one that all results in results/final* come from. After the
review the code was changed, and `final-freeze-2` is the version of the post-review runs.

A result of code that differs from the record is a `post-fix` result.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import subprocess
import tarfile
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from vaidh.core.config import ROOT
from vaidh.core.version import code_version

FOLDERS = ("src", "prompts", "config")
RECORDS = {  # the git tag of each version, and its record
    "final-freeze": ROOT / "results" / "final" / "frozen.json",
    "final-freeze-2": ROOT / "results" / "post-review" / "frozen.json",
}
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


def at_tag(tag: str, folders: Iterable[str]) -> dict[str, str] | None:
    """The same hashes for the files as they were at a tag, or None if git or the tag is not here."""
    command = ["git", "-C", str(ROOT), "archive", "--format=tar", tag, *folders]
    try:
        body = subprocess.run(command, capture_output=True, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    later = LATER.relative_to(ROOT).as_posix() + "/"
    with tarfile.open(fileobj=io.BytesIO(body)) as files:
        found = {m.name: files.extractfile(m) for m in files if m.isfile() and not m.name.startswith(later)}
        return {
            name: hashlib.sha256(file.read().replace(b"\r\n", b"\n")).hexdigest()
            for name, file in found.items()
            if file
        }


def which(records: dict[str, Path] | None = None) -> list[str]:
    """One line for each version."""
    lines = []
    for tag, path in (records or RECORDS).items():
        if not path.exists():
            lines.append(f"{tag}: no record yet")
            continue
        saved = json.loads(path.read_text("utf-8"))
        then, moved = at_tag(tag, saved["folders"]), changed(path)
        kept = "tag not found here" if then is None else "record and tag agree"
        if then is not None and then != saved["files"]:
            kept = "RECORD AND TAG DIFFER"
        here = "the files here are this version" if not moved else f"{len(moved)} files here are different"
        lines.append(f"{tag}: {kept}; {here}")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("record", type=Path, nargs="?")
    parser.add_argument("--which", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--folders", nargs="+", default=list(FOLDERS))
    parser.add_argument("--why", help="what the record is for")
    args = parser.parse_args()
    if args.which:
        print("\n".join(which()))
        return
    if args.record is None:
        raise SystemExit("name the record, or ask with --which")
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
