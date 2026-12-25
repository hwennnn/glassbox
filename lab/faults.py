"""Things that go wrong on purpose, at named places.

A fault is a row: at this point, for calls like this, so many times. The worker and the services ask
for it as they pass. Taking it and counting it down is one statement, so it fires no more than asked.
"""

import json
import os
import signal
import sqlite3
from typing import Any

from lab import clock, events
from lab.db import new_id, tx

# Where a worker can be killed or frozen. See the step in docs/ARCHITECTURE.md.
CRASH_POINTS = {
    "after_claim_pause": "The worker has the lease and has done nothing yet. It freezes instead of dying.",
    "before_intent": "The decision is saved; nothing was written about the call.",
    "after_intent": "The intent is saved; the request has not left.",
    "after_last_look": "The lease and the switches were looked at just now; the request has not left. The gap.",
    "service_committed_no_reply": "The service did it and answered, but the worker died before reading the answer.",
    "reply_not_saved": "The worker read the answer and died before saving it.",
    "after_result": "The result is saved; nothing else is.",
    "mid_compaction": "The summary was written by the model but not saved.",
    "before_checkpoint": "Every call of the step is journalled; the checkpoint is not made.",
}

# What a service can do to its caller.
SERVICE_FAULTS = {
    "slow": "It works, but takes six simulated minutes.",
    "error_500": "It fails before doing anything, but the caller cannot know that.",
    "rate_limited": "It refuses politely: 429, try later. Nothing was done.",
    "says_ok_does_nothing": "It answers 200 OK and does nothing.",
    "lost_reply": "It does the work and never answers.",
    "empty_page": "The page comes without a text, and our own code does not expect that.",
}


# Parts of a match that say how, not when: kill or freeze, how slow, how long the outage lasts.
INSTRUCTIONS = ("do", "seconds", "until")


def add(
    conn: sqlite3.Connection, session_id: str, point: str, match: dict[str, Any] | None = None, times: int = 1
) -> str:
    if point not in CRASH_POINTS and point not in SERVICE_FAULTS:
        raise ValueError(f"no fault point called {point}")
    match = dict(match or {})
    if "for_seconds" in match:  # an outage: it lasts for a while, however often it is met
        match["until"] = clock.now(conn, session_id) + match.pop("for_seconds")
    with tx(conn):
        fault_id = new_id(conn, "f")
        conn.execute(
            "INSERT INTO fault(id, session_id, point, match_json, times_left) VALUES (?, ?, ?, ?, ?)",
            (fault_id, session_id, point, json.dumps(match), times),
        )
        events.emit(
            conn,
            session_id,
            "fault.armed",
            f"Armed: {point} x{times}",
            actor="you",
            status="info",
            payload={"point": point, "match": match, "times": times},
        )
    return fault_id


def take(conn: sqlite3.Connection, session_id: str, point: str, facts: dict[str, Any]) -> dict[str, Any] | None:
    """Use up one matching fault."""
    rows = conn.execute(
        "SELECT id, match_json FROM fault WHERE session_id = ? AND point = ? AND times_left > 0 ORDER BY rowid",
        (session_id, point),
    ).fetchall()
    for row in rows:
        match = json.loads(row["match_json"])
        if match.get("until", float("inf")) < clock.now(conn, session_id):
            continue
        if all(facts.get(key) == wanted for key, wanted in match.items() if key not in INSTRUCTIONS):
            taken = conn.execute(
                "UPDATE fault SET times_left = times_left - 1 WHERE id = ? AND times_left > 0", (row["id"],)
            )
            if taken.rowcount:
                return match
    return None


def pass_point(
    conn: sqlite3.Connection, session_id: str, run_id: str, step: int, worker_id: str, point: str, **facts: Any
) -> None:
    """The worker walks past a named point. If a fault waits here, the process really dies or really stops."""
    match = take(conn, session_id, point, {"step": step, "run": run_id, **facts})
    if match is None:
        return
    action = match.get("do", "freeze" if point == "after_claim_pause" else "kill")
    words = "SIGSTOP: frozen" if action == "freeze" else "SIGKILL: gone"
    events.emit(
        conn,
        session_id,
        f"fault.{action}",
        f"Worker {worker_id} at {point}. {words}",
        run_id=run_id,
        step=step,
        actor="fault",
        status="fail",
        payload={"point": point, "pid": os.getpid(), "why": CRASH_POINTS[point]},
    )
    if action == "freeze":
        conn.execute("UPDATE worker SET state = 'frozen' WHERE id = ?", (worker_id,))
        os.kill(os.getpid(), signal.SIGSTOP)
        # Execution goes on from here after SIGCONT, with everything this process still believes.
    else:
        os.kill(os.getpid(), signal.SIGKILL)
