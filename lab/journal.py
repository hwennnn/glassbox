"""The journal: what a run was about to do, and what came of it.

Intent before every call that leaves this process, result after it. After a crash the journal is all we
trust. A result is read back, never performed again. An intent without a result means *unknown*: not
failed, and not done.
"""

import sqlite3
from dataclasses import dataclass
from typing import Any

from lab import blobs, clock, events
from lab.db import tx
from lab.runs import LostRun, Run

CLOSED = ("result", "failed", "reconciled")  # nothing more will be written about the operation


@dataclass(frozen=True)
class Entry:
    run_id: str
    seq: int
    op_id: str
    step: int
    kind: str
    tool: str | None
    phase: str
    lease_gen: int
    payload: dict[str, Any]
    event_seq: int
    at: float


def append(
    conn: sqlite3.Connection,
    run: Run,
    *,
    op_id: str,
    step: int,
    kind: str,
    phase: str,
    payload: dict[str, Any],
    event: str,
    summary: str,
    status: str = "ok",
    tool: str | None = None,
    args_hash: str | None = None,
    fenced: bool = True,
) -> Entry:
    """Write one entry and the event that shows it, together, if the lease is still ours."""
    with tx(conn):
        if fenced:
            check_lease(conn, run)
        seq = conn.execute("SELECT coalesce(max(seq), 0) + 1 AS n FROM journal WHERE run_id = ?", (run.id,)).fetchone()[
            "n"
        ]
        ref = blobs.put_json(conn, payload)
        event_seq = events.emit(
            conn,
            run.session_id,
            event,
            summary,
            run_id=run.id,
            step=step,
            status=status,
            payload={"op_id": op_id, "phase": phase, **payload},
        )
        now = clock.now(conn, run.session_id)
        conn.execute(
            "INSERT INTO journal(run_id, seq, op_id, step, kind, tool, phase, lease_gen, args_hash, payload_ref,"
            " event_seq, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (run.id, seq, op_id, step, kind, tool, phase, run.lease_gen, args_hash, ref, event_seq, now),
        )
    return Entry(run.id, seq, op_id, step, kind, tool, phase, run.lease_gen, payload, event_seq, now)


def check_lease(conn: sqlite3.Connection, run: Run) -> None:
    """The fence. It works because the store checks it, inside the same transaction as the write.

    A bank does not know our lease numbers, so this cannot stop a late payment. The key does that.
    """
    row = conn.execute("SELECT lease_gen FROM run WHERE id = ?", (run.id,)).fetchone()
    if row["lease_gen"] != run.lease_gen:
        raise LostRun(f"{run.id}: write refused, lease {run.lease_gen} < {row['lease_gen']}")


def read(conn: sqlite3.Connection, run_id: str, up_to_event: int | None = None) -> list[Entry]:
    rows = conn.execute(
        "SELECT * FROM journal WHERE run_id = ? AND (? IS NULL OR event_seq <= ?) ORDER BY seq",
        (run_id, up_to_event, up_to_event),
    )
    return [_entry(conn, row) for row in rows]


def of(conn: sqlite3.Connection, run_id: str, op_id: str) -> list[Entry]:
    rows = conn.execute("SELECT * FROM journal WHERE run_id = ? AND op_id = ? ORDER BY seq", (run_id, op_id))
    return [_entry(conn, row) for row in rows]


def _entry(conn: sqlite3.Connection, row: sqlite3.Row) -> Entry:
    return Entry(
        run_id=row["run_id"],
        seq=row["seq"],
        op_id=row["op_id"],
        step=row["step"],
        kind=row["kind"],
        tool=row["tool"],
        phase=row["phase"],
        lease_gen=row["lease_gen"],
        payload=blobs.get_json(conn, row["payload_ref"]),
        event_seq=row["event_seq"],
        at=row["at"],
    )
