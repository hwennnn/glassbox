"""The world's database: open it, fill it, copy it."""

import json
import sqlite3
from pathlib import Path
from typing import Any

from lab import paths
from lab.db import load, open_file, tx

TABLES = (
    "account", "payment", "idempotency", "outbox", "text", "orders", "supplier", "inbox", "document", "reaction",
)  # fmt: skip


def connect() -> sqlite3.Connection:
    """Open the world's file and make its tables."""
    conn = reopen()
    load(conn, (Path(__file__).parent / "world.sql").read_text())
    return conn


def reopen() -> sqlite3.Connection:
    return open_file(paths.world_db())


def next_id(conn: sqlite3.Connection, table: str, session: str, prefix: str) -> str:
    row = conn.execute(f"SELECT count(*) AS n FROM {table} WHERE session_id = ?", (session,)).fetchone()
    return f"{prefix}{row['n'] + 1}"


def seed(conn: sqlite3.Connection, session: str, world: dict[str, Any], now: float) -> None:
    """Fill one session's world. `arrives_in` and `delay` are seconds from now."""
    with tx(conn):
        _insert(conn, "account", {"session_id": session, "balance": world.get("balance", 1_000_000)})
        for row in world.get("suppliers", []):
            _insert(conn, "supplier", {"session_id": session, **row})
        for row in world.get("orders", []):
            _insert(conn, "orders", {"session_id": session, "version": 1, "at": now, **row})
        for row in world.get("documents", []):
            _insert(conn, "document", {"session_id": session, **row})
        for row in world.get("inbox", []):
            mail = {key: value for key, value in row.items() if key != "arrives_in"}
            _insert(conn, "inbox", {"session_id": session, "arrives_at": now + row.get("arrives_in", 0), **mail})
        for number, row in enumerate(world.get("reactions", []), 1):
            _insert(
                conn,
                "reaction",
                {
                    "session_id": session,
                    "id": f"R{number}",
                    "recipient": row["recipient"],
                    "delay": row["delay"],
                    "inbox_json": json.dumps(row["mail"]),
                },
            )


def everything(conn: sqlite3.Connection, session: str) -> dict[str, list[dict[str, Any]]]:
    return {
        table: [dict(r) for r in conn.execute(f"SELECT * FROM {table} WHERE session_id = ? ORDER BY rowid", (session,))]
        for table in TABLES
    }


def snapshot(conn: sqlite3.Connection, session: str, label: str) -> None:
    """Keep a copy of this world under a label, so that a fork can start from it."""
    conn.execute(
        "INSERT OR REPLACE INTO snapshot(session_id, label, body) VALUES (?, ?, ?)",
        (session, label, json.dumps(everything(conn, session))),
    )


def restore(conn: sqlite3.Connection, session: str, label: str, to_session: str) -> None:
    """A fork gets a world of its own. It must not be able to pay from the first one's bank."""
    row = conn.execute("SELECT body FROM snapshot WHERE session_id = ? AND label = ?", (session, label)).fetchone()
    if row is None:
        raise KeyError(f"no copy of the world for {label}")
    with tx(conn):
        for table, rows in json.loads(row["body"]).items():
            conn.execute(f"DELETE FROM {table} WHERE session_id = ?", (to_session,))
            for values in rows:
                _insert(conn, table, {**values, "session_id": to_session})


def _insert(conn: sqlite3.Connection, table: str, row: dict[str, Any]) -> None:
    names = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    conn.execute(f"INSERT OR REPLACE INTO {table}({names}) VALUES ({marks})", list(row.values()))
