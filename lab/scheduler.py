"""What may run now, who must be woken, and when time may jump.

It never does an agent's work. It only looks at rows: runs, leases, waits and the clock.
"""

import importlib
import importlib.util
import json
import sqlite3
from collections.abc import Callable

from lab import alarm, clock, events, leases, programs, runs
from lab.db import tx
from lab.policy.approvals import tell
from lab.runs import Run
from lab.tools import client


def claimable(conn: sqlite3.Connection) -> list[Run]:
    """Ready runs, and runs whose worker let its lease run out. A paused run stays where it is."""
    rows = conn.execute(
        "SELECT id FROM run WHERE pause_mode != 'paused' AND state IN ('ready', 'running') ORDER BY rowid"
    )
    found = [runs.get(conn, row["id"]) for row in rows.fetchall()]
    return [run for run in found if run.state == "ready" or leases.expired(conn, run)]


def wake_due(conn: sqlite3.Connection) -> None:
    """Timers that rang, and mail that came. The run is told why it woke."""
    programs.release_due(conn)
    alarm.ring_due(conn)
    waits = conn.execute(
        "SELECT wait.*, run.session_id FROM wait JOIN run ON run.id = wait.run_id"
        " WHERE wait.state = 'open' AND run.state = 'parked' AND wait.wake_at IS NOT NULL"
    ).fetchall()
    for wait in waits:
        now, match = clock.now(conn, wait["session_id"]), json.loads(wait["match_json"])
        words = None
        if wait["kind"] == "event":
            mail = _arrived(conn, wait["session_id"], match["sender"], wait["run_id"])
            if mail:
                words = (
                    f"WOKE: the mail {mail['id']} from {match['sender']} came. You waited because: {wait['reason']}."
                )
        if words is None and now >= wait["wake_at"]:
            words = f"WOKE: the time is over. You waited because: {wait['reason']}."
            if wait["kind"] == "event":
                words += f" No mail from {match['sender']} came."
        if words:
            _wake(conn, wait, words, quiet=match.get("quiet", False))


def _arrived(conn: sqlite3.Connection, session_id: str, sender: str, run_id: str) -> dict | None:
    """The newest mail from this sender that the run has not opened yet."""
    opened = {
        row["text"].splitlines()[0].removeprefix("MAIL ")
        for row in conn.execute("SELECT text FROM evidence WHERE run_id = ? AND source = 'inbox_read'", (run_id,))
        if row["text"]
    }
    inbox = client.ask(conn, session_id, "inbox", "list", {}) or []
    new = [mail for mail in inbox if mail["sender"] == sender and mail["id"] not in opened]
    return new[-1] if new else None


def _wake(conn: sqlite3.Connection, wait: sqlite3.Row, words: str, quiet: bool) -> None:
    with tx(conn):
        done = conn.execute("UPDATE wait SET state = 'done' WHERE id = ? AND state = 'open'", (wait["id"],))
        run = runs.get(conn, wait["run_id"])
        if done.rowcount == 0 or run.state != "parked":
            return
        if not quiet:  # quiet: the run stopped inside a step and simply goes on with it
            tell(conn, run.id, "woke", words)
        runs.change(conn, run, state="ready", wake_at=None, wait_reason=None)
        events.emit(conn, run.session_id, "run.woke", words, run_id=run.id, step=run.step, actor="scheduler")


def next_moment(conn: sqlite3.Connection, dead: set[str]) -> float | None:
    """The next time something happens by itself: a timer, a mail on its way, the end of a dead worker's lease.

    `dead` holds the runs whose worker cannot renew any more. Repeating triggers do not count: they
    never end, so jumping to them would make time run away.
    """
    now, moments = clock.now(conn), []
    rows = conn.execute(
        "SELECT run.*, wait.kind, wait.match_json, wait.wake_at AS until FROM run"
        " LEFT JOIN wait ON wait.run_id = run.id AND wait.state = 'open' WHERE run.pause_mode != 'paused'"
        # Only these can have a next moment. A run that is over may also be cleaned up while we look.
        " AND run.state IN ('running', 'parked')"
    ).fetchall()
    for row in rows:
        # Rows speak the time of their session. The lab's clock is the one that jumps.
        behind, own = clock.behind(conn, row["session_id"]), []
        settings = runs.get_session(conn, row["session_id"]).settings
        if row["state"] == "running" and row["id"] in dead:
            own.append(row["lease_expires_at"])
        elif row["state"] == "parked" and row["until"] and settings.get("auto_jump", True):
            own.append(row["until"])
            sender = json.loads(row["match_json"]).get("sender")
            if sender:
                arrival = client.ask(conn, row["session_id"], "inbox", "next", {"sender": sender})
                own += [arrival] if arrival else []
        moments += [moment + behind for moment in own if moment is not None]
    moments += programs.next_moments(conn) + alarm.next_moments(conn)
    if _has_bot():
        moments += importlib.import_module("lab.bot.triggers").next_moments(conn)
    future = [moment for moment in moments if moment > now]
    return min(future) if future else None


def bot_tick() -> Callable[[sqlite3.Connection], None] | None:
    """The bot's own triggers, if that part of the app is there."""
    return importlib.import_module("lab.bot.triggers").tick if _has_bot() else None


def _has_bot() -> bool:
    return bool(importlib.util.find_spec("lab.bot") and importlib.util.find_spec("lab.bot.triggers"))
