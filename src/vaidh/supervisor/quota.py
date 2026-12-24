"""Per-model minute and daily limits, shared by every process on this machine.

One small SQLite file under runs/ holds the time of each request. A slot is taken before the request
is sent, so failed requests and requests lost in a crash still count.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from vaidh.core.config import ModelLimit

RESET_ZONE = ZoneInfo("America/Los_Angeles")  # the provider's day starts at midnight Pacific time
WINDOW = 60.0


class DailyLimitReached(Exception):
    pass


class Quota:
    def __init__(
        self, path: Path, limits: dict[str, ModelLimit], clock: Callable[[], float] = time.time
    ) -> None:
        self.path = path
        self.limits = limits
        self.clock = clock
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._open() as db:
            db.execute("CREATE TABLE IF NOT EXISTS requests (model TEXT, at REAL, day TEXT)")
            db.execute("CREATE INDEX IF NOT EXISTS by_model ON requests (model, at)")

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

    def take(self, model: str) -> float:
        """Take one slot and return 0, or return how many seconds to wait. Never oversubscribes."""
        limit = self.limits[model]
        db = self._open()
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
            recent = [
                row[0]
                for row in db.execute(
                    "SELECT at FROM requests WHERE model = ? AND at > ? ORDER BY at", (model, at - WINDOW)
                )
            ]
            if len(recent) >= limit.per_minute:
                db.execute("ROLLBACK")
                return max(0.05, recent[-limit.per_minute] + WINDOW - at)
            db.execute("INSERT INTO requests VALUES (?, ?, ?)", (model, at, day))
            db.execute("COMMIT")
            return 0.0
        finally:
            db.close()
