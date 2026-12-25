"""Many cells, a few at a time, and what is kept of them.

Each cell is a process of its own (`cell.py`). When it ends, its rows are copied into the big lab under the ids they
already have, so its trace opens like any other. The verdict goes to `stress_run`.
"""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any

from lab import db, events, paths
from lab.db import tx
from lab.stress import rows
from lab.traces import table

AT_ONCE = 4  # processes that work at the same moment, at most. Inside a cell the workers take turns
PATIENCE = 180.0  # real seconds for one cell, then it is stopped
IDS, NUMBERS = 1_000, 20_000  # ids and event numbers set aside for one cell
FIRST_ID = 100_000  # far above what the lab gives out itself
KEEP = 2  # traces kept for each cell. The verdicts are kept for ever
FIRST_SEED = 7  # the seed of every other run in the lab
SIDES = ("on", "off")

# What makes up a run. Blobs are named by their content, so one that is there already is the same.
COPIED = (
    "session", "run", "journal", "event", "manifest", "dropped", "model_call", "compaction", "checkpoint", "approval",
    "evidence", "wait", "inbound", "fault", "worker", "breaker", "volume", "volume_checkpoint",
)  # fmt: skip
OF_RUN = ("journal", "event", "manifest", "model_call", "compaction", "checkpoint", "approval", "evidence", "wait",
          "inbound", "worker", "volume", "volume_checkpoint", "span", "span_mark")  # fmt: skip


@cache
def code() -> str:
    """A name for exactly this code. The commit alone would not see a change that is not committed."""
    digest = hashlib.sha256()
    for file in sorted((paths.ROOT / "lab").rglob("*")):
        if file.suffix in (".py", ".sql", ".md") and file.is_file():
            digest.update(str(file.relative_to(paths.ROOT)).encode() + file.read_bytes())
    return digest.hexdigest()[:10]


@cache
def version() -> str:
    """The commit, for people."""
    try:
        commit = _git("rev-parse", "--short", "HEAD")
        return f"{commit}, with changes" if _git("status", "--porcelain", "--", "lab") else commit
    except (OSError, subprocess.CalledProcessError):
        return f"code {code()}"  # no git here


def _git(*words: str) -> str:
    done = subprocess.run(["git", *words], cwd=paths.ROOT, capture_output=True, text=True, check=True, timeout=10)
    return done.stdout.strip()


class Job:
    """One press of the button."""

    def __init__(self, conn: sqlite3.Connection, faults: list[str], times: int = 1, at_once: int = AT_ONCE):
        for fault in faults:
            rows.find(fault)
        code(), version()  # what is on the disk now, not when the last cell ends
        self.todo: deque[tuple[str, str, int]] = deque()
        for turn in range(times):
            for fault in faults:
                for side in SIDES:
                    self.todo.append((fault, side, _next_seed(conn, fault, side) + turn))
        self.total, self.done = len(self.todo), 0
        self.batch: int = conn.execute(
            "INSERT INTO stress_batch(batch, code, planned) SELECT 1 + max("
            "(SELECT coalesce(max(batch), 0) FROM stress_run),"
            " (SELECT coalesce(max(batch), 0) FROM stress_batch)), ?, ?"
            " RETURNING batch",
            (code(), self.total),
        ).fetchone()["batch"]
        self.at_once = max(1, min(at_once, AT_ONCE))
        self.running: dict[subprocess.Popen[bytes], tuple[tuple[str, str, int], Path, float]] = {}
        self.began, self.stopping, self.over = time.time(), False, False
        self.error: str | None = None
        # Event numbers above all that exist, with room for what the lab itself writes meanwhile.
        self._event = events.last_seq(conn) + NUMBERS
        self._folder = Path(tempfile.mkdtemp(prefix="glassbox-stress-"))

    def run(self, conn: sqlite3.Connection, tell: Callable[[dict[str, Any]], None] = lambda row: None) -> None:
        """Until all is done, or somebody says stop. Whatever happens, no process stays behind."""
        try:
            while (self.todo and not self.stopping) or self.running:
                if self.stopping:
                    self._end_all()
                    break
                while self.todo and len(self.running) < self.at_once:
                    self._start(conn, self.todo.popleft())
                for process in list(self.running):
                    if process.poll() is not None:
                        cell, folder, since = self.running.pop(process)
                        tell(self._keep(conn, cell, folder, time.monotonic() - since))
                        self.done += 1
                    elif time.monotonic() - self.running[process][2] > PATIENCE:
                        _end(process)  # the next look finds it gone, and says that there is no result
                time.sleep(0.03)
        except Exception as error:
            self.error = f"{type(error).__name__}: {error}"
            raise
        finally:
            self._end_all()
            shutil.rmtree(self._folder, ignore_errors=True)
            ended = "done" if self.done == self.total else "broke" if self.error else "stopped"
            try:
                conn.execute("UPDATE stress_batch SET ended = ? WHERE batch = ?", (ended, self.batch))
            finally:
                self.over = True

    def stop(self) -> None:
        self.stopping = True

    def _start(self, conn: sqlite3.Connection, cell: tuple[str, str, int]) -> None:
        with tx(conn):
            taken = conn.execute(
                "INSERT INTO counter(name, n) VALUES ('stress', 1)"
                " ON CONFLICT(name) DO UPDATE SET n = n + 1 RETURNING n"
            ).fetchone()["n"]
        self._event += NUMBERS
        folder = self._folder / str(taken)
        folder.mkdir()
        fault, side, seed = cell
        command = [sys.executable, "-m", "lab.stress.cell", fault, side, str(seed)]
        command += [str(FIRST_ID + taken * IDS), str(self._event)]
        with (folder / "errors").open("wb") as errors:
            process = subprocess.Popen(
                command, cwd=paths.ROOT, env={**os.environ, "GLASSBOX_DATA": str(folder)}, stderr=errors,
                stdout=subprocess.DEVNULL, start_new_session=True,
            )  # fmt: skip
        self.running[process] = (cell, folder, time.monotonic())

    def _end_all(self) -> None:
        for process in self.running:
            process.terminate()  # all at once, then wait for each
        for process in self.running:
            _end(process)
        self.running.clear()

    def _keep(self, conn: sqlite3.Connection, cell: tuple[str, str, int], folder: Path, took: float) -> dict[str, Any]:
        found = folder / "result.json"
        if found.exists():
            result = json.loads(found.read_text())
        else:
            last = (folder / "errors").read_text(errors="replace").strip().splitlines()[-1:]
            result = {"ok": None, "words": f"No result: {last[0] if last else 'it was stopped'}", "session_id": None}
        fault, side, seed = cell
        row = {
            "batch": self.batch, "fault": fault, "side": side, "seed": seed, "code": code(), "version": version(),
            "at": time.time(), "seconds": round(result.get("seconds", took), 2), "ok": result["ok"],
            "words": result["words"], "steps": result.get("steps"), "asked": result.get("asked"),
            "session_id": result["session_id"], "run_id": result.get("run_id"), "step": result.get("step"),
            "facts_json": json.dumps(result.get("facts", {})),
        }  # fmt: skip
        # The trace and its verdict come together: nobody may see the runs and not know that they are a test.
        with tx(conn):
            if result["session_id"]:
                copy_in(conn, folder, result["session_id"])
            conn.execute(
                f"INSERT INTO stress_run({','.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values())
            )
        forget_old(conn, fault, side)
        shutil.rmtree(folder, ignore_errors=True)
        return row


def _end(process: subprocess.Popen[bytes]) -> None:
    """Politely first: it has workers and services of its own to stop, and one worker may be frozen."""
    process.terminate()
    try:
        process.wait(15)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def _next_seed(conn: sqlite3.Connection, fault: str, side: str) -> int:
    """A seed this code has not been tried with. The same one again would only say the same."""
    asked = "SELECT max(seed) AS n FROM stress_run WHERE code = ? AND fault = ? AND side = ?"
    last = conn.execute(asked, (code(), fault, side)).fetchone()["n"]
    return FIRST_SEED if last is None else last + 1


# --- the traces ---


def copy_in(conn: sqlite3.Connection, folder: Path, session_id: str) -> None:
    """All rows of one small lab into the big one, or none. Its ids were set aside for it before it began."""
    small, world = db.open_file(folder / "lab.db"), db.open_file(folder / "world.db")
    big_world = db.open_file(paths.world_db())
    try:
        # The disks first: a folder that no row names does no harm.
        if (folder / "volumes").exists():
            shutil.copytree(folder / "volumes", paths.data_dir() / "volumes", dirs_exist_ok=True)
        with tx(big_world):
            for name in _tables(big_world):
                _copy(world, big_world, name)
        with tx(conn):
            _copy(small, conn, "blob", "OR IGNORE")
            for name in COPIED:
                _copy(small, conn, name)
            # It has no lesson, and nobody may go on with it by accident: its world is a test that is over.
            conn.execute("UPDATE session SET lesson = NULL WHERE id = ?", (session_id,))
            conn.execute("UPDATE worker SET state = 'gone' WHERE session_id = ? AND state != 'gone'", (session_id,))
            still = (
                "UPDATE run SET pause_mode = 'paused' WHERE session_id = ? AND state IN ('ready','running','parked')"
            )
            conn.execute(still, (session_id,))
            # The table of spans follows the event numbers, and these may lie below the last one it has seen.
            for run in conn.execute("SELECT id FROM run WHERE session_id = ?", (session_id,)).fetchall():
                table.rebuild(conn, run["id"])
    finally:
        for each in (small, world, big_world):
            each.close()


def _tables(conn: sqlite3.Connection) -> list[str]:
    names = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite%'")
    return [row["name"] for row in names]


def _copy(source: sqlite3.Connection, to: sqlite3.Connection, name: str, how: str = "") -> None:
    found = source.execute(f"SELECT * FROM {name}").fetchall()
    if found:
        columns = found[0].keys()
        marks = ",".join("?" * len(columns))
        to.executemany(f"INSERT {how} INTO {name}({','.join(columns)}) VALUES ({marks})", [tuple(r) for r in found])


def forget_old(conn: sqlite3.Connection, fault: str, side: str) -> None:
    """Keep the newest traces of a cell, and the newest that failed. The verdicts stay."""
    kept = [
        row["id"]
        for row in conn.execute(
            "SELECT id FROM stress_run WHERE fault = ? AND side = ? AND session_id IS NOT NULL"
            " ORDER BY ok = 0 AND side = 'on' DESC, id DESC LIMIT ?",
            (fault, side, KEEP),
        )
    ]
    old = conn.execute(
        "SELECT id, session_id FROM stress_run WHERE fault = ? AND side = ? AND session_id IS NOT NULL"
        " AND id NOT IN (SELECT value FROM json_each(?))",
        (fault, side, json.dumps(kept)),
    ).fetchall()
    for row in old:
        remove(conn, row["session_id"])
        conn.execute("UPDATE stress_run SET session_id = NULL, run_id = NULL, step = NULL WHERE id = ?", (row["id"],))


def remove(conn: sqlite3.Connection, session_id: str) -> None:
    """One session of ours, out of both databases and off the disk. Only for sessions this file copied in."""
    ours = conn.execute("SELECT 1 FROM stress_run WHERE session_id = ?", (session_id,)).fetchone()
    if ours is None:
        raise ValueError(f"{session_id} is not a run of the stress page")
    mine = [row["id"] for row in conn.execute("SELECT id FROM run WHERE session_id = ?", (session_id,))]
    with tx(conn):
        for run in mine:
            conn.execute(
                "DELETE FROM dropped WHERE call_id IN (SELECT call_id FROM model_call WHERE run_id = ?)", (run,)
            )
            for name in OF_RUN:
                conn.execute(f"DELETE FROM {name} WHERE run_id = ?", (run,))
        conn.execute("DELETE FROM run WHERE session_id = ?", (session_id,))
        for name in ("event", "fault", "breaker"):
            conn.execute(f"DELETE FROM {name} WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM session WHERE id = ?", (session_id,))
    for run in mine:
        shutil.rmtree(paths.volume_dir(run), ignore_errors=True)
    world = db.open_file(paths.world_db())
    try:
        with tx(world):
            for name in _tables(world):
                world.execute(f"DELETE FROM {name} WHERE session_id = ?", (session_id,))
    finally:
        world.close()


# --- the one job of the server ---

_job: Job | None = None
_thread: threading.Thread | None = None
_lock = threading.Lock()


class Busy(Exception):
    """One at a time: this computer has other work too."""


def begin(conn: sqlite3.Connection, faults: list[str], times: int) -> Job:
    global _job, _thread
    with _lock:
        if _job is not None and not _job.over:
            raise Busy("it is running already")
        job = _job = Job(conn, faults, times)

        def work() -> None:
            own = db.reopen()
            try:
                job.run(own)
            finally:
                own.close()

        _thread = threading.Thread(target=work, daemon=True)
        _thread.start()
        return job


def current() -> Job | None:
    return _job


def shut_down() -> None:
    """The server is leaving. Its cells must leave first."""
    if _job is not None and _thread is not None and _thread.is_alive():
        _job.stop()
        _thread.join(30)
