"""A saved run by name, whether it is a live folder under runs/ or an exported one under results/.

An export holds every table of the run as text, so the database can be built again from it. The hashes of
the trace are not calculated again here: they are taken over as they are, and the chain is then verified.
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from vaidh.core.config import ROOT, RUNS_DIR
from vaidh.core.db import Store
from vaidh.core.models import canonical

RESULTS_DIR = ROOT / "results"


class NoRun(LookupError):
    pass


def find_run(name: str, runs: Path = RUNS_DIR, results: Path = RESULTS_DIR, submitted: bool = False) -> Path:
    """The folder of a run. A name is looked for in runs/ first and then in every bundle of results/, or
    the other way round for a submitted run."""
    path = Path(name)
    if len(path.parts) > 1 and (_live(path) or _exported(path)):
        return path
    places = [runs / name, *sorted(results.glob(f"*/runs/{name}"))] if len(path.parts) == 1 else []
    places = [*places[1:], *places[:1]] if submitted else places
    found = [p for p in places if _live(p) or _exported(p)]
    if found:
        return found[0]
    known = sorted({p.name for p in results.glob("*/runs/*")})
    near = [n for n in known if name.lower() in n.lower()][:5]
    raise NoRun(f"no saved run {name!r}" + (f". Did you mean: {', '.join(near)}?" if near else ""))


def _live(folder: Path) -> bool:
    return (folder / "state.sqlite").exists()


def _exported(folder: Path) -> bool:
    return (folder / "state.json").exists() and (folder / "trace.jsonl").exists()


def rebuild(folder: Path, target: Path) -> None:
    """The database of an exported run, without its triggers: it is only read from here on."""
    tables: dict[str, list[dict[str, Any]]] = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    rows = [json.loads(x) for x in (folder / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    tables["trace"] = [{**r, "input": canonical(r["input"]), "output": canonical(r["output"])} for r in rows]
    calls = [json.loads(x) for x in (folder / "llm_calls.jsonl").read_text(encoding="utf-8").splitlines()]
    tables["llm_calls"] = [{**c, "request": canonical(c["request"])} for c in calls]
    tables["prompts"] = _prompts(folder)
    empty = Store(":memory:", "columns")
    db = sqlite3.connect(target)
    try:
        for name, found in tables.items():
            known = [r["name"] for r in empty.all(f"PRAGMA table_info({name})")]
            columns = list(found[0]) if found else known
            if not columns:
                continue
            names = ", ".join(f'"{c}"' for c in columns)
            db.execute(f'CREATE TABLE "{name}" ({names})')
            places = ", ".join("?" for _ in columns)
            db.executemany(
                f'INSERT INTO "{name}" VALUES ({places})',  # noqa: S608
                [[_cell(row.get(c)) for c in columns] for row in found],
            )
        db.commit()
    finally:
        db.close()
        empty.close()


def _prompts(folder: Path) -> list[dict[str, Any]]:
    """A bundle keeps every prompt text once, for all its runs."""
    texts = folder.parents[1] / "prompts.json"
    if not texts.exists():
        return []
    known = json.loads(texts.read_text(encoding="utf-8"))
    used = json.loads((folder / "config.json").read_text(encoding="utf-8"))["prompts"]
    rows = [(*name.split(": ", 1), known[name]) for name in used if name in known]
    return [{"module": m, "version": v, "text": t, "parent": None, "status": "active"} for m, v, t in rows]


def _cell(value: Any) -> Any:
    return canonical(value) if isinstance(value, dict | list) else value


@contextmanager
def opened(folder: Path) -> Iterator[Store]:
    """The run's database, read-only. An exported run is built again in a temporary folder."""
    if _live(folder):
        store = Store(folder / "state.sqlite", folder.name, readonly=True)
        try:
            yield store
        finally:
            store.close()
        return
    with tempfile.TemporaryDirectory(prefix="vaidh-") as place:
        path = Path(place) / "state.sqlite"
        rebuild(folder, path)
        store = Store(path, folder.name, readonly=True)
        try:
            yield store
        finally:
            store.close()
