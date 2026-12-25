"""Money is set aside before a call and settled after it.

Two runs that share a budget can both look, both see enough, and both spend it. So looking and taking are
one statement: set the worst case aside if it fits, or do not start.
"""

import sqlite3

from lab.db import tx
from lab.runs import Run, Session


class NoMoney(Exception):
    pass


def reserve(conn: sqlite3.Connection, session: Session, run: Run, worst: float) -> None:
    with tx(conn):
        if not session.on("budget_reserve"):
            _look_only(conn, session, run)
            return
        for table, key in (("run", run.id), ("session", session.id)):
            taken = conn.execute(
                f"UPDATE {table} SET budget_reserved = budget_reserved + ?"
                " WHERE id = ? AND (budget_limit IS NULL OR budget_used + budget_reserved + ? <= budget_limit)",
                (worst, key, worst),
            )
            if taken.rowcount == 0:
                b = _balance(conn, table, key)
                free = b["budget_limit"] - b["budget_used"] - b["budget_reserved"]
                # Leaving the transaction by an exception also gives back what the run set aside a moment ago.
                raise NoMoney(
                    f"the {table} has ${free:.4f} free (limit ${b['budget_limit']:.4f}, used ${b['budget_used']:.4f},"
                    f" set aside ${b['budget_reserved']:.4f}); this call may cost ${worst:.4f}"
                )


def settle(conn: sqlite3.Connection, session: Session, run: Run, worst: float, real: float) -> None:
    """Pay what it cost, free the rest. After a lost reply `real` is the worst case: we may have been billed."""
    held = worst if session.on("budget_reserve") else 0.0
    for table, key in (("run", run.id), ("session", session.id)):
        conn.execute(
            f"UPDATE {table} SET budget_reserved = max(0, budget_reserved - ?), budget_used = budget_used + ?"
            " WHERE id = ?",
            (held, real, key),
        )


def _look_only(conn: sqlite3.Connection, session: Session, run: Run) -> None:
    """The mistake: look now, count later. Anyone else can look in between."""
    for table, key in (("run", run.id), ("session", session.id)):
        b = _balance(conn, table, key)
        if b["budget_limit"] is not None and b["budget_used"] >= b["budget_limit"]:
            raise NoMoney(f"the {table} has used ${b['budget_used']:.4f} of ${b['budget_limit']:.4f}")


def _balance(conn: sqlite3.Connection, table: str, key: str) -> sqlite3.Row:
    return conn.execute(
        f"SELECT budget_limit, budget_reserved, budget_used FROM {table} WHERE id = ?", (key,)
    ).fetchone()
