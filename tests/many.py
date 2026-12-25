"""Real runs of several lessons in one lab, and a large log for tests of speed.

The large log is copies of the real runs, with new ids and later times. Nothing in it is invented: only the ids and
the clock differ from what the engine wrote.
"""

import sqlite3

from lab.db import tx
from lab.lessons import base
from lab.lessons.play import Play
from lab.supervisor import Supervisor

COPIED = ("event", "model_call", "manifest")


def play_into(supervisor: Supervisor, *chosen: tuple[int, int]) -> dict[tuple[int, int], Play]:
    """Play (lesson, variant) after (lesson, variant) in the same lab. play() of the lessons takes a new one each."""
    out = {}
    for number, variant in chosen:
        lesson = base.find(number)
        session_id, run_ids = base.start(supervisor.conn, lesson, variant=lesson.variants[variant - 1])
        out[number, variant] = Play(supervisor, lesson, session_id, run_ids)
        out[number, variant].run()
    return out


def multiply(conn: sqlite3.Connection, events: int) -> int:
    """Copy the runs that are there until the log has this many events. Returns how many it has."""
    runs = [dict(row) for row in conn.execute("SELECT * FROM run ORDER BY rowid")]
    sessions = {row["id"]: dict(row) for row in conn.execute("SELECT * FROM session")}
    rows = {
        (table, run["id"]): [
            dict(r) for r in conn.execute(f"SELECT * FROM {table} WHERE run_id = ? ORDER BY rowid", (run["id"],))
        ]
        for run in runs
        for table in COPIED
    }
    journal = {
        run["id"]: [dict(r) for r in conn.execute("SELECT * FROM journal WHERE run_id = ? ORDER BY seq", (run["id"],))]
        for run in runs
    }
    have = conn.execute("SELECT count(*) AS n FROM event").fetchone()["n"]
    copy = 0
    while have < events:
        run = runs[copy % len(runs)]
        copy += 1
        later = copy * 1800.0  # one starts every half hour
        new = {"run_id": f"{run['id']}x{copy}", "session_id": f"{run['session_id']}x{copy}"}
        with tx(conn):
            session = sessions[run["session_id"]]
            _insert(conn, "session", {**session, "id": new["session_id"], "created_at": session["created_at"] + later})
            _insert(conn, "run", {**run, "id": new["run_id"], "session_id": new["session_id"]})
            for event in rows["event", run["id"]]:
                changed = {**event, **new, "at_sim": event["at_sim"] + later}
                del changed["seq"]
                _insert(conn, "event", changed)
                have += 1
            for table in ("model_call", "manifest"):
                for row in rows[table, run["id"]]:
                    changed = {**row, "run_id": new["run_id"], "call_id": f"{row['call_id']}x{copy}"}
                    if "at" in changed:
                        changed["at"] += later
                    _insert(conn, table, changed)
            for row in journal[run["id"]]:
                op_id = row["op_id"].replace(run["id"], new["run_id"], 1)
                _insert(conn, "journal", {**row, "run_id": new["run_id"], "op_id": op_id, "at": row["at"] + later})
    return have


def _insert(conn: sqlite3.Connection, table: str, row: dict[str, object]) -> None:
    conn.execute(f"INSERT INTO {table}({','.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))
