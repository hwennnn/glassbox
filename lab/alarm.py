"""An alarm that starts a run at each planned time.

Three things go wrong with alarms. Two schedulers run at once, and both ring. The machine was off at that time, and
nobody rang. And somebody guesses later what should have happened. So each planned time has a name of its own, and
that name can have one run. For the times that were missed there is a rule, and the run says which one was used.
"""

import sqlite3

from lab import clock, events, runs
from lab.db import tx
from lab.runs import Session

TIMES = 4  # a lesson must end


def start(conn: sqlite3.Connection, session: Session) -> list[str]:
    """Two schedulers, as after a deploy that forgot to stop the old one. The first time is now."""
    for name in ("A", "B"):
        conn.execute(
            "INSERT INTO alarm(session_id, scheduler, next_at) VALUES (?, ?, ?)", (session.id, name, _t0(conn, session))
        )
    ring_due(conn)
    return [run.id for run in runs.in_session(conn, session.id)]


def _t0(conn: sqlite3.Connection, session: Session) -> float:
    return conn.execute("SELECT created_at FROM session WHERE id = ?", (session.id,)).fetchone()["created_at"]


def _open(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Alarms that may still ring. Nothing rings in a lesson that you paused or stopped."""
    held = "SELECT session_id FROM run WHERE pause_mode = 'paused' OR state = 'cancelled'"
    return conn.execute(
        f"SELECT * FROM alarm WHERE next_at IS NOT NULL AND session_id NOT IN ({held}) ORDER BY next_at, scheduler"
    ).fetchall()


def ring_due(conn: sqlite3.Connection) -> None:
    for row in _open(conn):
        session = runs.get_session(conn, row["session_id"])
        t0, now = _t0(conn, session), clock.now(conn, session.id)
        off, on = (t0 + seconds for seconds in session.settings["machine_off"])
        if off <= now < on:
            continue  # nobody is there to look at the clock
        due, missed = row["next_at"], row["missed"]
        with tx(conn):
            while due is not None and due <= now:
                if off <= due < on and session.settings["missed"] == "skip":
                    missed += 1
                else:
                    _ring(conn, session, row["scheduler"], due, now - due, missed)
                    missed = 0
                due = due + clock.DAY if due + clock.DAY < t0 + TIMES * clock.DAY else None
            # In the transaction that saves the run: no crash can come between "it rang" and "the next time is".
            where = "session_id = ? AND scheduler = ?"
            conn.execute(
                f"UPDATE alarm SET next_at = ?, missed = ? WHERE {where}", (due, missed, session.id, row["scheduler"])
            )


def _ring(conn: sqlite3.Connection, session: Session, who: str, due: float, late: float, missed: int) -> None:
    """The planned time is the key, not the time on the clock: a late ring still means the same morning."""
    key = (session.id, due)
    has = conn.execute("SELECT run_id FROM alarm_run WHERE session_id = ? AND due = ?", key).fetchone()
    if has and session.on("due_key"):
        words = f"Scheduler {who} rang for {clock.show(due)} too. That time has its run already, so nothing was started"
        events.emit(conn, session.id, "alarm.kept", words, run_id=has["run_id"], actor="scheduler", status="info")
        return
    goal = session.settings["alarm_goal"].replace("DAY", clock.show(due).split()[1])
    # Each run is judged by its own job. None of them can see that there is a second one.
    run = runs.create(conn, session.id, goal, acceptance=session.settings["alarm_checks"])
    conn.execute("INSERT OR IGNORE INTO alarm_run(session_id, due, run_id) VALUES (?, ?, ?)", (*key, run.id))
    words = f"Scheduler {who} rang for {clock.show(due)}"
    words += f", {late / clock.HOUR:.0f} hours late" if late > clock.HOUR / 2 else ""
    words += f". {missed} time(s) before it were missed, and the rule is: skip them" if missed else ""
    events.emit(conn, session.id, "alarm.rang", words, run_id=run.id, actor="scheduler", status="info")


def next_moments(conn: sqlite3.Connection) -> list[float]:
    moments = []
    for row in _open(conn):
        session = runs.get_session(conn, row["session_id"])
        off, on = (_t0(conn, session) + seconds for seconds in session.settings["machine_off"])
        moment = on if off <= row["next_at"] < on else row["next_at"]
        moments.append(moment + clock.behind(conn, session.id))
    return moments
