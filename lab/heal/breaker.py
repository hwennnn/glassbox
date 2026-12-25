"""A circuit breaker for each service, shared by all runs of a session.

Without it every call finds out for itself that a service is down, and pays for finding out. Open means:
do not call, say so at once. After a while one probe may go through.
"""

import sqlite3
from typing import Any

from lab import clock, events
from lab.db import tx
from lab.tools.base import Context


def may_call(ctx: Context, service: str, cfg: dict[str, Any]) -> bool:
    with tx(ctx.conn):
        row = _row(ctx.conn, ctx.session.id, service)
        if row["state"] == "closed":
            return True
        if row["state"] == "open" and clock.now(ctx.conn, ctx.session.id) >= row["opened_at"] + cfg["breaker_seconds"]:
            _set(ctx, service, "half_open", "one probe may go through", probe_wins=0)
            return True
        return row["state"] == "half_open"


def record(ctx: Context, service: str, fault: bool, cfg: dict[str, Any]) -> None:
    """`fault` means the service failed. A refusal of bad arguments is not a fault of the service."""
    with tx(ctx.conn):
        row = _row(ctx.conn, ctx.session.id, service)
        recent = (row["recent"] + ("x" if fault else "o"))[-cfg["breaker_window"] :]
        ctx.conn.execute(
            "UPDATE breaker SET recent = ? WHERE session_id = ? AND service = ?", (recent, ctx.session.id, service)
        )
        if row["state"] == "half_open":
            if fault:
                _set(ctx, service, "open", "the probe failed", opened_at=clock.now(ctx.conn, ctx.session.id))
            elif row["probe_wins"] + 1 >= cfg["breaker_wins"]:
                _set(ctx, service, "closed", "the probes worked", recent="", probe_wins=0)
            else:
                ctx.conn.execute(
                    "UPDATE breaker SET probe_wins = probe_wins + 1 WHERE session_id = ? AND service = ?",
                    (ctx.session.id, service),
                )
        elif (
            fault
            and row["state"] == "closed"
            and len(recent) >= cfg["breaker_min"]
            and recent.count("x") * 2 >= len(recent)
        ):
            why = f"{recent.count('x')} of the last {len(recent)} calls failed"
            _set(ctx, service, "open", why, opened_at=clock.now(ctx.conn, ctx.session.id))


def states(conn: sqlite3.Connection, session_id: str) -> list[dict[str, Any]]:
    return [dict(row) for row in conn.execute("SELECT * FROM breaker WHERE session_id = ?", (session_id,))]


def _row(conn: sqlite3.Connection, session_id: str, service: str) -> sqlite3.Row:
    conn.execute("INSERT OR IGNORE INTO breaker(session_id, service) VALUES (?, ?)", (session_id, service))
    return conn.execute("SELECT * FROM breaker WHERE session_id = ? AND service = ?", (session_id, service)).fetchone()


def _set(ctx: Context, service: str, state: str, why: str, **more: Any) -> None:
    values = {"state": state, **more}
    sets = ", ".join(f"{name} = ?" for name in values)
    ctx.conn.execute(
        f"UPDATE breaker SET {sets} WHERE session_id = ? AND service = ?", (*values.values(), ctx.session.id, service)
    )
    events.emit(
        ctx.conn,
        ctx.session.id,
        "breaker",
        f"Circuit breaker of {service}: {state.replace('_', ' ')}, because {why}",
        run_id=ctx.run.id,
        step=ctx.step,
        status="fail" if state == "open" else "ok",
        payload={"service": service, **values, "why": why},
    )
