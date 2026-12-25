"""The spans of all runs in one wide table, kept up to date from the event log.

The log is the truth and this is a copy in another shape (a projection). It is made again run by run: when a run has
new events, all its spans are worked out afresh and replace the old ones. That is more work than changing one row, but
there is no way for it to be half right, and an event that comes late simply makes the run new again.
"""

import json
import sqlite3

from lab import events, runs
from lab.db import tx
from lab.traces import spans
from lab.traces.spans import Span

VERSION = 3  # raise it when a span or a title is told differently, and every row is made again
AT_ONCE = 2_000  # events per transaction, so that a worker never waits long for the write lock
BAD = ("failed", "refused")
BAD_MARKS = {"killed", "frozen", "check_failed", "new_key"}  # and these, however the step ended for whoever finished it


def catch_up(conn: sqlite3.Connection) -> int:
    """Bring the table up to the newest event. Returns how many runs were told again."""
    told = 0
    while True:
        with tx(conn):
            row = conn.execute("SELECT seq, version FROM span_upto").fetchone()
            seen = row["seq"] if row and row["version"] == VERSION else 0
            newest = events.last_seq(conn)
            if seen >= newest:
                return told
            upto = min(newest, seen + AT_ONCE)
            # A number is given out under the write lock, so no event below `newest` can still be on its way.
            touched = conn.execute(
                "SELECT DISTINCT run_id FROM event WHERE seq > ? AND seq <= ? AND run_id IS NOT NULL", (seen, upto)
            ).fetchall()
            for run in touched:
                rebuild(conn, run["run_id"])
            conn.execute("INSERT OR REPLACE INTO span_upto VALUES (1, ?, ?)", (upto, VERSION))
            told += len(touched)


def rebuild(conn: sqlite3.Connection, run_id: str) -> None:
    run, found = spans.of_run(conn, run_id)
    lesson = conn.execute("SELECT lesson FROM session WHERE id = ?", (run.session_id,)).fetchone()["lesson"]
    conn.execute("DELETE FROM span WHERE run_id = ?", (run_id,))
    conn.execute("DELETE FROM span_mark WHERE run_id = ?", (run_id,))
    rows = [_row(span, run, lesson, found) for span in found]
    conn.executemany(f"INSERT INTO span VALUES ({','.join('?' * len(rows[0]))})" if rows else "SELECT 1", rows)
    conn.executemany(
        "INSERT INTO span_mark VALUES (?, ?, ?)",
        [(mark, run_id, span.id) for span in found if span.name == "step" for mark in span.marks],
    )


def _row(span: Span, run: runs.Run, lesson: int | None, found: list[Span]) -> tuple[object, ...]:
    tokens = span.tokens or {"in": 0, "cached": 0, "written": 0, "out": 0}
    words = [span.title, span.says or "", span.detail or ""]
    if span.name == "step":
        for child in found:
            if child.parent == span.id and child.name == "tool":
                words += [child.title, json.dumps(child.args, ensure_ascii=False), child.detail or ""]
    bad = span.status in BAD or bool(BAD_MARKS & set(span.marks))
    return (
        span.id, span.parent, run.id, run.session_id, lesson, run.agent, span.step, span.worker,
        span.name, span.kind, span.area, span.tool, span.title, span.says, span.detail, span.status, span.ended,
        int(bad), span.start, span.end, None if span.end is None else round(span.end - span.start, 3), span.real_ms,
        tokens["in"], tokens["cached"], tokens["written"], tokens["out"],
        tokens["cached"] / tokens["in"] if tokens["in"] else None, span.cost, json.dumps(span.marks),
        "\n".join(words).lower(), span.op_id, span.call_id, span.event_seq,
    )  # fmt: skip
