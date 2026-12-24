"""Deletes one memory for good, everywhere this run keeps its text.

The tombstone that stays behind holds only hashes. It stops the same value, or anything from the same
source, from being saved under that key again, also after a restart. Source documents are not changed.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from vaidh.core.db import Store
from vaidh.tools.memory import delete_memory

MARK = "[deleted]"


def _texts(store: Store, uid: str) -> list[str]:
    rows = store.all("SELECT value, quote FROM memory WHERE uid = ?", uid)
    words = {str(json.loads(r["value"])) for r in rows} | {r["quote"] or "" for r in rows}
    return sorted((w for w in words if len(w) >= 3), key=len, reverse=True)


def _spellings(text: str) -> list[str]:
    """The text as it is, and as it stands inside JSON, once and twice encoded."""
    once = json.dumps(text, ensure_ascii=False)[1:-1]
    return list(dict.fromkeys([text, once, json.dumps(once, ensure_ascii=False)[1:-1]]))


def forget(store: Store, folder: Path, uid: str, recordings: Path | None = None) -> dict[str, Any] | None:
    """Delete the memory from the run, its snapshots and its recorded model responses."""
    if store.current("memory", uid) is None:
        return None
    texts = [s for text in _texts(store, uid) for s in _spellings(text)]
    recorded = _recordings(store, texts)
    stale = delete_memory(store, uid)
    store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    copies = 0
    for path in (folder / "snapshots").glob("*"):
        if path.suffix == ".sqlite":
            copies += _in_copy(path, uid)
        elif path.suffix == ".json":
            copies += _in_file(path, texts)
    for path in folder.glob("*.json"):
        copies += _in_file(path, texts)
    removed = 0
    for key in recorded if recordings else []:
        path = recordings / f"{key}.json"  # type: ignore[operator]
        if path.exists():  # replaying such a call would bring the text back
            path.unlink()
            removed += 1
    return {
        "uid": uid,
        "made_stale": [f"{node.type}:{node.id}" for node in stale],
        "snapshots_cleaned": copies,
        "recorded_responses_removed": removed,
    }


def _recordings(store: Store, texts: list[str]) -> list[str]:
    rows = store.all("SELECT cache_key, response FROM llm_calls WHERE response IS NOT NULL")
    return [r["cache_key"] for r in rows if any(text in r["response"] for text in texts)]


def _in_copy(path: Path, uid: str) -> int:
    try:
        copy = Store(path, path.stem)
    except sqlite3.DatabaseError:
        return 0
    try:
        if copy.one("SELECT 1 FROM memory WHERE uid = ?", uid) is None:
            return 0
        delete_memory(copy, uid)
        copy.db.execute("PRAGMA journal_mode = DELETE")  # one file again, with nothing beside it
        return 1
    finally:
        copy.close()


def _in_file(path: Path, texts: list[str]) -> int:
    old = path.read_text(encoding="utf-8")
    new = old
    for text in texts:
        new = new.replace(text, MARK)
    if new == old:
        return 0
    path.write_text(new, encoding="utf-8", newline="\n")
    return 1
