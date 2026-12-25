"""Who drives a run right now.

A lease is a name, a number and an end time. The number goes up at every takeover and travels with
every write. A heartbeat keeps the lease alive. It proves that the process can beat, and nothing about
whether the work moves (see lab/heal/stuck.py for that).
"""

import sqlite3
import threading

from lab import clock, db, events, freeze, runs, settings
from lab.db import tx
from lab.runs import Run


def expired(conn: sqlite3.Connection, run: Run) -> bool:
    return run.state == "running" and (run.lease_expires_at or 0) <= clock.now(conn, run.session_id)


def claim(conn: sqlite3.Connection, run_id: str, owner: str, seconds: float) -> Run | None:
    """Take the run if it is ready, or if the lease of its last owner ran out. None: not ours."""
    with tx(conn):
        run = runs.get(conn, run_id)
        now = clock.now(conn, run.session_id)
        takeover = expired(conn, run)
        if settings.stopped(conn) or not (run.state == "ready" or takeover):
            return None
        taken = runs.change(
            conn,
            run,
            state="running",
            lease_owner=owner,
            lease_gen=run.lease_gen + 1,
            lease_expires_at=now + seconds,
            wake_at=None,
            wait_reason=None,
        )
        how = f"took over from {run.lease_owner}, whose lease ran out" if takeover else "claimed the run"
        events.emit(
            conn,
            run.session_id,
            "phase.claim",
            f"{owner} {how}. Lease {taken.lease_gen}",
            run_id=run_id,
            step=run.step,
            payload={"owner": owner, "before": run.lease_owner, "lease_gen": taken.lease_gen, "takeover": takeover},
        )
    return taken


def renew(conn: sqlite3.Connection, run: Run, seconds: float) -> bool:
    """Not a change of state, so the version stays. False: the lease is no longer ours.

    A lease that is less than half used stays as it is. So the end of a lease does not hang on whether a beat came
    just before or just after the clock moved a few seconds, and a crash in a lesson ends at the same time on every
    computer, busy or not.
    """
    now = clock.now(conn, run.session_id)
    cursor = conn.execute(
        "UPDATE run SET lease_expires_at = iif(lease_expires_at > ?, lease_expires_at, ?)"
        " WHERE id = ? AND lease_gen = ? AND state = 'running'",
        (now + seconds / 2, now + seconds, run.id, run.lease_gen),
    )
    return cursor.rowcount == 1


class Heartbeat:
    """Renews the lease from a thread of its own, so that a slow call does not lose the run."""

    def __init__(self, run: Run, seconds: float):
        self.run, self.seconds = run, seconds
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._beat, daemon=True)

    def __enter__(self) -> "Heartbeat":
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join(timeout=2)

    def _beat(self) -> None:
        conn = db.reopen()
        while not self._stop.wait(0.05):
            with freeze.beating:
                if not renew(conn, self.run, self.seconds):
                    break  # someone else has it; our next write will be refused
                # A lease ends by the simulated clock, which stands still while a worker is busy. So a process that
                # hangs would never be found out by the lease alone. This says in real time: I can still beat.
                conn.execute("UPDATE worker SET beat_at = ? WHERE id = ?", (clock.real_now(), self.run.lease_owner))
        conn.close()
