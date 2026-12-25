"""Starts and watches the other processes: the services, and a worker for each run that can move.

A parked run has no process at all. A dead worker is not reported to its run by anyone: the lease runs out, and then
another worker may take the run. Leases end by the simulated clock, and that clock stands still while somebody works.
So the supervisor does two things a lease cannot do alone. When nobody works any more it moves the clock to the end of
the lease. And a worker that has not beaten for a while in real time no longer counts as somebody who works.

The server and the lessons use this same class.
"""

import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from functools import partial

from lab import clock, db, events, freeze, paths, runs, scheduler, settings, shelf, turns
from lab.db import new_id, tx
from lab.monitor import fleet
from lab.paths import DataInUse as DataInUse
from lab.policy import budget
from lab.runs import Run

# A run that kills every worker that touches it must not be handed out for ever.
CRASH_LIMIT = 3
GIVEN_UP = "; the run was given up"  # written behind the note of its last worker
# Real seconds without a heartbeat. Workers beat twenty times a second, also while they wait for a model.
SILENT_AFTER = 10.0


class Supervisor:
    def __init__(self, jump_after: float = 0.0, take_turns: bool = False):
        """`jump_after`: real seconds of rest before the clock may jump, so that a person sees the rest.
        `take_turns`: one worker moves at a time, so that the same lesson always tells the same story."""
        self.lock = paths.lock_data()
        self.conn = db.connect()
        self.jump_after, self.take_turns = jump_after, take_turns
        self.silent_after = SILENT_AFTER
        self.workers: dict[str, tuple[str, subprocess.Popen[bytes]]] = {}  # worker id -> run, process
        self.services: subprocess.Popen[bytes] | None = None
        self._lines: dict[str, turns.Line] = {}  # only when they take turns
        self._expired_looks: dict[str, int] = {}
        self._started: dict[str, float] = {}  # worker id -> real time, until it has beaten for the first time
        self._rest_since: float | None = None
        self._bot_tick: Callable[[sqlite3.Connection], None] | None = scheduler.bot_tick()
        self._lock = threading.RLock()
        self._silent: set[str] = set()  # workers we took for frozen, because they stopped beating
        self._bury_the_old()

    # --- processes ---

    def start_services(self) -> None:
        self.conn.execute("DELETE FROM setting WHERE key = 'services_url'")
        self.services = subprocess.Popen([sys.executable, "-m", "lab.services"], start_new_session=True)
        deadline = time.monotonic() + 15
        while settings.get(self.conn, "services_url") is None:
            if self.services.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("the services did not start")
            time.sleep(0.02)

    def _bury_the_old(self) -> None:
        """Workers of a server that was killed. They leave by themselves, but a frozen one cannot, and nobody could
        thaw it any more. A process id may have been given to a stranger since, so look at its command line first."""
        for row in self.conn.execute("SELECT id, run_id, pid FROM worker WHERE state != 'gone'").fetchall():
            look = ["ps", "-o", "command=", "-p", str(row["pid"])]
            command = subprocess.run(look, capture_output=True, text=True).stdout
            if f"lab.worker {row['run_id']} {row['id']}" in command:
                os.kill(row["pid"], signal.SIGKILL)
            note = "left behind by an earlier server"
            self.conn.execute("UPDATE worker SET state = 'gone', note = ? WHERE id = ?", (note, row["id"]))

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
            self.lock.close()

    def spawn(self, run: Run) -> str:
        worker_id = new_id(self.conn, "w-")
        # A session of its own: Ctrl-C in the terminal must reach the server only, which then stops its children.
        command = [sys.executable, "-m", "lab.worker", run.id, worker_id]
        if self.take_turns:
            line = self._lines[worker_id] = turns.Line()
            number = line.theirs.fileno()
            process = subprocess.Popen([*command, str(number)], start_new_session=True, pass_fds=[number])
            line.started()
        else:
            process = subprocess.Popen(command, start_new_session=True)
        with tx(self.conn):
            self.conn.execute(
                "INSERT INTO worker(id, session_id, run_id, pid, state, started_at) VALUES (?, ?, ?, ?, 'alive', ?)",
                (worker_id, run.session_id, run.id, process.pid, clock.now(self.conn, run.session_id)),
            )
            events.emit(
                self.conn, run.session_id, "worker.started", f"Worker {worker_id} started, process {process.pid}",
                run_id=run.id, step=run.step, actor="supervisor",
            )  # fmt: skip
        self.workers[worker_id] = (run.id, process)
        self._started[worker_id] = clock.real_now()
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
            if what == "freeze":
                freeze.other(self.conn, process.pid)  # never in the middle of a write: it would stop everybody
            else:
                os.kill(process.pid, kind)
            return worker_id

    # --- one look at everything ---

    def tick(self) -> bool:
        """Returns True if anything can still move by itself."""
        with self._lock:
            self._reap()
            self._watch_services()
            self._notice_silence()
            if settings.stopped(self.conn):
                self._give_turns()  # so that they see the switch and leave
                return self._busy()
            scheduler.wake_due(self.conn)
            if self._bot_tick:
                self._bot_tick(self.conn)
            for run in scheduler.claimable(self.conn):
                session = runs.get_session(self.conn, run.session_id)
                if self._must_queue(session, run):
                    continue
                crashes = self._crashes_in_a_row(run.id)
                if crashes and run.cancel_requested and session.settings.get("shelf"):
                    shelf.drop(self.conn, run)
                    continue
                crashes = crashes if session.on("try_budget") else 0
                if crashes >= CRASH_LIMIT:
                    self._give_up(run)
                elif crashes and shelf.wait_after_crash(self.conn, session, run, crashes):
                    continue
                elif self._needs_worker(run) and fleet.may_start(self.conn, run):
                    fleet.started(self.conn, run, self.spawn(run))
            if self._busy():
                self._rest_since = None
                self._give_turns()
                return True
            return self._jump()

    def _must_queue(self, session: runs.Session, run: Run) -> bool:
        """A lesson may have one worker and a row of jobs: the first that is not asleep goes first.

        Without that setting each run has a worker of its own.
        """
        if not session.settings.get("one_by_one"):
            return False
        others = {r["id"] for r in self.conn.execute("SELECT id FROM run WHERE session_id = ?", (session.id,))}
        if any(its != run.id and its in others and self._state(w) == "alive" for w, (its, _) in self.workers.items()):
            return True
        first = "SELECT id FROM run WHERE session_id = ? AND state IN ('ready', 'running') ORDER BY rowid LIMIT 1"
        return self.conn.execute(first, (session.id,)).fetchone()["id"] != run.id

    def _give_turns(self) -> None:
        for worker_id, line in list(self._lines.items()):
            if self._state(worker_id) == "alive":
                line.one_turn(self.workers[worker_id][1], partial(self._frozen, worker_id))

    def _frozen(self, worker_id: str) -> bool:
        return self._state(worker_id) != "alive"

    def _watch_services(self) -> None:
        """They are a process like any other, and may die. The world is in a file, so a new one knows what the old
        one did. Runs that need it meanwhile get no answer, and that is a case they know."""
        if self.services is None or self.services.poll() is None:
            return
        code = self.services.returncode
        self.start_services()
        moving = "SELECT DISTINCT session_id FROM run WHERE state IN ('ready', 'running', 'parked')"
        for row in self.conn.execute(moving).fetchall():
            words = f"The services process was gone (code {code}). A new one is up"
            events.emit(self.conn, row["session_id"], "services.restarted", words, actor="supervisor", status="fail")

    def _notice_silence(self) -> None:
        """A process that hangs is not dead, so no exit code will ever tell us."""
        for worker_id, (run_id, process) in self.workers.items():
            row = self.conn.execute("SELECT * FROM worker WHERE id = ?", (worker_id,)).fetchone()
            quiet = clock.real_now() - (row["beat_at"] or self._started[worker_id])
            if row["state"] == "alive" and quiet > self.silent_after and process.poll() is None:
                self._silent.add(worker_id)
                self.conn.execute("UPDATE worker SET state = 'frozen' WHERE id = ?", (worker_id,))
                words = f"Worker {worker_id} has not beaten for {quiet:.0f} real seconds. Its lease may run out now"
                events.emit(
                    self.conn, row["session_id"], "worker.silent", words, run_id=run_id, actor="supervisor",
                    status="fail",
                )  # fmt: skip
            elif worker_id in self._silent and quiet < self.silent_after:
                self._silent.discard(worker_id)  # it was only slow, or it was thawed
                self.conn.execute("UPDATE worker SET state = 'alive' WHERE id = ?", (worker_id,))

    def _busy(self) -> bool:
        # A worker that died since the last look still counts. The next look buries it, and only then is it
        # clear that its run has nobody.
        return any(self._state(w) == "alive" for w in self.workers)

    def _needs_worker(self, run: Run) -> bool:
        mine = [w for w, (r, _) in self.workers.items() if r == run.id and self._state(w) == "alive"]
        if mine:
            if run.state == "ready" or not all(self._has_claimed(run.id, w) for w in mine):
                # On the way in, or on the way out. A process needs a moment to start, and on a busy computer a long
                # one. The lease of the run says nothing about it, because only a claim makes a lease.
                return False
            # A big jump of the clock can make a healthy lease look old for a moment. A living worker renews
            # it within a few looks; a dead one never does.
            self._expired_looks[run.id] = self._expired_looks.get(run.id, 0) + 1
            if self._expired_looks[run.id] < 10:
                return False
        self._expired_looks.pop(run.id, None)
        return True

    def _has_claimed(self, run_id: str, worker_id: str) -> bool:
        claim = "SELECT 1 FROM event WHERE run_id = ? AND type = 'phase.claim' AND worker = ?"
        return self.conn.execute(claim, (run_id, worker_id)).fetchone() is not None

    def _crashes_in_a_row(self, run_id: str) -> int:
        """Workers that died of an error of their own since the last one that did its work and left.

        Counted from the rows, not in memory: a supervisor that starts again must not begin at nothing. Two kinds
        say nothing about the run and are passed over: a worker that was killed from outside, and one that found
        the run taken. The second also leaves with "finished", but it never touched the run.
        """
        count = 0
        for row in self.conn.execute(
            "SELECT id, note, EXISTS (SELECT 1 FROM event WHERE event.run_id = worker.run_id"
            " AND event.worker = worker.id AND type = 'worker.crashed') AS crashed"
            " FROM worker WHERE run_id = ? AND state = 'gone' ORDER BY rowid DESC",
            (run_id,),
        ):
            note = row["note"] or ""
            if note.endswith(GIVEN_UP):
                break  # these were counted before. If a person opened the run again, it gets new chances
            # The event counts too: a worker can crash while no supervisor is there to see its exit code.
            if row["crashed"] or note.startswith("crashed"):
                count += 1
            elif note == "finished" and self._has_claimed(run_id, row["id"]):
                break
        return count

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
        if runs.get_session(self.conn, run.session_id).settings.get("shelf"):
            with tx(self.conn):
                last = "SELECT max(rowid) FROM worker WHERE run_id = ?"
                self.conn.execute(f"UPDATE worker SET note = note || ? WHERE rowid = ({last})", (GIVEN_UP, run.id))
                shelf.put(self.conn, run, CRASH_LIMIT)
            return
        with tx(self.conn):
            events.emit(
                self.conn, run.session_id, "run.failed", words, run_id=run.id, step=run.step, actor="supervisor",
                status="fail",
            )  # fmt: skip
            last = "SELECT max(rowid) FROM worker WHERE run_id = ?"
            self.conn.execute(f"UPDATE worker SET note = note || ? WHERE rowid = ({last})", (GIVEN_UP, run.id))
            budget.release(self.conn, runs.get_session(self.conn, run.session_id), run)
            runs.change(self.conn, run, state="failed", wait_reason=words, lease_owner=None, lease_expires_at=None)

    def _reap(self) -> None:
        for worker_id, (run_id, process) in list(self.workers.items()):
            code = process.poll()
            if code is None:
                continue
            del self.workers[worker_id], self._started[worker_id]
            self._lines.pop(worker_id, None)
            self._silent.discard(worker_id)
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
