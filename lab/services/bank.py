"""The bank. It takes idempotency keys, and forgets them after 24 hours.

The key, the payment and the answer are saved in one transaction. The same key with the same body
gives the first answer again; with another body it is a conflict.
"""

import json
import sqlite3
from typing import Any

from lab.blobs import hash_of
from lab.clock import DAY
from lab.db import tx
from lab.services.store import next_id

KEYS_LIVE_FOR = DAY


class Refused(Exception):
    """A clear no: nothing was done, and trying again will not help."""


def pay(
    conn: sqlite3.Connection, session: str, now: float, args: dict[str, Any], key: str | None, op_id: str | None
) -> dict[str, Any]:
    with tx(conn):
        # Real payment services do this too: a key older than a day is a new key to them.
        conn.execute("DELETE FROM idempotency WHERE session_id = ? AND at <= ?", (session, now - KEYS_LIVE_FOR))
        if key:
            seen = conn.execute(
                "SELECT args_hash, response FROM idempotency WHERE session_id = ? AND key = ?", (session, key)
            ).fetchone()
            if seen and seen["args_hash"] != hash_of(args):
                raise Refused("this key was used for a different payment")
            if seen:
                return {**json.loads(seen["response"]), "seen_before": True}
        amount = args["amount"]
        if not isinstance(amount, int) or amount <= 0:
            raise Refused("the amount must be a positive number of pence")
        taken = conn.execute(
            "UPDATE account SET balance = balance - ? WHERE session_id = ? AND balance >= ?", (amount, session, amount)
        )
        if taken.rowcount == 0:
            raise Refused("not enough money in the account")
        payment = next_id(conn, "payment", session, "P-")
        conn.execute(
            "INSERT INTO payment(session_id, id, payee, iban, amount, reference, idem_key, op_id, at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session, payment, args["payee"], args["iban"], amount, args["reference"], key, op_id, now),
        )
        answer = {"payment_id": payment, "amount": amount, "reference": args["reference"]}
        if key:
            conn.execute(
                "INSERT INTO idempotency(session_id, key, args_hash, response, at) VALUES (?, ?, ?, ?, ?)",
                (session, key, hash_of(args), json.dumps(answer), now),
            )
        return {**answer, "seen_before": False}


def refund(
    conn: sqlite3.Connection, session: str, now: float, args: dict[str, Any], key: str | None, op_id: str | None
) -> dict[str, Any]:
    """Money comes back as a row of its own. The first payment stays in the list: it did happen."""
    with tx(conn):
        conn.execute("DELETE FROM idempotency WHERE session_id = ? AND at <= ?", (session, now - KEYS_LIVE_FOR))
        seen = conn.execute(
            "SELECT args_hash, response FROM idempotency WHERE session_id = ? AND key = ?", (session, key)
        ).fetchone()
        if seen and seen["args_hash"] != hash_of(args):
            raise Refused("this key was used for something else")
        if seen:
            return {**json.loads(seen["response"]), "seen_before": True}
        paid = [p for p in lookup(conn, session, args["reference"]) if p["amount"] == args["amount"]]
        if not paid:
            raise Refused(f"there is no such payment for {args['reference']}")
        conn.execute("UPDATE account SET balance = balance + ? WHERE session_id = ?", (args["amount"], session))
        number = next_id(conn, "payment", session, "P-")
        row = (session, number, args["payee"], args["iban"], -args["amount"], f"refund of {args['reference']}")
        conn.execute(
            "INSERT INTO payment(session_id, id, payee, iban, amount, reference, idem_key, op_id, at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (*row, key, op_id, now),
        )
        answer = {"payment_id": number}
        if key:
            conn.execute(
                "INSERT INTO idempotency(session_id, key, args_hash, response, at) VALUES (?, ?, ?, ?, ?)",
                (session, key, hash_of(args), json.dumps(answer), now),
            )
        return {**answer, "seen_before": False}


def lookup(conn: sqlite3.Connection, session: str, reference: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, payee, iban, amount, reference, at FROM payment WHERE session_id = ? AND reference = ?",
        (session, reference),
    )
    return [dict(row) for row in rows]
