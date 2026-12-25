"""Freezing a process without freezing everybody else.

SQLite has one write lock for the whole file. A killed process gives it back, because the system closes its files. A
stopped one keeps it: if SIGSTOP comes in the middle of a write, no other worker and no server can write until it
wakes up. That would be a different fault from the one we want to show, so a worker is stopped between two writes. For
the run this changes nothing: it still wakes up late, with everything it believed, and is refused by its lease.
"""

import os
import signal
import sqlite3
import subprocess
import threading
import time

from lab.db import tx

PATIENCE = 2.0  # real seconds until the stop must be seen

# The heartbeat writes from a thread of its own. It holds this while it does.
beating = threading.Lock()


def myself() -> None:
    """Called by a worker between two of its own writes. This waits until its heartbeat is between two as well."""
    with beating:
        os.kill(os.getpid(), signal.SIGSTOP)
        # Execution goes on from here after SIGCONT, with everything this process still believes.


def other(conn: sqlite3.Connection, pid: int) -> None:
    """Stop another process. While we hold the write lock, it cannot hold it. The stop comes a moment after the
    signal, so the lock is kept until the system says that the process stands still."""
    with tx(conn):
        os.kill(pid, signal.SIGSTOP)
        deadline = time.monotonic() + PATIENCE
        while _state(pid) not in ("T", "Z", "") and time.monotonic() < deadline:
            time.sleep(0.005)


def _state(pid: int) -> str:
    """T: stopped. Z: dead. Nothing: gone."""
    look = ["ps", "-o", "state=", "-p", str(pid)]
    return subprocess.run(look, capture_output=True, text=True).stdout.strip()[:1]
