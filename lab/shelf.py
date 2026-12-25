"""A run that kills every worker that touches it.

The fault is in the work and not in the worker, so a new worker dies of it too. Two answers: wait longer after
each crash, so that the others get their turn, and stop after a few tries. What stops goes on the shelf, with its
last error, and a person may send it again.
"""

import random
import sqlite3

from lab import blobs, clock, events, runs
from lab.db import new_id, tx
from lab.policy import approvals, budget
from lab.runs import Run, Session
from lab.tools.base import Context


def wait_after_crash(conn: sqlite3.Connection, session: Session, run: Run, crashes: int) -> bool:
    """Put the run to sleep once per crash. False: it has waited, or it need not."""
    first = session.settings.get("crash_wait", 0)
    if not first or run.state != "running":  # "ready" means that it woke from this very wait
        return False
    longest = first * 2 ** (crashes - 1)
    # Half of it is sure and half is luck: many runs that fell over the same thing do not come back together.
    seconds = longest / 2 + random.Random(f"{run.id}/{run.step}/{crashes}").uniform(0, longest / 2)
    wake_at = clock.now(conn, session.id) + seconds
    words = f"Crash {crashes}. The next try comes in {seconds:.0f} s, and others may work until then"
    with tx(conn):
        conn.execute(
            "INSERT INTO wait(id, run_id, kind, match_json, wake_at, reason) VALUES (?, ?, 'timer', ?, ?, ?)",
            (new_id(conn, "w"), run.id, blobs.canonical({"quiet": True}), wake_at, "its worker crashed"),
        )
        runs.change(
            conn, run, state="parked", wake_at=wake_at, wait_reason=words, lease_owner=None, lease_expires_at=None
        )
        events.emit(conn, session.id, "run.set_back", words, run_id=run.id, step=run.step, actor="supervisor")
    return True


def put(conn: sqlite3.Connection, run: Run, tries: int) -> None:
    """On the shelf: no worker, no clock, and everything a person needs to decide."""
    session = runs.get_session(conn, run.session_id)
    row = conn.execute(
        "SELECT summary FROM event WHERE run_id = ? AND type = 'worker.crashed' ORDER BY seq DESC", (run.id,)
    ).fetchone()
    error = row["summary"].split(" crashed: ", 1)[1] if row else "it left no word"
    shown = f"ON THE SHELF: {tries} workers crashed at step {run.step}. The last error: {error}. "
    shown += "Mend the cause first. Any answer sends the job again; to drop it, cancel the run."
    ctx = Context(conn, session, run, run.step, f"{run.id}:{run.step}:shelf")
    approvals.ask(ctx, "question", None, {"question": shown}, shown, None)
    words = f"{tries} workers in a row crashed on this run. It is on the shelf"
    runs.change(conn, run, state="needs_you", wait_reason=words, lease_owner=None, lease_expires_at=None)
    events.emit(conn, session.id, "run.shelved", words, run_id=run.id, step=run.step, actor="supervisor", status="fail")


def drop(conn: sqlite3.Connection, run: Run) -> None:
    """You said stop. A worker would settle what is under way first, but this job kills the worker that tries."""
    words = "Cancelled. Its workers crash, so nobody could settle what was under way"
    with tx(conn):
        budget.release(conn, runs.get_session(conn, run.session_id), run)
        events.emit(conn, run.session_id, "run.cancelled", words, run_id=run.id, step=run.step, actor="supervisor")
        runs.change(
            conn, run, state="cancelled", wait_reason=words, cancel_requested=0, lease_owner=None, lease_expires_at=None
        )
