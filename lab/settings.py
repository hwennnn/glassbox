"""Switches for the whole lab. The kill switch lives here, outside any run and out of the agent's reach."""

import sqlite3


def get(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM setting WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def put(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT OR REPLACE INTO setting(key, value) VALUES (?, ?)", (key, value))


def stopped(conn: sqlite3.Connection) -> bool:
    """Asked before a claim, before a wake-up and right before each try of an effect. A stopped run must not come
    back by itself. What has already left is not called back: a switch on our side cannot reach the bank."""
    return get(conn, "stopped") == "1"
