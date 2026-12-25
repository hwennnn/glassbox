"""GET /api/monitor: what all runs did over a stretch of time.

There are two clocks. The simulated one is what the agents live by: it jumps over three days of sleep in a second.
The real one is on your wall. The caller says which, and every bar carries the filter that shows its steps in Explore.
"""

import json
import sqlite3
from math import ceil
from typing import Any

from lab import clock, runs
from lab.monitor import alerts, stepped
from lab.stress import NOT_A_TEST
from lab.traces import explore, table

Row = dict[str, Any]
BARS = 32
FILTERS = {"sim": ("from", "to"), "real": ("real_from", "real_to")}


def monitor(conn: sqlite3.Connection, query: dict[str, str]) -> Row:
    which, seconds = query.get("clock", "sim"), float(query.get("seconds", 0))
    if which not in FILTERS:
        raise ValueError("the clock is sim or real")
    table.catch_up(conn)
    now = clock.now(conn) if which == "sim" else clock.real_now()
    begin, end = FILTERS[which]
    filters = {begin: str(now - seconds)} if seconds else {}
    where, values = explore._sql(explore.conditions(filters))
    steps = [
        dict(row)
        for row in conn.execute(
            "SELECT run_id, step, start, duration, cost, tok_in, tok_cached, bad, marks,"
            f" (SELECT at_real FROM event WHERE seq = event_seq) AS at_real FROM span{where} ORDER BY event_seq",
            values,
        )
    ]
    calls = conn.execute(
        f"SELECT count(*) AS n FROM span{where.replace(_STEPS, _CALLS)}", values
    ).fetchone()["n"]  # fmt: skip
    ran = "SELECT state AS value, count(*) AS n FROM run WHERE id IN (SELECT run_id FROM span{}) GROUP BY state"
    slow = conn.execute(
        f"SELECT run_id, session_id, step, title, duration FROM span{where} AND duration > 0"
        " ORDER BY duration DESC, event_seq LIMIT 5",
        values,
    )
    return {
        "clock": which,
        "now": {"sim": clock.now(conn), "real": clock.real_now()},
        "filter": filters,
        "runs": [dict(row) for row in conn.execute(ran.format(where), values)],
        "calls": calls,
        "total": _sums(steps),
        # The older half of the steps and the newer one, so that "is it getting worse" has an answer in words.
        "halves": [_sums(steps[: len(steps) // 2]), _sums(steps[len(steps) // 2 :])] if len(steps) >= 10 else None,
        "chart": _bars(steps, "start" if which == "sim" else "at_real", begin, end),
        "slowest": [dict(row) for row in slow],
        "guards": stepped.count(conn, where, values),
        "approvals": waiting(conn),
        "workers": workers(conn),
    }


_STEPS, _CALLS = "name = 'step'", "name IN ('model', 'summary')"


def _sums(steps: list[Row]) -> Row:
    """Each row is one try: the part that one worker had in a step. A step that two workers had is still one step."""
    tries: dict[tuple[str, int], list[Row]] = {}
    for row in steps:
        tries.setdefault((row["run_id"], row["step"]), []).append(row)
    marks = [mark for step in tries.values() for mark in {m for row in step for m in json.loads(row["marks"])}]
    took = sorted(step["duration"] for step in steps if step["duration"] is not None)
    tokens, cost = sum(s["tok_in"] for s in steps), sum(s["cost"] for s in steps)
    return {
        "steps": len(tries),
        "cost": round(cost, 6),
        "cost_per_step": round(cost / len(tries), 6) if steps else None,
        "cached_share": round(sum(s["tok_cached"] for s in steps) / tokens, 4) if tokens else None,
        "wrong": sum(any(row["bad"] for row in step) for step in tries.values()),
        "retried": marks.count("retried"),
        "taken_over": sum(_taken_over(step) for step in tries.values()),
        "squeezed": marks.count("squeezed"),
        "median": part(took, 0.5),
        "p95": part(took, 0.95),
    }


def _taken_over(step: list[Row]) -> bool:
    """Its worker was lost, and another one went on with the same step."""
    return any({"killed", "frozen"} & set(json.loads(row["marks"])) for row in step) and len(step) > 1


def part(ordered: list[float], share: float) -> float | None:
    """The smallest value that this share of all values does not exceed. Always one that was measured."""
    return ordered[max(0, ceil(share * len(ordered)) - 1)] if ordered else None


def _bars(steps: list[Row], key: str, begin: str, end: str) -> Row:
    """The same axis as in Explore: long quiet stretches are cut out, and the answer says where."""
    steps = sorted((s for s in steps if s[key] is not None), key=lambda s: s[key])
    if not steps:
        return {"width": 0, "bars": [], "cuts": []}
    times = [s[key] for s in steps]
    cuts = explore._cuts(times)
    width = explore._round_up((times[-1] - times[0] - sum(b - a for a, b in cuts)) / BARS)
    begins = [times[0], *(b for _, b in cuts)]
    groups: dict[tuple[int, int], list[Row]] = {}
    piece = 0
    for step in steps:
        while piece + 1 < len(begins) and step[key] >= begins[piece + 1]:
            piece += 1
        groups.setdefault((piece, int((step[key] - begins[piece]) // width)), []).append(step)
    bars = []
    for (p, i), inside in groups.items():
        low, high = begins[p] + i * width, begins[p] + (i + 1) * width
        bars.append(
            {"from": low, "to": high, "piece": p, "n": len(inside), "bad": sum(s["bad"] for s in inside)}
            | {"sums": _sums(inside), "filter": {begin: repr(low), end: repr(high)}}
        )
    told = [{"from": a, "to": b, "seconds": round(b - a, 3), "words": explore.titles.span_of(b - a)} for a, b in cuts]
    return {"width": width, "bars": bars, "cuts": told}


# --- now, whatever stretch was asked for ---


def waiting(conn: sqlite3.Connection) -> list[Row]:
    """Questions that nobody has answered, the oldest first, and for how long by both clocks."""
    rows = conn.execute(
        "SELECT a.id, a.kind, a.shown, a.created_at, a.expires_at, a.run_id, run.session_id, event.step, event.at_real"
        " FROM approval a JOIN run ON run.id = a.run_id"
        " JOIN event ON event.run_id = a.run_id AND event.type = 'approval.asked' AND event.summary LIKE a.id || ':%'"
        f" WHERE a.state = 'open' AND run.state = 'needs_you' AND run.{NOT_A_TEST} ORDER BY a.rowid"
    )
    return [
        {
            **{k: row[k] for k in ("id", "kind", "shown", "run_id", "session_id", "step")},
            "waits_real": clock.real_now() - row["at_real"],
            "waits_sim": clock.now(conn, row["session_id"]) - row["created_at"],
        }
        for row in rows.fetchall()
    ]


def workers(conn: sqlite3.Connection) -> list[Row]:
    """The processes that are there now, and the lease of the run each one works on."""
    rows = conn.execute(
        "SELECT w.id, w.pid, w.state, w.run_id, w.session_id, w.beat_at, run.step, run.state AS run_state,"
        " run.lease_owner, run.lease_gen, run.lease_expires_at FROM worker w JOIN run ON run.id = w.run_id"
        " WHERE w.state != 'gone' ORDER BY w.rowid"
    )
    out = []
    for row in rows.fetchall():
        holds = row["lease_owner"] == row["id"] and row["lease_expires_at"] is not None
        out.append(
            {
                **{k: row[k] for k in ("id", "pid", "state", "run_id", "session_id", "step")},
                "quiet": max(0.0, clock.real_now() - row["beat_at"]) if row["beat_at"] else None,
                # Its run is over, or another worker has it. Nothing waits for this one.
                "leftover": row["run_state"] in runs.FINAL or row["lease_owner"] not in (None, row["id"]),
                "lease": row["lease_gen"] if holds else None,
                "lease_left": row["lease_expires_at"] - clock.now(conn, row["session_id"]) if holds else None,
            }
        )
    return out


ORDER = ("needs_you", "abandoned", "broke", "stuck", "running", "ready", "parked", "failed", "done", "cancelled")


def run_list(conn: sqlite3.Connection) -> Row:
    """Every run, those that need a person first. "Stuck" is a run that works on while nothing moves (an open alert).
    "Abandoned" is paused in the middle of a step and its worker is dead: a paused run gets no new one."""
    asked = {row["run_id"]: row for row in waiting(conn)}
    stuck = {row["run_id"]: row for row in conn.execute("SELECT * FROM alert WHERE rule = 'stuck' AND over_at IS NULL")}
    broke = {row["id"] for row in conn.execute(f"SELECT id FROM run WHERE {alerts.BROKE}")}
    alone = alerts.left_alone(conn)
    left = {row["id"] for row in conn.execute(f"SELECT id FROM run WHERE {alerts.ABANDONED}")}
    rows = conn.execute(
        "SELECT run.id AS run_id, run.session_id, session.lesson, run.agent, run.goal, run.state, run.step,"
        " run.wait_reason, run.budget_used AS cost, json_extract(run.settings_json, '$.fleet_agent') AS fleet_agent"
        f" FROM run JOIN session ON session.id = run.session_id WHERE run.{NOT_A_TEST} ORDER BY run.rowid DESC"
    )
    out = []
    for row in rows.fetchall():
        run, question = dict(row), asked.get(row["run_id"])
        if run["state"] == "needs_you":
            run["why"] = question["shown"] if question else run["wait_reason"]
            run["waits_real"] = question["waits_real"] if question else None
            run["step"] = question["step"] if question and question["step"] else run["step"]
        elif run["run_id"] in left:
            run["state"], run["why"] = (
                "abandoned",
                "Paused, and its worker is dead. Open it and press Go on: another takes over",
            )
        elif run["run_id"] in broke:
            run["state"], run["why"] = "broke", run["wait_reason"]
        elif run["run_id"] in stuck and run["state"] not in runs.FINAL:
            run["state"], run["why"] = "stuck", stuck[run["run_id"]]["words"]
        else:
            run["why"] = run["wait_reason"]
        out.append(run)
    out.sort(key=lambda run: (ORDER.index(run["state"]), -(run.get("waits_real") or 0)))  # keeps newest first
    return {
        "need": sum(run["state"] in ("needs_you", "abandoned", "broke", "stuck") for run in out),
        "no_worker": alone["jobs"] if alone else 0,
        "runs": out[:200],
        "all": len(out),
    }
