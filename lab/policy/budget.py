"""Money is set aside before a call and settled after it.

Two runs that share a budget can both look, both see enough, and both spend it. So looking and taking are
one statement: set the worst case aside if it fits, or do not start.

Two levels. A run takes its whole ceiling out of the shared money before its first call, so it is refused at
the start and not halfway. Inside that ceiling each call sets its own worst case aside.
"""

import sqlite3

from lab.db import tx
from lab.runs import Run, Session


class NoMoney(Exception):
    pass


def reserve(conn: sqlite3.Connection, session: Session, run: Run, worst: float) -> None:
    with tx(conn):
        if not session.on("budget_reserve"):
            _look_only(conn, session, run, worst)
            return
        _hold(conn, session, run)
        taken = conn.execute(
            "UPDATE run SET budget_reserved = budget_reserved + ?"
            " WHERE id = ? AND budget_used + budget_reserved + ? <= budget_limit",
            (worst, run.id, worst),
        )
        if taken.rowcount == 0:
            raise NoMoney(f"{_words(conn, 'run', run.id)}; this call may cost ${worst:.4f}")


def _hold(conn: sqlite3.Connection, session: Session, run: Run) -> None:
    """Once per run, and only where money is shared."""
    mine = _balance(conn, "run", run.id)  # read now: the owner may have changed the limit since the step began
    if session.budget_limit is None or mine["budget_held"] > 0:
        return
    ceiling = mine["budget_limit"]
    taken = conn.execute(
        "UPDATE session SET budget_reserved = budget_reserved + ?"
        " WHERE id = ? AND budget_used + budget_reserved + ? <= budget_limit",
        (ceiling, session.id, ceiling),
    )
    if taken.rowcount == 0:
        raise NoMoney(f"{_words(conn, 'session', session.id)}; this run may cost ${ceiling:.4f}")
    conn.execute("UPDATE run SET budget_held = ? WHERE id = ?", (ceiling, run.id))


def settle(conn: sqlite3.Connection, session: Session, run: Run, worst: float, real: float) -> None:
    """Pay what it cost, free the rest. After a lost reply `real` is the worst case: we may have been billed."""
    reserved = worst if session.on("budget_reserve") else 0.0
    spent_of_held = min(real, _balance(conn, "run", run.id)["budget_held"])
    conn.execute(
        "UPDATE run SET budget_reserved = max(0, budget_reserved - ?), budget_used = budget_used + ?,"
        " budget_held = budget_held - ? WHERE id = ?",
        (reserved, real, spent_of_held, run.id),
    )
    conn.execute(
        "UPDATE session SET budget_reserved = max(0, budget_reserved - ?), budget_used = budget_used + ? WHERE id = ?",
        (spent_of_held, real, session.id),
    )


def release(conn: sqlite3.Connection, session: Session, run: Run) -> None:
    """The run is over: what it held and did not spend goes back to the others."""
    held = _balance(conn, "run", run.id)["budget_held"]
    conn.execute("UPDATE session SET budget_reserved = max(0, budget_reserved - ?) WHERE id = ?", (held, session.id))
    conn.execute("UPDATE run SET budget_held = 0 WHERE id = ?", (run.id,))


def _look_only(conn: sqlite3.Connection, session: Session, run: Run, worst: float) -> None:
    """The mistake: look now, count later. The sums are the same as in the careful way, and both looks are right when
    they are made. But nothing is taken, so whoever looks in between sees the same money again."""
    purse, mine = _balance(conn, "session", session.id), _balance(conn, "run", run.id)
    # As with _hold: once per run, at its first call, and only where money is shared.
    looks = mine["budget_used"] == 0 and purse["budget_limit"] is not None
    if looks and purse["budget_used"] + mine["budget_limit"] > purse["budget_limit"]:
        raise NoMoney(f"{_words(conn, 'session', session.id)}; this run may cost ${mine['budget_limit']:.4f}")
    if mine["budget_used"] + worst > mine["budget_limit"]:
        raise NoMoney(f"{_words(conn, 'run', run.id)}; this call may cost ${worst:.4f}")


def _words(conn: sqlite3.Connection, table: str, key: str) -> str:
    b = _balance(conn, table, key)
    free = b["budget_limit"] - b["budget_used"] - b["budget_reserved"]
    return (
        f"the {table} has ${free:.4f} free (limit ${b['budget_limit']:.4f}, used ${b['budget_used']:.4f},"
        f" set aside ${b['budget_reserved']:.4f})"
    )


def _balance(conn: sqlite3.Connection, table: str, key: str) -> sqlite3.Row:
    return conn.execute(f"SELECT * FROM {table} WHERE id = ?", (key,)).fetchone()
