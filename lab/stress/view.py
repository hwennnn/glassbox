"""The matrix as the page and the command line show it."""

import sqlite3
from typing import Any

from lab import guards
from lab.stress import job, rows

HONEST = (
    "The bank, the mail and the model are simulated. The processes, the kills and the databases are real. A new seed"
    " changes the waiting times and some of the model’s words, not the moment of the fault."
)


def matrix(conn: sqlite3.Connection) -> dict[str, Any]:
    code = _code_shown(conn)
    table = [_row(conn, row, code) for row in rows.every()]
    return {
        "rows": table,
        "totals": _totals(table),
        "tried": _tried(conn, code),
        "job": _job(),
        "note": HONEST,
    }


def _code_shown(conn: sqlite3.Connection) -> str | None:
    """Results of one code only. This code if it was tried, else the last one that was: old results are not lost."""
    now = conn.execute("SELECT 1 FROM stress_run WHERE code = ? LIMIT 1", (job.code(),)).fetchone()
    if now:
        return job.code()
    last = conn.execute("SELECT code FROM stress_run ORDER BY id DESC LIMIT 1").fetchone()
    return last["code"] if last else None


def _row(conn: sqlite3.Connection, row: rows.Row, code: str | None) -> dict[str, Any]:
    return {
        "id": row.id, "group": row.group, "title": row.title, "what": row.what, "guard": row.guard,
        "guard_words": guards.GUARDS[row.guard], "goal": " And: ".join(t.goal for t in row.lesson.tasks),
        "known": row.known, "calm": row.calm,
        "on": _cell(conn, row.id, "on", code), "off": _cell(conn, row.id, "off", code),
    }  # fmt: skip


def _cell(conn: sqlite3.Connection, fault: str, side: str, code: str | None) -> dict[str, Any] | None:
    """The newest run speaks. But if one of them ended worse than the others, that one speaks: never hide it."""
    found = conn.execute(
        "SELECT * FROM stress_run WHERE code = ? AND fault = ? AND side = ? ORDER BY id DESC", (code, fault, side)
    ).fetchall()
    if not found:
        return None
    worst = min(found, key=lambda r: (_rank(r["ok"]), r["session_id"] is None, -r["id"]))
    tried = [
        {"seed": r["seed"], "ok": _yes(r["ok"]), "words": r["words"], "session_id": r["session_id"],
         "run_id": r["run_id"], "step": r["step"], "at": r["at"], "seconds": r["seconds"]}
        for r in found
    ]  # fmt: skip
    return {
        **{key: worst[key] for key in ("words", "steps", "asked", "session_id", "run_id", "step", "at")},
        "ok": _yes(worst["ok"]),
        "ran": len(found),
        "good": sum(r["ok"] == 1 for r in found),
        "tries": tried[:20],
    }


def _rank(ok: int | None) -> int:
    return {0: 0, None: 1, 1: 2}[ok]


def _yes(ok: int | None) -> bool | None:
    return None if ok is None else bool(ok)


def _totals(table: list[dict[str, Any]]) -> dict[str, int]:
    """A fault is survived when every run of it was."""
    ran = [r for r in table if r["on"] and r["off"]]
    return {
        "faults": len(table),
        "ran": len(ran),
        "on": sum(r["on"]["ok"] is True for r in ran),
        "off": sum(r["off"]["ok"] is True for r in ran),
        "runs": sum(r[side]["ran"] for r in table for side in job.SIDES if r[side]),
    }


def _tried(conn: sqlite3.Connection, code: str | None) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT max(at) AS at, version, sum(seconds) AS seconds FROM stress_run WHERE code = ?", (code,)
    ).fetchone()
    if row["at"] is None:
        return None
    return {"at": row["at"], "version": row["version"], "same_code": code == job.code(), "now": job.version()}


def _job() -> dict[str, Any] | None:
    now = job.current()
    if now is None:
        return None
    return {
        "running": not now.over, "stopping": now.stopping and not now.over, "stopped": now.stopping, "done": now.done,
        "total": now.total, "began": now.began, "error": now.error,
        "at_work": [{"fault": f, "side": s, "seed": n} for (f, s, n), _, _ in list(now.running.values())],
    }  # fmt: skip


def sentence(totals: dict[str, int]) -> str:
    if not totals["ran"]:
        return f"{totals['faults']} faults. None was tried yet."
    tried = (
        f"{totals['ran']} faults"
        if totals["ran"] == totals["faults"]
        else f"{totals['ran']} of {totals['faults']} faults"
    )
    return (
        f"{tried} tried. With all protections on, {totals['on']} did no harm."
        f" With one switched off, {totals['off']} did no harm."
    )
