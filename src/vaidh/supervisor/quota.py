"""Per-model minute and daily limits, shared by every process on this machine.

One small SQLite file under runs/ holds the time of each request. A slot is taken before the request
is sent, so failed requests and requests lost in a crash still count. The same file remembers how the
last requests ended: when provider errors cluster, no process sends anything for a while. While the
provider cannot be reached at all, nothing is sent and nothing is counted.
"""

from __future__ import annotations

import os
import sqlite3
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from vaidh.core.config import ModelLimit, PauseRule

RESET_ZONE = ZoneInfo("America/Los_Angeles")  # the provider's day starts at midnight Pacific time
WINDOW = 60.0
OFFLINE_WAIT = 5.0  # seconds until the connection is looked at again
RECENT = 300.0  # older results say nothing about the provider now
CEILING = "VAIDH_CALL_CEILING"  # optional: at most this many agent requests today, for all models together


class DailyLimitReached(Exception):
    pass


class Quota:
    def __init__(
        self,
        path: Path,
        limits: dict[str, ModelLimit],
        clock: Callable[[], float] = time.time,
        pause: PauseRule | None = None,
        kind: str = "agent",
        online: Callable[[], bool] | None = None,
    ) -> None:
        self.kind = kind
        self.online = online
        self.offline = False  # whether the last slot was refused for want of a connection
        self.pause = pause or PauseRule()
        self.ceiling = int(os.environ[CEILING]) if os.environ.get(CEILING) else None
        self.path = path
        self.limits = limits
        self.clock = clock
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._open() as db:
            db.execute("CREATE TABLE IF NOT EXISTS requests (model TEXT, at REAL, day TEXT)")
            if "kind" not in {row[1] for row in db.execute("PRAGMA table_info(requests)")}:
                db.execute("ALTER TABLE requests ADD COLUMN kind TEXT DEFAULT 'agent'")
            db.execute("CREATE INDEX IF NOT EXISTS by_model ON requests (model, at)")
            db.execute("CREATE TABLE IF NOT EXISTS outcomes (model TEXT, at REAL, ok INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS offline (at REAL)")

    def _open(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, isolation_level=None, timeout=30)

    def _day(self, at: float) -> str:
        return datetime.fromtimestamp(at, UTC).astimezone(RESET_ZONE).date().isoformat()

    def used_today(self, model: str) -> int:
        db = self._open()
        try:
            day = self._day(self.clock())
            query = "SELECT COUNT(*) FROM requests WHERE model = ? AND day = ?"
            return int(db.execute(query, (model, day)).fetchone()[0])
        finally:
            db.close()

    def left_under_ceiling(self) -> int | None:
        """How many requests the ceiling still allows today, or None without a ceiling."""
        if self.ceiling is None:
            return None
        db = self._open()
        try:
            return self.ceiling - self._used_by_all(db, self._day(self.clock()))
        finally:
            db.close()

    def used_since(self, at: float) -> int:
        """Agent requests for all models together since a moment, also over a change of day."""
        db = self._open()
        try:
            query = "SELECT COUNT(*) FROM requests WHERE at >= ? AND kind = 'agent'"
            return int(db.execute(query, (at,)).fetchone()[0])
        finally:
            db.close()

    def was_offline(self, begin: float, end: float) -> bool:
        """Whether any process found no connection between these two moments."""
        db = self._open()
        try:
            query = "SELECT 1 FROM offline WHERE at BETWEEN ? AND ? LIMIT 1"
            return db.execute(query, (begin, end)).fetchone() is not None
        finally:
            db.close()

    @staticmethod
    def _used_by_all(db: sqlite3.Connection, day: str) -> int:
        return int(
            db.execute("SELECT COUNT(*) FROM requests WHERE day = ? AND kind = 'agent'", (day,)).fetchone()[0]
        )

    def record(self, model: str, ok: bool) -> None:
        """How a request ended: with an answer, or with an error of the provider."""
        db = self._open()
        try:
            db.execute("INSERT INTO outcomes VALUES (?, ?, ?)", (model, self.clock(), int(ok)))
        finally:
            db.close()

    def ended_since(self, model: str, at: float) -> tuple[int, int]:
        """How many requests since a moment got an answer, and how many an error of the provider."""
        db = self._open()
        try:
            query = "SELECT COALESCE(SUM(ok), 0), COUNT(*) FROM outcomes WHERE model = ? AND at >= ?"
            answered, ended = db.execute(query, (model, at)).fetchone()
            return int(answered), int(ended - answered)
        finally:
            db.close()

    def last_ended_well(self, model: str, within: float) -> bool:
        """Whether the newest request of the last `within` seconds was answered, or there was none."""
        db = self._open()
        try:
            query = "SELECT ok FROM outcomes WHERE model = ? AND at > ? ORDER BY at DESC, rowid DESC LIMIT 1"
            row = db.execute(query, (model, self.clock() - within)).fetchone()
            return row is None or bool(row[0])
        finally:
            db.close()

    def paused(self, model: str) -> float:
        """Seconds until a new request may be sent, or 0 when provider errors do not cluster."""
        db = self._open()
        try:
            return self._paused(db, model, self.clock())
        finally:
            db.close()

    def _paused(self, db: sqlite3.Connection, model: str, at: float) -> float:
        last = db.execute(
            "SELECT at, ok FROM outcomes WHERE model = ? AND at > ? ORDER BY at DESC, rowid DESC LIMIT ?",
            (model, at - RECENT, self.pause.of_last),
        ).fetchall()
        if not last or last[0][1] or sum(not ok for _, ok in last) < self.pause.failures:
            return 0.0
        failed_at = last[0][0]
        if at < failed_at + self.pause.seconds:
            return max(0.05, failed_at + self.pause.seconds - at)
        # The pause is over. One request tests the provider while the others wait for its result.
        testing = db.execute(
            "SELECT 1 FROM requests WHERE model = ? AND at > ? AND at > ?", (model, failed_at, at - WINDOW)
        ).fetchone()
        return 2.0 if testing else 0.0

    def take(self, model: str) -> float:
        """Take one slot and return 0, or return how many seconds to wait. Never oversubscribes."""
        limit = self.limits[model]
        self.offline = self.online is not None and not self.online()
        db = self._open()
        if self.offline:
            db.execute("INSERT INTO offline VALUES (?)", (self.clock(),))
            db.close()
            return OFFLINE_WAIT
        try:
            db.execute("BEGIN IMMEDIATE")
            at = self.clock()
            day = self._day(at)
            used = db.execute(
                "SELECT COUNT(*) FROM requests WHERE model = ? AND day = ?", (model, day)
            ).fetchone()[0]
            if used >= limit.per_day:
                db.execute("ROLLBACK")
                raise DailyLimitReached(
                    f"daily limit reached for {model}: {used} of {limit.per_day} requests used today. "
                    "The request was not sent. The count resets at midnight US Pacific time."
                )
            ceiling = self.ceiling if self.kind == "agent" else None
            if ceiling is not None and self._used_by_all(db, day) >= ceiling:
                db.execute("ROLLBACK")
                raise DailyLimitReached(
                    f"the call ceiling of {self.ceiling} set for today is reached. The request was not sent."
                )
            if (pause := self._paused(db, model, at)) > 0:
                db.execute("ROLLBACK")
                return pause
            recent = [
                row[0]
                for row in db.execute(
                    "SELECT at FROM requests WHERE model = ? AND at > ? ORDER BY at", (model, at - WINDOW)
                )
            ]
            if len(recent) >= limit.per_minute:
                db.execute("ROLLBACK")
                return max(0.05, recent[-limit.per_minute] + WINDOW - at)
            db.execute("INSERT INTO requests VALUES (?, ?, ?, ?)", (model, at, day, self.kind))
            db.execute("COMMIT")
            return 0.0
        finally:
            db.close()
