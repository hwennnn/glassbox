"""What every bot module is handed: one connection, one session, and short names for the common things."""

import hashlib
import sqlite3
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any

from lab import blobs, clock, db, events
from lab.runs import Session


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class Refused(Exception):
    """A rule said no. The message says why, in words fit for the screen."""


@dataclass(frozen=True)
class Ctx:
    db: sqlite3.Connection
    session: Session
    # Where events belong when a step of a run causes them.
    run_id: str | None = None
    step: int | None = None

    @property
    def session_id(self) -> str:
        return self.session.id

    def guard(self, name: str) -> bool:
        return self.session.on(name)

    def now(self) -> float:
        return clock.now(self.db, self.session_id)

    def put(self, text: str) -> str:
        return blobs.put(self.db, text)

    def get(self, ref: str) -> str:
        return blobs.get_text(self.db, ref)

    def new_id(self, prefix: str) -> str:
        return db.new_id(self.db, prefix)

    def tx(self) -> AbstractContextManager[sqlite3.Connection]:
        """All of it or none of it. Inside a transaction that is already open, join it."""
        return db.tx(self.db)

    def emit(self, type: str, actor: str, summary: str, payload: Any = None, status: str = "ok") -> int:
        return events.emit(
            self.db,
            self.session_id,
            type,
            summary,
            run_id=self.run_id,
            step=self.step,
            actor=actor,
            status=status,
            payload=payload,
        )

    def rows(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        return [dict(row) for row in self.db.execute(sql, args)]

    def row(self, sql: str, *args: Any) -> dict[str, Any] | None:
        found = self.db.execute(sql, args).fetchone()
        return dict(found) if found else None
