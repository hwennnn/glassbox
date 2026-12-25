"""The event log: append only, and the one thing the trace on screen is made of.

An event says what happened, in one plain sentence, with a reference to the full data. It is written
in the same transaction as the change it describes, so the log and the state cannot disagree.
"""

import sqlite3
from typing import Any

from lab import blobs, clock
from lab.db import tx

# Which worker this process is, or None for the server and the services. An event says who wrote it, because a step
# that was cut by a crash has lines of two workers, and nobody can tell them apart afterwards.
_worker: str | None = None


def written_by(worker_id: str | None) -> None:
    global _worker
    _worker = worker_id


def emit(
    conn: sqlite3.Connection,
    session_id: str,
    type: str,
    summary: str,
    *,
    run_id: str | None = None,
    step: int | None = None,
    actor: str = "engine",
    status: str = "ok",
    payload: Any = None,
) -> int:
    """Append one event and return its number. status: ok | fail | skipped | unknown | info."""
    with tx(conn):
        now, wall = clock.now(conn, session_id), clock.real_now()
        ref = blobs.put_json(conn, payload) if payload is not None else None
        cursor = conn.execute(
            "INSERT INTO event(session_id, run_id, step, type, actor, status, summary, payload_ref, at_sim, at_real,"
            " worker) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, run_id, step, type, actor, status, summary, ref, now, wall, _worker),
        )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def after(conn: sqlite3.Connection, session_id: str, seq: int, limit: int = 500) -> list[dict[str, Any]]:
    """Events after `seq`. A reader that lost its connection asks again from the last number it saw."""
    rows = conn.execute(
        "SELECT * FROM event WHERE session_id = ? AND seq > ? ORDER BY seq LIMIT ?", (session_id, seq, limit)
    )
    return [dict(row) for row in rows]


def last_seq(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT max(seq) AS seq FROM event").fetchone()
    return row["seq"] or 0
