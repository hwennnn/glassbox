"""Starts and watches the other processes: the services, and a worker for each run that can move.

A parked run has no process at all. A worker that died is not reported by anyone; its lease runs out, and
then another worker may take the run. The server and the lessons use this same class.
"""

import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable

from lab import clock, db, events, runs, scheduler, settings
from lab.db import new_id, tx
from lab.runs import Run

# A run that kills every worker that touches it must not be handed out for ever.
CRASH_LIMIT = 3


class Supervisor:
    def __init__(self, jump_after: float = 0.0):
        """`jump_after`: real seconds of rest before the clock may jump, so that a person sees the rest."""
        self.conn = db.connect()
        self.jump_after = jump_after
        self.workers: dict[str, tuple[str, subprocess.Popen[bytes]]] = {}  # worker id -> run, process
        self.services: subprocess.Popen[bytes] | None = None
        self._expired_looks: dict[str, int] = {}
        self._crashes: dict[str, int] = {}  # run -> workers in a row that died of an error of their own
        self._rest_since: float | None = None
        self._bot_tick: Callable[[sqlite3.Connection], None] | None = scheduler.bot_tick()
        self._lock = threading.RLock()

    # --- processes ---

    def start_services(self) -> None:
        self.conn.execute("DELETE FROM setting WHERE key = 'services_url'")
        self.services = subprocess.Popen([sys.executable, "-m", "lab.services"], start_new_session=True)
        deadline = time.monotonic() + 15
        while settings.get(self.conn, "services_url") is None:
            if self.services.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("the services did not start")
            time.sleep(0.02)

    def stop(self) -> None:
        """Stop only what we started, one by one, by process id."""
        with self._lock:
            for _, process in self.workers.values():
                process.kill()  # also ends a frozen one, which could not hear a polite signal
                process.wait()
            self.workers.clear()
            if self.services is not None:
                self.services.terminate()
                self.services.wait()
                self.services = None
            self.conn.close()

    def spawn(self, run: Run) -> str:
        worker_id = new_id(self.conn, "w-")
        # A session of its own: Ctrl-C in the terminal must reach the server only, which then stops its children.
        process = subprocess.Popen([sys.executable, "-m", "lab.worker", run.id, worker_id], start_new_session=True)
        with tx(self.conn):
            self.conn.execute(
                "INSERT INTO worker(id, session_id, run_id, pid, state, started_at) VALUES (?, ?, ?, ?, 'alive', ?)",
                (worker_id, run.session_id, run.id, process.pid, clock.now(self.conn)),
            )
            events.emit(
                self.conn, run.session_id, "worker.started", f"Worker {worker_id} started, process {process.pid}",
                run_id=run.id, step=run.step, actor="supervisor",
            )  # fmt: skip
        self.workers[worker_id] = (run.id, process)
        return worker_id

    def signal_worker(self, run_id: str, what: str) -> str:
        """kill, freeze or thaw the worker of a run: SIGKILL, SIGSTOP, SIGCONT to a real process."""
        with self._lock:
            state = "frozen" if what == "thaw" else "alive"
            for worker_id, (its_run, process) in reversed(self.workers.items()):
                if its_run == run_id and process.poll() is None and self._state(worker_id) == state:
                    break
            else:
                raise ValueError(f"no {state} worker on {run_id}")
            kind = {"kill": signal.SIGKILL, "freeze": signal.SIGSTOP, "thaw": signal.SIGCONT}[what]
            row = self.conn.execute("SELECT session_id FROM run WHERE id = ?", (run_id,)).fetchone()
            words = f"{kind.name} to worker {worker_id}, process {process.pid}"
            events.emit(
                self.conn, row["session_id"], f"worker.{what}", words, run_id=run_id, actor="you",
                status="fail" if what != "thaw" else "info",
            )  # fmt: skip
            if what != "kill":
                self.conn.execute(
                    "UPDATE worker SET state = ? WHERE id = ?", ("frozen" if what == "freeze" else "alive", worker_id)
                )
            os.kill(process.pid, kind)
            return worker_id

    # --- one look at everything ---

    def tick(self) -> bool:
        """Returns True if anything can still move by itself."""
        with self._lock:
            self._reap()
            if settings.stopped(self.conn):
                return self._busy()
            scheduler.wake_due(self.conn)
            if self._bot_tick:
                self._bot_tick(self.conn)
            for run in scheduler.claimable(self.conn):
                if self._crashes.get(run.id, 0) >= CRASH_LIMIT:
                    self._give_up(run)
                elif self._needs_worker(run):
                    self.spawn(run)
            if self._busy():
                self._rest_since = None
                return True
            return self._jump()

    def _busy(self) -> bool:
        # A worker that died since the last look still counts. The next look buries it, and only then is it
        # clear that its run has nobody.
        return any(self._state(w) == "alive" for w in self.workers)

    def _needs_worker(self, run: Run) -> bool:
        if any(r == run.id and self._state(w) == "alive" for w, (r, _) in self.workers.items()):
            if run.state == "ready":
                return False  # its worker is on the way in, or on the way out
            # A big jump of the clock can make a healthy lease look old for a moment. A living worker renews
            # it within a few looks; a dead one never does.
            self._expired_looks[run.id] = self._expired_looks.get(run.id, 0) + 1
            if self._expired_looks[run.id] < 10:
                return False
        self._expired_looks.pop(run.id, None)
        return True

    def _jump(self) -> bool:
        """Nothing can run. Move the clock to the next thing that will happen, if there is one."""
        dead = {
            row["id"]
            for row in self.conn.execute("SELECT id FROM run WHERE state = 'running'")
            if not any(r == row["id"] and self._state(w) == "alive" for w, (r, _) in self.workers.items())
        }
        moment = scheduler.next_moment(self.conn, dead)
        if moment is None:
            return False
        self._rest_since = self._rest_since or time.monotonic()
        if time.monotonic() - self._rest_since < self.jump_after:
            return True
        self._rest_since = None
        clock.advance_to(self.conn, moment + 0.001)
        return True

    def _give_up(self, run: Run) -> None:
        words = f"{CRASH_LIMIT} workers in a row crashed on this run. It is put aside for a person"
        with tx(self.conn):
            events.emit(
                self.conn, run.session_id, "run.failed", words, run_id=run.id, step=run.step, actor="supervisor",
                status="fail",
            )  # fmt: skip
            runs.change(self.conn, run, state="failed", wait_reason=words, lease_owner=None, lease_expires_at=None)
        del self._crashes[run.id]

    def _reap(self) -> None:
        for worker_id, (run_id, process) in list(self.workers.items()):
            code = process.poll()
            if code is None:
                continue
            del self.workers[worker_id]
            if code >= 0:  # a signal is a planned fault or a person; it says nothing about the run
                self._crashes[run_id] = self._crashes.get(run_id, 0) + 1 if code else 0
            how = f"killed by signal {-code}" if code < 0 else "finished" if code == 0 else f"crashed, code {code}"
            with tx(self.conn):
                self.conn.execute(
                    "UPDATE worker SET state = 'gone', ended_at = ?, note = ? WHERE id = ?",
                    (clock.now(self.conn), how, worker_id),
                )
                row = self.conn.execute("SELECT session_id FROM run WHERE id = ?", (run_id,)).fetchone()
                events.emit(
                    self.conn, row["session_id"], "worker.gone", f"Worker {worker_id} {how}",
                    run_id=run_id, actor="supervisor", status="ok" if code == 0 else "fail",
                )  # fmt: skip

    def _state(self, worker_id: str) -> str:
        row = self.conn.execute("SELECT state FROM worker WHERE id = ?", (worker_id,)).fetchone()
        return row["state"] if row else "gone"
