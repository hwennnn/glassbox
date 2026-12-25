"""Alerts: a rule in plain words, a number that a person can change, and what to do.

A look compares the rules with what the runs wrote down. It reads events and rows and changes nothing but its own
table, so an alert can never disturb a run. Something that lasts (a silent worker, an open question) is over when it
has passed. A fact (a bill, a full context) does not pass: it is over when its run has ended and somebody has seen it.
"""

import json
import sqlite3
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from lab import blobs, clock, db, events, paths, runs, settings
from lab.db import tx
from lab.stress import NOT_A_TEST

RECENT = 3600.0  # real seconds: a run that did nothing for longer is history, and rings no bell
# Paused in the middle of a step, and its worker is dead. The supervisor leaves a paused run where it is.
ABANDONED = (
    "run.state = 'running' AND run.pause_mode = 'paused'"
    " AND NOT EXISTS (SELECT 1 FROM worker w WHERE w.run_id = run.id AND w.state = 'alive')"
)
FEW = 5  # steps before a share of them says anything


@dataclass(frozen=True)
class Rule:
    id: str
    before: str  # the sentence, around the number
    after: str
    threshold: float
    low: float
    high: float
    grain: float  # how much one press of the arrow changes
    do: str
    fact: bool = False


RULES = {
    rule.id: rule
    for rule in (
        Rule("cost", "A run costs more than $", "", 0.05, 0.001, 100, 0.01,
             "Sort its steps by cost. One big step is often a cache that broke; many small ones are a loop.", True),
        Rule("twice", "The same bill is paid more than", "time", 1, 1, 10, 1,
             "The money is gone, so stop the run first. See why it paid again: often a new key for each try. Then ask"
             " for the money back.", True),
        Rule("stuck", "No progress for", "steps in a row", 3, 1, 50, 1,
             "Open the step and read what came back each time. Tell the agent what is different, or cancel the run."),
        Rule("approval", "A question waits longer than", "real minutes", 2, 0, 1440, 1,
             "Open the step and answer. The run holds no worker while it waits, so only time is lost."),
        Rule("errors", "In a run, more than", "percent of the steps went wrong", 30, 0, 100, 5,
             "Look at the red steps first. Is it the same service each time? Then the fault is there.",
             True),
        Rule("silent", "A worker does not beat for", "real seconds", 10, 1, 600, 1,
             "Wait for the lease to end: then another worker takes over. If not, kill it. The journal keeps the work."),
        Rule("context", "The context is more than", "percent full, twice in a row", 90, 10, 100, 5,
             "See what fills it. Long results belong on disk, and old steps can be squeezed earlier.", True),
    )
}  # fmt: skip


@dataclass(frozen=True)
class Finding:
    rule: str
    subject: str
    run_id: str
    session_id: str
    step: int | None
    words: str
    value: float
    at_sim: float
    at_real: float
    holds: bool = True  # False: it was true for a while, and passed before anybody looked


# --- what a person sets ---


def rules(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    changed = {row["id"]: row for row in conn.execute("SELECT * FROM alert_rule")}
    out = []
    for rule in RULES.values():
        row = changed.get(rule.id)
        now = (
            {"threshold": row["threshold"], "on": bool(row["is_on"])}
            if row
            else {"threshold": rule.threshold, "on": True}
        )
        out.append({**vars(rule), "normal": rule.threshold, **now})
    return out


def change(conn: sqlite3.Connection, rule_id: str, threshold: Any = None, on: Any = None) -> None:
    rule = RULES[rule_id]
    now = next(r for r in rules(conn) if r["id"] == rule_id)
    new = float(now["threshold"] if threshold is None else threshold)
    if not rule.low <= new <= rule.high:
        raise ValueError(f"choose a number from {rule.low:g} to {rule.high:g}")
    with tx(conn):
        is_on = int(now["on"] if on is None else bool(on))
        conn.execute("INSERT OR REPLACE INTO alert_rule VALUES (?, ?, ?)", (rule_id, new, is_on))
        settings.put(conn, "alerts_upto", "0")  # the new number is for the runs of the last hour too


def seen(conn: sqlite3.Connection, alert_id: str) -> None:
    which, values = ("", []) if alert_id == "all" else (" AND id = ?", [int(alert_id)])
    sql = f"UPDATE alert SET seen_at = ? WHERE seen_at IS NULL AND over_at IS NULL{which}"
    conn.execute(sql, (clock.real_now(), *values))


def listed(conn: sqlite3.Connection, limit: int = 100) -> list[dict[str, Any]]:
    """Fired first, then seen, then over. The newest of each at the top."""
    rows = conn.execute(
        "SELECT *, CASE WHEN over_at IS NOT NULL THEN 'over' WHEN seen_at IS NOT NULL THEN 'seen' ELSE 'fired' END"
        " AS state FROM alert ORDER BY over_at IS NOT NULL, seen_at IS NOT NULL, id DESC LIMIT ?",
        (limit,),
    )
    return [{**dict(row), "do": RULES[row["rule"]].do} for row in rows if row["rule"] in RULES]


def need(conn: sqlite3.Connection) -> int:
    """Runs that stand still without a person: a question is open, the worker of a paused run is dead, or nothing
    moves. For the count in the sidebar."""
    sql = (
        f"SELECT count(*) AS n FROM run WHERE {NOT_A_TEST}"
        f" AND (state = 'needs_you' OR ({ABANDONED}) OR (state NOT IN ('done', 'failed', 'cancelled')"
        " AND id IN (SELECT run_id FROM alert WHERE rule = 'stuck' AND over_at IS NULL)))"
    )
    return conn.execute(sql).fetchone()["n"]


def fired(conn: sqlite3.Connection) -> int:
    sql = "SELECT count(*) AS n FROM alert WHERE seen_at IS NULL AND over_at IS NULL"
    return conn.execute(sql).fetchone()["n"]


# --- one look ---


def look(conn: sqlite3.Connection) -> None:
    now = {rule["id"]: rule["threshold"] for rule in rules(conn) if rule["on"]}
    upto, newest = int(settings.get(conn, "alerts_upto") or 0), events.last_seq(conn)
    moved = [
        row["run_id"]
        for row in conn.execute(
            "SELECT DISTINCT run_id FROM event WHERE seq > ? AND seq <= ? AND run_id IS NOT NULL AND at_real > ?"
            f" AND {NOT_A_TEST}",
            (upto, newest, clock.real_now() - RECENT),
        )
    ]
    found = [f for run_id in moved for f in _of_run(conn, run_id, now)]
    found += [*_questions(conn, now), *_silent(conn, now)]
    with tx(conn):
        for f in found:
            _keep(conn, f, now[f.rule])
        holding = {(f.rule, f.subject) for f in found if f.holds}
        for row in conn.execute(
            "SELECT id, rule, subject, run_id, seen_at FROM alert WHERE over_at IS NULL"
        ).fetchall():
            looked = row["rule"] in ("approval", "silent") or row["run_id"] in moved
            passed = looked and (row["rule"], row["subject"]) not in holding
            ended = row["seen_at"] and RULES[row["rule"]].fact and runs.get(conn, row["run_id"]).state in runs.FINAL
            if passed or ended or row["rule"] not in now:
                conn.execute("UPDATE alert SET over_at = ? WHERE id = ?", (clock.real_now(), row["id"]))
        settings.put(conn, "alerts_upto", str(newest))


def _keep(conn: sqlite3.Connection, f: Finding, threshold: float) -> None:
    """New, or fired again after it was over. One that is open already only gets its newest number."""
    row = conn.execute("SELECT * FROM alert WHERE rule = ? AND subject = ?", (f.rule, f.subject)).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO alert(rule, subject, run_id, session_id, step, words, value, threshold, at_sim, at_real,"
            " over_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (f.rule, f.subject, f.run_id, f.session_id, f.step, f.words, f.value, threshold, f.at_sim, f.at_real,
             None if f.holds else clock.real_now()),
        )  # fmt: skip
    elif row["over_at"] is None:
        conn.execute("UPDATE alert SET words = ?, value = ? WHERE id = ?", (f.words, f.value, row["id"]))
    elif f.holds and not (RULES[f.rule].fact and row["seen_at"] and row["threshold"] == threshold):
        # It is true again: the worker fell silent once more, or somebody moved the number and moved it back. Only a
        # fact that was seen, by the same number, stays closed.
        conn.execute(
            "UPDATE alert SET words = ?, value = ?, step = ?, threshold = ?, seen_at = NULL, over_at = NULL"
            " WHERE id = ?",
            (f.words, f.value, f.step, threshold, row["id"]),
        )


def _of_run(conn: sqlite3.Connection, run_id: str, now: dict[str, float]) -> Iterator[Finding]:
    run = runs.get(conn, run_id)
    rows = conn.execute(
        "SELECT seq, type, step, status, summary, payload_ref, at_sim, at_real FROM event WHERE run_id = ?"
        " AND type IN ('phase.fit', 'phase.check') ORDER BY seq",
        (run_id,),
    ).fetchall()
    yield from _cost(conn, run, now)
    yield from _errors(conn, run, now)
    if "twice" in now:
        yield from _twice(conn, run, now["twice"])
    if "context" in now:
        yield from _context(conn, run, [r for r in rows if r["type"] == "phase.fit"], now["context"])
    if "stuck" in now:
        yield from _stuck(conn, run, [r for r in rows if r["type"] == "phase.check"], now["stuck"])


def _cost(conn: sqlite3.Connection, run: runs.Run, now: dict[str, float]) -> Iterator[Finding]:
    """It fires at the call that went over the line, and not at the last one."""
    if "cost" not in now:
        return
    spent, over = 0.0, None
    for call in conn.execute("SELECT step, cost, at FROM model_call WHERE run_id = ? ORDER BY rowid", (run.id,)):
        spent += call["cost"] or 0
        if over is None and spent > now["cost"]:
            over = call
    if over is not None:
        when = _real(conn, run.id, over["step"])
        words = f"Run {run.id} has cost ${spent:.4f}. It went over ${now['cost']:g} at step {over['step']}"
        yield Finding("cost", run.id, run.id, run.session_id, over["step"], words, spent, over["at"], when)


def _errors(conn: sqlite3.Connection, run: runs.Run, now: dict[str, float]) -> Iterator[Finding]:
    if "errors" not in now:
        return
    steps = conn.execute(
        "SELECT step, max(bad) AS bad, min(start) AS start FROM span WHERE run_id = ? AND name = 'step'"
        " GROUP BY step ORDER BY step",  # two workers can have had one step
        (run.id,),
    ).fetchall()
    wrong = [s for s in steps if s["bad"]]
    share = 100 * len(wrong) / len(steps) if steps else 0
    if len(steps) >= FEW and wrong and share > now["errors"]:
        last = wrong[-1]
        words = f"In run {run.id}, {len(wrong)} of {len(steps)} steps went wrong"
        when = _real(conn, run.id, last["step"])
        yield Finding("errors", run.id, run.id, run.session_id, last["step"], words, share, last["start"], when)


def _twice(conn: sqlite3.Connection, run: runs.Run, limit: float) -> Iterator[Finding]:
    """The bank is asked, not the agent. The last payment names the run, and an old one in a fork is not its own."""
    if not paths.world_db().exists():
        return
    world = sqlite3.connect(f"{paths.world_db().resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    try:
        rows = world.execute(
            "SELECT reference, amount, op_id, at FROM payment WHERE session_id = ? ORDER BY rowid", (run.session_id,)
        ).fetchall()
    finally:
        world.close()
    bills: dict[tuple[str, int], list[tuple[str, float]]] = {}
    for reference, amount, op_id, at in rows:
        bills.setdefault((reference, amount), []).append((op_id or "", at))
    for (reference, amount), paid in bills.items():
        op_id, at = paid[-1]
        if len(paid) > limit and op_id.startswith(f"{run.id}:"):
            step = int(op_id.split(":")[1])
            what = reference if amount > 0 else reference.removeprefix("refund of ")
            did = "paid" if amount > 0 else "paid back"
            words = f"Run {run.id}: {what} was {did} {len(paid)} times, £{abs(amount) / 100:,.2f} each"
            yield Finding("twice", f"{run.id}:{reference}:{amount}", run.id, run.session_id, step, words, len(paid),
                          at, _real(conn, run.id, step))  # fmt: skip


def _context(conn: sqlite3.Connection, run: runs.Run, rows: list[sqlite3.Row], limit: float) -> Iterator[Finding]:
    before = False  # was the prompt before this one over the line too?
    first: Finding | None = None
    most = 0.0
    for row in rows:
        size = blobs.get_json(conn, row["payload_ref"])
        full = 100 * size["tokens"] / size["room"]
        if full > limit and before:
            most = max(most, full)
            words = f"Run {run.id} filled its context to {most:.0f} percent, for the second time in a row at step "
            words += str(first.step if first else row["step"])
            step, sim, real = (
                (first.step, first.at_sim, first.at_real) if first else (row["step"], row["at_sim"], row["at_real"])
            )
            first = Finding("context", run.id, run.id, run.session_id, step, words, most, sim, real)
        before = full > limit
    if first:
        yield first


def _stuck(conn: sqlite3.Connection, run: runs.Run, rows: list[sqlite3.Row], limit: float) -> Iterator[Finding]:
    """The engine starts its count again after it has told the model. Here the count goes on: nothing has moved."""
    begun, idle, found = 0, 0, None
    for row in rows:
        still = json.loads(blobs.get(conn, row["payload_ref"])[1]).get("idle_steps", 0) > 0
        if still or row["summary"].lower().startswith("stuck"):
            begun = begun if idle else row["step"]
            idle += 1
            if idle >= limit:
                words = f"Run {run.id}: {idle} steps in a row brought nothing new, since step {begun}"
                found = Finding("stuck", f"{run.id}:{begun}", run.id, run.session_id, row["step"], words, idle,
                                row["at_sim"], row["at_real"])  # fmt: skip
        else:
            if found:
                yield Finding(**{**vars(found), "holds": False})
            idle, found = 0, None
    if found:
        yield Finding(**{**vars(found), "holds": run.state not in runs.FINAL})


def _questions(conn: sqlite3.Connection, now: dict[str, float]) -> Iterator[Finding]:
    from lab.monitor.numbers import waiting

    for row in waiting(conn) if "approval" in now else []:
        minutes = row["waits_real"] / 60
        if minutes > now["approval"]:
            words = f"Run {row['run_id']} has waited {_long(row['waits_real'])} for your answer"
            asked = clock.now(conn, row["session_id"]) - row["waits_sim"]
            yield Finding("approval", row["id"], row["run_id"], row["session_id"], row["step"], words, minutes, asked,
                          clock.real_now())  # fmt: skip


def _silent(conn: sqlite3.Connection, now: dict[str, float]) -> Iterator[Finding]:
    from lab.monitor.numbers import workers

    for row in workers(conn) if "silent" in now else []:
        if row["quiet"] is not None and row["quiet"] > now["silent"]:
            words = f"Worker {row['id']} on run {row['run_id']} has been silent for {_long(row['quiet'])}"
            yield Finding("silent", row["id"], row["run_id"], row["session_id"], row["step"], words, row["quiet"],
                          clock.now(conn, row["session_id"]), clock.real_now())  # fmt: skip


def _real(conn: sqlite3.Connection, run_id: str, step: int) -> float:
    sql = "SELECT max(at_real) AS at FROM event WHERE run_id = ? AND step = ?"
    return conn.execute(sql, (run_id, step)).fetchone()["at"] or clock.real_now()


def _long(seconds: float) -> str:
    return f"{seconds:.0f} real seconds" if seconds < 90 else f"{seconds / 60:.0f} real minutes"


def watch(stop: threading.Event) -> None:
    """For the server: a look each second, in a thread of its own, so that an alert fires with no page open."""
    from lab.traces import table

    conn = db.reopen()
    while not stop.wait(1.0):
        try:
            table.catch_up(conn)
            look(conn)
        except sqlite3.OperationalError:
            pass  # the file is busy. The next look finds the same
    conn.close()
