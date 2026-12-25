"""Mail and texts: two services that take no keys.

Mail keeps an outbox you can search, so "did it go?" has an answer. The text service keeps nothing you
can ask for. (Our own trace can see its table. The agent cannot, and that is the lesson.)
"""

import json
import sqlite3
from typing import Any

from lab.db import tx
from lab.services.store import next_id


def send_mail(
    conn: sqlite3.Connection, session: str, now: float, args: dict[str, Any], op_id: str | None
) -> dict[str, Any]:
    with tx(conn):
        mail = next_id(conn, "outbox", session, "O-")
        conn.execute(
            "INSERT INTO outbox(session_id, id, recipient, subject, body, reference, op_id, at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (session, mail, args["to"], args["subject"], args["body"], args["reference"], op_id, now),
        )
        _world_answers(conn, session, now, args["to"])
    return {"mail_id": mail}


def search_outbox(conn: sqlite3.Connection, session: str, reference: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, recipient, subject, reference, at FROM outbox WHERE session_id = ? AND reference = ?",
        (session, reference),
    )
    return [dict(row) for row in rows]


def send_text(
    conn: sqlite3.Connection, session: str, now: float, args: dict[str, Any], op_id: str | None
) -> dict[str, Any]:
    with tx(conn):
        text = next_id(conn, "text", session, "T-")
        conn.execute(
            "INSERT INTO text(session_id, id, recipient, body, op_id, at) VALUES (?, ?, ?, ?, ?, ?)",
            (session, text, args["to"], args["body"], op_id, now),
        )
    return {}  # no id comes back, and there is no way to ask later


def _world_answers(conn: sqlite3.Connection, session: str, now: float, recipient: str) -> None:
    """Simulated people: a mail to this address makes an answer arrive some time later."""
    row = conn.execute(
        "SELECT id, delay, inbox_json FROM reaction WHERE session_id = ? AND recipient = ? AND fired = 0 ORDER BY id",
        (session, recipient),
    ).fetchone()
    if row is None:
        return
    mail = json.loads(row["inbox_json"])
    conn.execute("UPDATE reaction SET fired = 1 WHERE session_id = ? AND id = ?", (session, row["id"]))
    conn.execute(
        "INSERT INTO inbox(session_id, id, sender, subject, body, arrives_at) VALUES (?, ?, ?, ?, ?, ?)",
        (session, next_id(conn, "inbox", session, "M"), recipient, mail["subject"], mail["body"], now + row["delay"]),
    )
