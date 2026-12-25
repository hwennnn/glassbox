"""One simulated clock, kept in lab.db and shared by every process.

Leases, cache lifetimes, key expiry, wake-ups and approvals all ask this clock, so "asleep for two
days" takes a second. No other file may read the wall clock for a decision.

Times are seconds since 1970, in UTC. The lab starts on Friday 27 March 2026 at 08:00.
"""

import sqlite3
import time
from datetime import UTC, datetime, timedelta

from lab.db import tx

START = datetime(2026, 3, 27, 8, 0, tzinfo=UTC).timestamp()
MINUTE, HOUR, DAY = 60.0, 3600.0, 86400.0


def now(conn: sqlite3.Connection) -> float:
    row = conn.execute("SELECT now FROM clock WHERE id = 1").fetchone()
    return row["now"] if row else START


def advance(conn: sqlite3.Connection, seconds: float) -> float:
    """Move the clock forward. It never goes back."""
    if seconds < 0:
        raise ValueError("the clock only moves forward")
    with tx(conn):
        conn.execute("INSERT OR IGNORE INTO clock(id, now) VALUES (1, ?)", (START,))
        conn.execute("UPDATE clock SET now = now + ? WHERE id = 1", (seconds,))
        return now(conn)


def advance_to(conn: sqlite3.Connection, moment: float) -> float:
    with tx(conn):
        return advance(conn, max(0.0, moment - now(conn)))


def next_weekday(moment: float, weekday: int, hour: int) -> float:
    """The next given weekday (Monday is 0) at that hour, strictly after `moment`."""
    start = datetime.fromtimestamp(moment, UTC)
    day = start.replace(hour=hour, minute=0, second=0, microsecond=0)
    day += timedelta(days=(weekday - start.weekday()) % 7)
    if day <= start:
        day += timedelta(days=7)
    return day.timestamp()


def show(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).strftime("%a %d %b %H:%M:%S")


def real_now() -> float:
    """Wall time, for display next to simulated time. Never for a decision."""
    return time.time()


def pause(milliseconds: float) -> None:
    """Really wait. Only so that a person can follow, or so that two workers overlap in a lesson."""
    if milliseconds > 0:
        time.sleep(milliseconds / 1000)
