"""The run database: transactions, temporal rows, events and the hash-chained trace.

Only the supervisor process opens it. Business rules live elsewhere; this module knows how rows
are versioned and how history is kept.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path
from typing import Any

from .models import canonical, digest

TEMPORAL = frozenset({"memory", "artifacts", "items", "claims", "proposals", "followups", "research"})
SCHEMA_VERSION = 4
_NEW_COLUMNS = (("followups", "owner_quote"), ("followups", "due_quote"), ("proposals", "about"))
GENESIS = "0" * 64


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _script(name: str) -> str:
    return resources.files("vaidh.core").joinpath(name).read_text("utf-8")


class Store:
    def __init__(self, path: Path | str, run_id: str, readonly: bool = False) -> None:
        self.path = str(path)
        self.run_id = run_id
        self.turn = 0  # the request being served; every trace row carries it
        if readonly:
            uri = f"{Path(path).resolve().as_uri()}?mode=ro"
            self.db = sqlite3.connect(uri, uri=True, isolation_level=None, check_same_thread=False)
            self.db.row_factory = sqlite3.Row
            return
        self.db = sqlite3.connect(self.path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA secure_delete = ON")  # a deleted memory leaves no bytes in the file
        if not self.one("SELECT 1 FROM sqlite_master WHERE name = 'documents'"):
            self.db.executescript(_script("schema.sql"))
        if self.db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            self._upgrade()

    def _upgrade(self) -> None:
        """Add what newer code needs. Nothing that exists is changed."""
        for name in ("schema_3.sql", "schema_4.sql"):
            self.db.executescript(_script(name))
        for table, column in _NEW_COLUMNS:
            if column not in {row["name"] for row in self.db.execute(f"PRAGMA table_info({table})")}:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
        self.db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def close(self) -> None:
        self.db.close()

    # --- reads -------------------------------------------------------------------------------
    def all(self, sql: str, *params: Any) -> list[sqlite3.Row]:
        return self.db.execute(sql, params).fetchall()

    def one(self, sql: str, *params: Any) -> sqlite3.Row | None:
        return self.db.execute(sql, params).fetchone()

    @property
    def seq(self) -> int:
        row = self.one("SELECT COALESCE(MAX(seq), 0) AS seq FROM events")
        return int(row["seq"]) if row else 0

    # --- transactions ------------------------------------------------------------------------
    @contextmanager
    def transaction(self) -> Iterator[None]:
        """BEGIN IMMEDIATE, so no other writer can act between our checks and our commit."""
        if self.db.in_transaction:
            yield  # already inside one: join it, and let the outer block commit or roll back
            return
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    def insert(self, table: str, **values: Any) -> int:
        columns = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        # Table and column names come from this package, never from input.
        sql = f"INSERT INTO {table} ({columns}) VALUES ({marks})"  # noqa: S608
        return int(self.db.execute(sql, tuple(values.values())).lastrowid or 0)

    # --- temporal rows -----------------------------------------------------------------------
    def current(self, table: str, uid: str) -> sqlite3.Row | None:
        assert table in TEMPORAL  # noqa: S101
        return self.one(f"SELECT * FROM {table} WHERE uid = ? AND valid_to_seq IS NULL", uid)  # noqa: S608

    def revise(self, table: str, uid: str, **changes: Any) -> int:
        """Close the current row and open a new version with the changes. Returns the version."""
        old = self.current(table, uid)
        seq = self.seq
        with self.transaction():
            if old is None:
                last = self.one(f"SELECT MAX(version) AS v FROM {table} WHERE uid = ?", uid)  # noqa: S608
                version = int((last["v"] if last else None) or 0) + 1
                row = changes
            else:
                version = int(old["version"]) + 1
                self.db.execute(
                    f"UPDATE {table} SET valid_to_seq = ? WHERE uid = ? AND version = ?",  # noqa: S608
                    (seq, uid, old["version"]),
                )
                row = {**dict(old), **changes}
            row = {**row, "uid": uid, "version": version, "valid_from_seq": seq, "valid_to_seq": None}
            self.insert(table, **row)
        return version

    def as_of(self, table: str, seq: int) -> list[sqlite3.Row]:
        """Rows as they stood once event `seq` had been fully handled."""
        assert table in TEMPORAL | {"tasks", "calendar", "outbox"}  # noqa: S101
        return self.all(
            f"SELECT * FROM {table} WHERE valid_from_seq <= ? "  # noqa: S608
            "AND (valid_to_seq IS NULL OR valid_to_seq > ?)",
            seq,
            seq,
        )

    # --- run state ---------------------------------------------------------------------------
    def save_state(self, name: str, value: Any) -> None:
        self.db.execute("INSERT OR REPLACE INTO run_state VALUES (?, ?)", (name, canonical(value)))

    def load_state(self, name: str, default: Any = None) -> Any:
        row = self.one("SELECT body FROM run_state WHERE name = ?", name)
        return json.loads(row["body"]) if row else default

    # --- events ------------------------------------------------------------------------------
    def record_event(self, type_: str, body: dict[str, Any], delivery_id: str | None = None) -> bool:
        """Append an applied event. False means this delivery was already applied."""
        try:
            self.insert("events", type=type_, delivery_id=delivery_id, body=canonical(body), applied=now())
        except sqlite3.IntegrityError:
            return False
        return True

    # --- trace -------------------------------------------------------------------------------
    def trace(
        self,
        kind: str,
        name: str,
        *,
        input: Any = None,
        output: Any = None,
        status: str = "ok",
        task_id: str | None = None,
        started: float | None = None,
        ended: float | None = None,
    ) -> None:
        last = self.one("SELECT hash FROM trace ORDER BY n DESC LIMIT 1")
        row: dict[str, Any] = {
            "ts": now(),
            "run_id": self.run_id,
            "seq": self.seq,
            "turn": self.turn,
            "task_id": task_id,
            "kind": kind,
            "name": name,
            "input": canonical(input),
            "output": canonical(output),
            "status": status,
            "started": started,
            "ended": ended,
            "prev_hash": last["hash"] if last else GENESIS,
        }
        self.insert("trace", **row, hash=digest(row))

    def verify_trace(self) -> int | None:
        """Number of the first row that does not fit the hash chain, or None if all rows do."""
        previous = GENESIS
        for expected_n, row in enumerate(self.all("SELECT * FROM trace ORDER BY n"), start=1):
            body = {k: row[k] for k in row.keys() if k not in {"n", "hash"}}  # noqa: SIM118
            if row["n"] != expected_n or row["prev_hash"] != previous or digest(body) != row["hash"]:
                return expected_n
            previous = row["hash"]
        return None

    def export_trace(self) -> list[dict[str, Any]]:
        rows = []
        for row in self.all("SELECT * FROM trace ORDER BY n"):
            item = dict(row)
            item["input"], item["output"] = json.loads(row["input"]), json.loads(row["output"])
            rows.append(item)
        return rows
