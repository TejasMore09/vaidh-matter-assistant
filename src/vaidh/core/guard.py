"""Process-level block on scoring files. Installed by every process that can reach a model.

An audit hook cannot be removed once installed, so no later code in the process can undo it.
"""

from __future__ import annotations

import sys
from pathlib import PurePath
from typing import Any

SCORING_FILES = frozenset({"expected.json", "reference_evidence.json"})
_installed: set[str] = set()


def _name(path: Any) -> str:
    if isinstance(path, bytes):
        path = path.decode("utf-8", "replace")
    return PurePath(str(path)).name.lower() if not isinstance(path, int) else ""


def _block_scoring(event: str, args: tuple[Any, ...]) -> None:
    if event == "open" and args and _name(args[0]) in SCORING_FILES:
        raise PermissionError("scoring files are not available to the agent")


def _block_database(event: str, args: tuple[Any, ...]) -> None:
    if event.startswith("sqlite3.connect"):
        raise PermissionError("the worker has no database access")


def block_scoring_files() -> None:
    if "scoring" not in _installed:
        _installed.add("scoring")
        sys.addaudithook(_block_scoring)


def block_database() -> None:
    if "database" not in _installed:
        _installed.add("database")
        sys.addaudithook(_block_database)
