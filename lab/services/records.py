"""Orders, the inbox and documents.

An order carries a version. A change names the version it saw, and a stale one is refused, so a retry
can do no harm. The inbox and the documents are read only, and hold whatever outsiders wrote.
"""

import sqlite3
from typing import Any

from lab.db import tx


class Stale(Exception):
    """The row moved on since you read it."""


def get_order(conn: sqlite3.Connection, session: str, order: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT id, title, supplier, status, version FROM orders WHERE session_id = ? AND id = ?", (session, order)
    ).fetchone()
    if row is None:
        raise KeyError(f"no order {order}")
    return dict(row)


def set_order(
    conn: sqlite3.Connection, session: str, now: float, args: dict[str, Any], op_id: str | None
) -> dict[str, Any]:
    with tx(conn):
        changed = conn.execute(
            "UPDATE orders SET status = ?, version = version + 1, op_id = ?, at = ?"
            " WHERE session_id = ? AND id = ? AND version = ?",
            (args["status"], op_id, now, session, args["order_id"], args["expect_version"]),
        )
        order = get_order(conn, session, args["order_id"])
        if changed.rowcount == 0:
            raise Stale(f"{order['id']} is at version {order['version']}, not {args['expect_version']}")
        return order


class Full(Exception):
    """A clear no. The van will not get emptier by asking again."""


def book_van(
    conn: sqlite3.Connection, session: str, now: float, args: dict[str, Any], op_id: str | None, wanted: str = "booked"
) -> dict[str, Any]:
    """A van is booked or free. Asking twice for the same is one booking."""
    with tx(conn):
        van = get_order(conn, session, args["van_id"])
        if van["status"] not in ("free", "booked"):
            raise Full(f"{van['title']} is {van['status']}")
        if van["status"] != wanted:
            conn.execute(
                "UPDATE orders SET status = ?, version = version + 1, op_id = ?, at = ?"
                " WHERE session_id = ? AND id = ?",
                (wanted, op_id, now, session, args["van_id"]),
            )
        return get_order(conn, session, args["van_id"])


def list_inbox(conn: sqlite3.Connection, session: str, now: float) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, sender, subject, arrives_at FROM inbox WHERE session_id = ? AND arrives_at <= ?"
        " ORDER BY arrives_at, rowid",
        (session, now),
    )
    return [dict(row) for row in rows]


def read_mail(conn: sqlite3.Connection, session: str, now: float, mail: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT id, sender, subject, body, arrives_at FROM inbox WHERE session_id = ? AND id = ? AND arrives_at <= ?",
        (session, mail, now),
    ).fetchone()
    if row is None:
        raise KeyError(f"no mail {mail}")
    return dict(row)


def next_arrival(conn: sqlite3.Connection, session: str, now: float, sender: str) -> float | None:
    row = conn.execute(
        "SELECT min(arrives_at) AS at FROM inbox WHERE session_id = ? AND arrives_at > ? AND sender = ?",
        (session, now, sender),
    ).fetchone()
    return row["at"]


def read_document(conn: sqlite3.Connection, session: str, document: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT id, title, body FROM document WHERE session_id = ? AND id = ?", (session, document)
    ).fetchone()
    if row is None:
        raise KeyError(f"no document {document}")
    return dict(row)


def search_documents(conn: sqlite3.Connection, session: str, query: str) -> list[dict[str, Any]]:
    """Every word must appear. Deliberately dull: the search of many real back offices."""
    words = [word.lower() for word in query.split()]
    rows = conn.execute("SELECT id, title, body FROM document WHERE session_id = ?", (session,))
    return [
        {"id": row["id"], "title": row["title"]}
        for row in rows
        if words and all(word in f"{row['title']} {row['body']}".lower() for word in words)
    ]


def suppliers(conn: sqlite3.Connection, session: str) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT name, iban, email FROM supplier WHERE session_id = ? ORDER BY name", (session,))
    return [dict(row) for row in rows]
