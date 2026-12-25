"""Many agents, a few workers.

A run is a row that waits, and a worker is a process that takes one. Usually each run gets a process of its own at
once. In a fleet there are only so many places, so somebody has to wait, and this file says who.

The queue is first come, first served. That is fair for one job each. It is not when one agent puts ten jobs in line
before the others come: then everybody waits for that one. The limit is on jobs of one agent at the same time. An agent
over it is passed over, and the next in the line goes first.
"""

import sqlite3
from collections.abc import Callable
from typing import Any

from lab import clock, events, runs
from lab.db import tx
from lab.lessons import shop
from lab.runs import Run
from lab.tools import client

Row = dict[str, Any]
MOST_PLACES = 8  # each is a process on this computer
BILLS = 4  # each job pays this many invoices, one a step
GREEDY = "Greedy"
# The supervisor starts the processes, so it alone may stop one. The server puts its method here.
signal_worker: Callable[[str, str], str] | None = None


# --- a new fleet ---


def start(conn: sqlite3.Connection, agents: int, workers: int, greedy: bool, at_most: int, pace: int = 90) -> Row:
    if not 5 <= agents <= 30:
        raise ValueError("choose 5 to 30 agents")
    if not 1 <= workers <= MOST_PLACES:
        raise ValueError(f"choose 1 to {MOST_PLACES} workers")
    if at_most < 0:
        raise ValueError("a limit is a number of jobs, or 0 for no limit")
    if busy(conn):
        raise ValueError("a fleet is at work. Stop it first, or wait until it is done")
    # One agent alone asks for many jobs, and it is the first in the line.
    names = [GREEDY] * greedy_jobs(agents) if greedy else []
    names += [f"Agent {n + 1}" for n in range(agents - bool(greedy))]
    session = runs.create_session(conn, settings={"pace_ms": pace})
    client.world(conn, session.id, "seed", {"suppliers": shop.SUPPLIERS})
    with tx(conn):  # all at once, so that no worker takes a job before the line is complete
        now = clock.real_now()
        conn.execute("INSERT INTO fleet VALUES (?, ?, ?, ?, ?)", (session.id, agents, int(greedy), at_most, now))
        for n in range(1, workers + 1):
            conn.execute("INSERT INTO fleet_place VALUES (?, ?, ?, NULL)", (session.id, n, now))
        for job, name in enumerate(names):
            first = 5001 + job * 10
            goal = " ".join(shop.pay_goal(first + n, "Dockside Paper", "5.00") for n in range(BILLS))
            checks = [shop.paid(first + n, 500) for n in range(BILLS)]
            runs.create(conn, session.id, goal, acceptance=checks, budget_limit=0.5, settings={"fleet_agent": name})
    return {"session_id": session.id}


def greedy_jobs(agents: int) -> int:
    return max(6, agents * 2 // 3)  # the Fleet page says the same number before the start


def newest(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT session_id FROM fleet ORDER BY rowid DESC LIMIT 1").fetchone()
    return row["session_id"] if row else None


def busy(conn: sqlite3.Connection) -> bool:
    open_ = "SELECT 1 FROM run JOIN fleet USING (session_id) WHERE state NOT IN ('done', 'failed', 'cancelled')"
    return conn.execute(open_).fetchone() is not None


# --- who may start: the supervisor asks before it starts a worker ---


def free_place(conn: sqlite3.Connection, session_id: str) -> int | None:
    row = conn.execute(
        "SELECT min(n) AS n FROM fleet_place AS p WHERE session_id = ? AND to_real IS NULL AND NOT EXISTS"
        " (SELECT 1 FROM fleet_shift s JOIN worker w ON w.id = s.worker_id"
        "  WHERE s.session_id = p.session_id AND s.place = p.n AND w.state != 'gone')",
        (session_id,),
    ).fetchone()
    return row["n"]


def may_start(conn: sqlite3.Connection, run: Run) -> bool:
    """True for every run that is not in a fleet."""
    fleet = conn.execute("SELECT at_most FROM fleet WHERE session_id = ?", (run.session_id,)).fetchone()
    if fleet is None:
        return True
    if free_place(conn, run.session_id) is None:
        return False
    if not fleet["at_most"]:
        return True
    working = conn.execute(
        "SELECT count(DISTINCT s.run_id) AS n FROM fleet_shift s JOIN worker w ON w.id = s.worker_id"
        " JOIN run ON run.id = s.run_id WHERE s.session_id = ? AND w.state != 'gone' AND s.run_id != ?"
        " AND json_extract(run.settings_json, '$.fleet_agent') = ?",
        (run.session_id, run.id, run.settings.get("fleet_agent")),
    ).fetchone()["n"]
    return working < fleet["at_most"]


def started(conn: sqlite3.Connection, run: Run, worker_id: str) -> None:
    place = free_place(conn, run.session_id)
    if place is not None and conn.execute("SELECT 1 FROM fleet WHERE session_id = ?", (run.session_id,)).fetchone():
        conn.execute("INSERT INTO fleet_shift VALUES (?, ?, ?, ?)", (worker_id, run.session_id, place, run.id))


# --- the buttons ---


def kill(conn: sqlite3.Connection, n: int) -> None:
    """The place is gone for good, and the process in it gets a real SIGKILL. Its job is told by nobody: the lease
    runs out, and then the job is at the front of the line again."""
    session_id = newest(conn)
    gone = conn.execute(
        "UPDATE fleet_place SET to_real = ? WHERE session_id = ? AND n = ? AND to_real IS NULL",
        (clock.real_now(), session_id, n),
    )
    if gone.rowcount == 0:
        raise ValueError(f"there is no worker {n}")
    row = conn.execute(
        "SELECT s.run_id FROM fleet_shift s JOIN worker w ON w.id = s.worker_id"
        " WHERE s.session_id = ? AND s.place = ? AND w.state = 'alive'",
        (session_id, n),
    ).fetchone()
    if row and signal_worker:
        try:
            signal_worker(row["run_id"], "kill")
        except ValueError:
            pass  # it finished its job in this very moment


def add(conn: sqlite3.Connection) -> int:
    session_id = newest(conn)
    if session_id is None or not busy(conn):
        raise ValueError("no fleet is at work")
    with tx(conn):
        rows = conn.execute("SELECT n, to_real FROM fleet_place WHERE session_id = ?", (session_id,)).fetchall()
        if sum(row["to_real"] is None for row in rows) >= MOST_PLACES:
            raise ValueError(f"{MOST_PLACES} workers are the most for one computer")
        n = max(row["n"] for row in rows) + 1
        conn.execute("INSERT INTO fleet_place VALUES (?, ?, ?, NULL)", (session_id, n, clock.real_now()))
    return n


def limit(conn: sqlite3.Connection, at_most: int) -> None:
    if at_most < 0:
        raise ValueError("a limit is a number of jobs, or 0 for no limit")
    conn.execute("UPDATE fleet SET at_most = ? WHERE session_id = ?", (at_most, newest(conn)))


def stop(conn: sqlite3.Connection) -> None:
    """Jobs that nobody began are simply over. The others are asked to settle what is under way first."""
    with tx(conn):
        for run in runs.in_session(conn, newest(conn) or ""):
            if run.state == "ready" and run.lease_gen == 0:
                words = "Cancelled before it began. Nothing was under way"
                events.emit(conn, run.session_id, "run.cancelled", words, run_id=run.id, actor="you", status="info")
                runs.change(conn, run, state="cancelled", wait_reason=words)
            elif run.state not in runs.FINAL:
                conn.execute("UPDATE run SET cancel_requested = 1 WHERE id = ?", (run.id,))
        if conn.execute(
            "SELECT 1 FROM fleet_place WHERE session_id = ? AND to_real IS NULL", (newest(conn),)
        ).fetchone() is None and busy(conn):
            add(conn)  # with no worker left, nobody could settle anything


# --- the page ---


def page(conn: sqlite3.Connection) -> Row:
    session_id = newest(conn)
    earlier = conn.execute("SELECT * FROM fleet ORDER BY rowid DESC LIMIT 6").fetchall()
    if session_id is None:
        return {"fleet": None, "earlier": [], "most": MOST_PLACES}
    fleet = dict(earlier[0])
    jobs = _jobs(conn, session_id)
    blocks = conn.execute(
        "SELECT s.place, s.worker_id AS worker, s.run_id, w.state, w.note,"
        " (SELECT at_real FROM event WHERE run_id = s.run_id AND type = 'worker.started'"
        "   AND summary LIKE 'Worker ' || s.worker_id || ' started%') AS begin,"
        " (SELECT at_real FROM event WHERE run_id = s.run_id AND type = 'worker.gone'"
        "   AND summary LIKE 'Worker ' || s.worker_id || ' %') AS end"
        " FROM fleet_shift s JOIN worker w ON w.id = s.worker_id WHERE s.session_id = ? ORDER BY s.rowid",
        (session_id,),
    ).fetchall()
    ends = [row["end"] for row in blocks if row["end"]]
    going = busy(conn)
    return {
        "fleet": fleet,
        "busy": going,
        "most": MOST_PLACES,
        "until": clock.real_now() if going or not ends else max(ends),
        "places": [
            dict(row)
            for row in conn.execute("SELECT * FROM fleet_place WHERE session_id = ? ORDER BY n", (session_id,))
        ],
        "jobs": jobs,
        "blocks": [dict(row) for row in blocks],
        "agents": agents(jobs),
        "earlier": [_short(conn, dict(row)) for row in earlier],
    }


def _jobs(conn: sqlite3.Connection, session_id: str) -> list[Row]:
    rows = conn.execute(
        "SELECT run.id, state, step, json_extract(settings_json, '$.fleet_agent') AS agent,"
        " (SELECT min(at_real) FROM event WHERE run_id = run.id AND type = 'run.created') AS came,"
        " (SELECT min(at_real) FROM event WHERE run_id = run.id AND type = 'worker.started') AS began"
        " FROM run WHERE session_id = ? ORDER BY run.rowid",
        (session_id,),
    )
    return [dict(row) for row in rows]


def agents(jobs: list[Row]) -> list[Row]:
    """How long each agent waited until its first job began. That is what a greedy one takes from the others."""
    out: dict[str, Row] = {}
    for job in jobs:
        row = out.setdefault(job["agent"], {"agent": job["agent"], "jobs": 0, "done": 0, "wait": None, "waits": False})
        row["jobs"] += 1
        row["done"] += job["state"] == "done"
        if job["began"] is not None:
            waited = job["began"] - job["came"]
            row["wait"] = waited if row["wait"] is None else min(row["wait"], waited)
        elif row["wait"] is None and job["state"] in runs.FINAL:
            row["never"] = True
    for name, row in out.items():
        if row["wait"] is None and not row.get("never"):
            came = min(job["came"] for job in jobs if job["agent"] == name)
            row["wait"], row["waits"] = clock.real_now() - came, True
    return list(out.values())


def _short(conn: sqlite3.Connection, fleet: Row) -> Row:
    """One line to compare with the others. The greedy one is left out: the question is what the rest waited."""
    jobs = _jobs(conn, fleet["session_id"])
    stopped = any(job["state"] == "cancelled" for job in jobs)  # then most never began, and their wait has no end
    waits = [a["wait"] for a in agents(jobs) if a["agent"] != GREEDY and a["wait"] is not None and not stopped]
    places = "SELECT from_real, to_real FROM fleet_place WHERE session_id = ?"
    workers = conn.execute(places, (fleet["session_id"],)).fetchall()
    # Never more than this many at once. A place that was added after a kill is not one more worker.
    at_once = max(
        sum(w["from_real"] <= now["from_real"] < (w["to_real"] or float("inf")) for w in workers) for now in workers
    )
    return {
        **fleet,
        "workers": at_once,
        "added": sum(w["from_real"] > fleet["at_real"] for w in workers),
        "killed": sum(
            w["to_real"] is not None for w in workers
        ),  # with fewer workers everybody waits longer, limit or not
        "stopped": stopped,
        "whole": all(job["state"] == "done" for job in jobs),
        "mean": sum(waits) / len(waits) if waits else None,
        "longest": max(waits, default=None),
    }
