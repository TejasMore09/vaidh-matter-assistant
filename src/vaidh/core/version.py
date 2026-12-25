"""Which code produced a run. Read from git, never written."""

from __future__ import annotations

import hashlib
import subprocess
from functools import lru_cache
from typing import Any

from .config import ROOT
from .guard import SCORING_FILES

# What can change a result. Notes, results and the web client cannot.
CODE = ("src", "prompts", "config", "eval", "agent.py", "baseline.py", "pyproject.toml", "uv.lock")


@lru_cache(maxsize=1)
def code_version() -> dict[str, Any]:
    """The commit, and whether the code on disk was exactly that commit when this process started."""
    try:
        commit = _git("rev-parse", "HEAD").strip()
        changed = _git("status", "--porcelain", "--untracked-files=all", "--", *CODE).splitlines()
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "clean": False, "changed_files": None, "source_hash": None}
    return {
        "commit": commit,
        "clean": not changed,
        "changed_files": len(changed),
        "source_hash": source_hash(CODE),
    }


def source_hash(paths: tuple[str, ...]) -> str:
    """One hash over every file under these paths as it is on disk, new files included. It names the exact
    code of a run that started before its commit was made."""
    listed = _git("ls-files", "--cached", "--others", "--exclude-standard", "--", *paths).splitlines()
    total = hashlib.sha256()
    for name in sorted(set(listed)):
        path = ROOT / name
        if path.name.lower() in SCORING_FILES and path.is_file():
            # This process may not open it, so git reads it. Only the hash comes back.
            total.update(f"{name}\0{_git('hash-object', '--', name).strip()}\n".encode())
        elif path.is_file():
            body = path.read_bytes().replace(b"\r\n", b"\n")
            total.update(f"{name}\0{hashlib.sha256(body).hexdigest()}\n".encode())
    return total.hexdigest()


def uncommitted(paths: tuple[str, ...]) -> list[str]:
    """Files under these paths that differ from the last commit, new files included."""
    lines = _git("status", "--porcelain", "--untracked-files=all", "--", *paths).splitlines()
    return [line[3:] for line in lines]


def file_at(commit: str, path: str) -> str | None:
    """A file as it was at a commit, or None if git does not know it."""
    try:
        return _git("show", f"{commit}:{path}")
    except (OSError, subprocess.SubprocessError):
        return None


def _git(*args: str) -> str:
    command = ["git", "--no-optional-locks", "-C", str(ROOT), *args]
    return subprocess.run(command, capture_output=True, text=True, check=True, timeout=20).stdout
