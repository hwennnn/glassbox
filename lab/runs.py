"""Sessions and runs, and the only way a run's state may change.

A run is a row in the database, not a process. Every change says which version of the row it saw and
which lease it holds. Zero rows changed means someone else owns the run now: stop.
"""

import json
import sqlite3
from dataclasses import dataclass, fields
from typing import Any

from lab import clock, events
from lab.db import new_id, tx
from lab.guards import all_on

STATES = ("ready", "running", "parked", "needs_you", "done", "failed", "cancelled")
FINAL = ("done", "failed", "cancelled")
# Dollars for one run that names no limit of its own. The longest lesson costs a quarter of it.
DEFAULT_LIMIT = 0.5


class LostRun(Exception):
    """Another worker owns this run, or it moved on. The only right thing to do is stop."""


@dataclass(frozen=True)
class Session:
    id: str
    lesson: int | None
    guards: dict[str, bool]
    model: str
    settings: dict[str, Any]
    created_at: float
    budget_limit: float | None
    budget_reserved: float
    budget_used: float

    def on(self, guard: str) -> bool:
        return self.guards[guard]


@dataclass(frozen=True)
class Run:
    id: str
    session_id: str
    agent: str
    goal: str
    acceptance_json: str
    state: str
    step: int
    version: int
    lease_owner: str | None
    lease_gen: int
    lease_expires_at: float | None
    pause_mode: str
    cancel_requested: int
    budget_limit: float
    budget_reserved: float
    budget_used: float
    budget_held: float
    wake_at: float | None
    wait_reason: str | None
    outcome: str | None  # 'taken_back': the job was not done, and everything that it did was undone
    config_version: str
    parent_run_id: str | None
    forked_at_step: int | None
    settings_json: str
    created_at: float

    @property
    def acceptance(self) -> list[dict[str, Any]]:
        return json.loads(self.acceptance_json)

    @property
    def settings(self) -> dict[str, Any]:
        return json.loads(self.settings_json)


def create_session(
    conn: sqlite3.Connection,
    lesson: int | None = None,
    guards: dict[str, bool] | None = None,
    model: str = "sim",
    settings: dict[str, Any] | None = None,
    budget_limit: float | None = None,
) -> Session:
    """`guards` names only the ones that differ from "on". `settings` are plain numbers a lesson may set."""
    with tx(conn):
        session_id = new_id(conn, "s")
        conn.execute(
            "INSERT INTO session(id, lesson, guards_json, model, settings_json, budget_limit, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                session_id,
                lesson,
                json.dumps(all_on(**(guards or {}))),
                model,
                json.dumps(settings or {}),
                budget_limit,
                clock.now(conn) - (settings or {}).get("clock_behind", 0),
            ),
        )
        # A way of a lesson can differ by a setting and have every guard on, so both are said.
        extra = ", ".join(f"{name}={value}" for name, value in (settings or {}).items())
        off = [name for name, on in all_on(**(guards or {})).items() if not on]
        events.emit(
            conn,
            session_id,
            "session.created",
            f"Session {session_id}. Guards off: {', '.join(off) or 'none'}" + (f". Settings: {extra}" if extra else ""),
        )
    return get_session(conn, session_id)


def get_session(conn: sqlite3.Connection, session_id: str) -> Session:
    row = conn.execute("SELECT * FROM session WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        raise KeyError(f"no session {session_id}")
    return Session(
        id=row["id"],
        lesson=row["lesson"],
        guards=json.loads(row["guards_json"]),
        model=row["model"],
        settings=json.loads(row["settings_json"]),
        created_at=row["created_at"],
        budget_limit=row["budget_limit"],
        budget_reserved=row["budget_reserved"],
        budget_used=row["budget_used"],
    )


def create(
    conn: sqlite3.Connection,
    session_id: str,
    goal: str,
    *,
    agent: str = "closer",
    acceptance: list[dict[str, Any]] | None = None,
    budget_limit: float = DEFAULT_LIMIT,
    config_version: str = "v1",
    settings: dict[str, Any] | None = None,
    pause_mode: str = "play",
    state: str = "ready",
    parent_run_id: str | None = None,
    forked_at_step: int | None = None,
) -> Run:
    """Save the run first; a worker picks it up later. The caller can disappear at once."""
    with tx(conn):
        run_id = new_id(conn, "r")
        conn.execute(
            "INSERT INTO run(id, session_id, agent, goal, acceptance_json, state, budget_limit, config_version,"
            " settings_json, pause_mode, parent_run_id, forked_at_step, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                session_id,
                agent,
                goal,
                json.dumps(acceptance or []),
                state,
                budget_limit,
                config_version,
                json.dumps(settings or {}),
                pause_mode,
                parent_run_id,
                forked_at_step,
                clock.now(conn, session_id),
            ),
        )
        events.emit(conn, session_id, "run.created", f"Run {run_id} saved: {goal}", run_id=run_id)
    return get(conn, run_id)


_COLUMNS = ", ".join(field.name for field in fields(Run))


def get(conn: sqlite3.Connection, run_id: str) -> Run:
    row = conn.execute(f"SELECT {_COLUMNS} FROM run WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise KeyError(f"no run {run_id}")
    return Run(**dict(row))


def in_session(conn: sqlite3.Connection, session_id: str) -> list[Run]:
    rows = conn.execute(f"SELECT {_COLUMNS} FROM run WHERE session_id = ? ORDER BY rowid", (session_id,))
    return [Run(**dict(row)) for row in rows]


def change(conn: sqlite3.Connection, run: Run, *, fenced: bool = True, **new: Any) -> Run:
    """Compare and swap. Pass the run as you last read it; get it back as it is now.

    `fenced=False` is the lesson where the check is missing and a late worker wins.
    """
    unknown = set(new) - {field.name for field in fields(Run)}
    if unknown:
        raise ValueError(f"no such column: {unknown}")
    sets = ", ".join(f"{name} = ?" for name in new)
    where, keys = "id = ?", [run.id]
    if fenced:
        where += " AND version = ? AND lease_gen = ?"
        keys += [run.version, run.lease_gen]  # type: ignore[list-item]
    with tx(conn):
        cursor = conn.execute(f"UPDATE run SET {sets}, version = version + 1 WHERE {where}", [*new.values(), *keys])
        if cursor.rowcount == 0:
            now = get(conn, run.id)
            raise LostRun(
                f"{run.id}: 0 rows changed. I hold version {run.version}, lease {run.lease_gen};"
                f" the row is at version {now.version}, lease {now.lease_gen}"
            )
        return get(conn, run.id)
