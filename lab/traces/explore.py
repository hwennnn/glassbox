"""GET /api/explore: steps over all sessions. Find some, count them, draw them over time.

Everything the page shows comes from one list of conditions, so the table, the counts and the bars cannot disagree.
"""

import json
import sqlite3
from typing import Any

from lab.monitor import stepped
from lab.stress import NOT_A_TEST
from lab.traces import table, titles

Row = dict[str, Any]
Condition = tuple[str, str, list[Any]]  # which filter it is from, the SQL, its values

# filter: the column. More than one value means "any of these".
ONE_OF = {"kind": "area", "lesson": "lesson", "run": "run_id", "session": "session_id", "worker": "worker",
          "status": "status", "tool": "tool"}  # fmt: skip
# filter: the condition. Each takes a number.
NUMBERS = {
    "cost_over": "cost > ?",
    "cost_under": "cost < ?",
    "cached_over": "cached_share > ?",
    "cached_under": "cached_share < ?",  # a step that sent nothing has no share, and is not in the answer
    "tokens_over": "tok_in > ?",
    "took_over": "duration > ?",
    "wrong": "bad = ?",  # 1: what the red bars and the total count
    "from": "start >= ?",
    "to": "start < ?",
    # The same by the clock on your wall. Events are numbered in the order they were written.
    "real_from": "event_seq IN (SELECT seq FROM event WHERE at_real >= ?)",
    "real_to": "event_seq IN (SELECT seq FROM event WHERE at_real < ?)",
}
SORTS = {"when": "start", "took": "duration", "tokens": "tok_in", "cached": "cached_share", "cost": "cost"}
FACETS = {"happened": "mark", "kind": "area", "lesson": "lesson", "status": "status"}
HAPPENED = {
    "killed": "Worker killed", "frozen": "Worker frozen", "retried": "Retried", "asked": "Asked a person",
    "squeezed": "Memory squeezed", "cache_broke": "Cache broke", "slept": "Slept", "unknown": "Nobody knew",
    "recovered": "Recovered", "new_key": "Sent again with a new key",
    "refused": "Refused", "spilled": "Spilled to disk", "check_failed": "The check said no",
}  # fmt: skip
SHOWN = (
    "id, run_id, session_id, lesson, agent, step, worker, start, end, duration, title, says, detail, kind, area, tool,"
    " status, ended, marks, tok_in, tok_cached, tok_written, tok_out, cached_share, cost, event_seq"
)
BARS = 60


def explore(conn: sqlite3.Connection, query: dict[str, str]) -> Row:
    table.catch_up(conn)
    unknown = set(query) - {*ONE_OF, *NUMBERS, "q", "happened", "guard", "sort", "order", "limit", "after"}
    if unknown:
        raise ValueError(f"no filter called {', '.join(sorted(unknown))}")
    where = conditions(query)
    rows, after = _page(conn, where, query)
    sums = _one(
        conn,
        "SELECT count(*) AS steps, count(DISTINCT run_id || '/' || step) AS whole_steps,"
        " count(DISTINCT CASE WHEN bad THEN run_id || '/' || step END) AS whole_bad,"
        " count(DISTINCT run_id) AS runs, coalesce(sum(cost), 0) AS cost,"
        " coalesce(sum(tok_in), 0) AS tok_in, coalesce(sum(tok_cached), 0) AS tok_cached,"
        " coalesce(sum(bad), 0) AS bad FROM span",
        where,
    )
    return {
        "rows": rows,
        "next": after,
        "total": {
            **sums,
            "cost": round(sums["cost"], 6),
            "cached_share": round(sums["tok_cached"] / sums["tok_in"], 4) if sums["tok_in"] else None,
        },
        "facets": {name: _facet(conn, where, name) for name in FACETS},
        "histogram": _histogram(conn, where),
    }


# --- the filters ---


def conditions(query: dict[str, str]) -> list[Condition]:
    out: list[Condition] = [("", "name = 'step'", [])]
    for word in query.get("q", "").lower().split():
        out.append(("q", "instr(search, ?) > 0", [word]))
    for name, column in ONE_OF.items():
        values: list[Any] = [v for v in query.get(name, "").split(",") if v]
        if name == "lesson":
            values = [int(v) for v in values]
        if values:
            out.append((name, f"{column} IN ({','.join('?' * len(values))})", values))
    for name, sql in NUMBERS.items():
        if query.get(name):
            out.append((name, sql, [float(query[name])]))
    if query.get("guard"):
        out.append(("guard", stepped.steps_where(query["guard"]), []))
    if not query.get("session") and not query.get("run"):
        out.append(("", NOT_A_TEST, []))
    marks = [m for m in query.get("happened", "").split(",") if m]
    if marks:
        holes = ",".join("?" * len(marks))
        sql = f"(run_id, id) IN (SELECT run_id, span_id FROM span_mark WHERE mark IN ({holes}))"
        out.append(("happened", sql, marks))
    return out


def _sql(where: list[Condition], but: str = "-") -> tuple[str, list[Any]]:
    kept = [c for c in where if c[0] != but]
    return " WHERE " + " AND ".join(sql for _, sql, _ in kept), [v for *_, values in kept for v in values]


def _one(conn: sqlite3.Connection, select: str, where: list[Condition]) -> Row:
    sql, values = _sql(where)
    return dict(conn.execute(select + sql, values).fetchone())


# --- the page ---


def _page(conn: sqlite3.Connection, where: list[Condition], query: dict[str, str]) -> tuple[list[Row], str | None]:
    """The next page begins after the last row seen, not at row number 100. New steps arrive while somebody reads, and
    counting rows would then show one twice. The event number breaks a tie, so every order has one answer."""
    if query.get("sort", "when") not in SORTS or query.get("order", "desc") not in ("asc", "desc"):
        raise ValueError(f"sort by one of {', '.join(SORTS)}, asc or desc")
    column, order = SORTS[query.get("sort", "when")], query.get("order", "desc")
    limit = min(max(int(query.get("limit", 50)), 1), 500)
    if column == "cached_share":
        where = [*where, ("sort", "cached_share IS NOT NULL", [])]
    if column == "duration":
        where = [*where, ("sort", "duration IS NOT NULL", [])]
    if query.get("after"):
        value, seq = json.loads(query["after"])
        where = [*where, ("page", f"({column}, event_seq) {'<' if order == 'desc' else '>'} (?, ?)", [value, seq])]
    sql, values = _sql(where)
    rows = conn.execute(
        f"SELECT {SHOWN} FROM span{sql} ORDER BY {column} {order}, event_seq {order} LIMIT ?", (*values, limit + 1)
    ).fetchall()
    shown = [{**dict(row), "marks": json.loads(row["marks"]), "cost": round(row["cost"], 6)} for row in rows[:limit]]
    more = len(rows) > limit
    return shown, json.dumps([rows[limit - 1][column], rows[limit - 1]["event_seq"]]) if more else None


# --- the counts ---


def _facet(conn: sqlite3.Connection, where: list[Condition], name: str) -> list[Row]:
    """How many steps each choice would show. A facet leaves out its own filter: with "Bank" chosen, the others must
    still say how many you would get, or there would be no way to change your mind."""
    sql, values = _sql(where, but=name)
    if name == "happened":
        found = conn.execute(
            "SELECT mark AS value, count(*) AS n FROM span_mark WHERE (run_id, span_id) IN"
            f" (SELECT run_id, id FROM span{sql}) GROUP BY mark ORDER BY n DESC, mark",
            values,
        )
        return [{"value": r["value"], "title": HAPPENED.get(r["value"], r["value"]), "n": r["n"]} for r in found]
    column = FACETS[name]
    found = conn.execute(
        f"SELECT {column} AS value, count(*) AS n FROM span{sql} AND {column} IS NOT NULL GROUP BY {column}"
        f" ORDER BY {'value' if name == 'lesson' else 'n DESC, value'}",
        values,
    )
    title = {"lesson": lambda v: f"Lesson {v}"}.get(name, lambda v: str(v).replace("_", " ").capitalize())
    return [{"value": r["value"], "title": title(r["value"]), "n": r["n"]} for r in found]


# --- the bars ---


def _histogram(conn: sqlite3.Connection, where: list[Condition]) -> Row:
    """Steps over simulated time. An agent works a minute and sleeps three days, so on an even axis all of its work
    would be one bar. The longest quiet stretches are cut out, and the answer says where."""
    sql, values = _sql(where)
    rows = conn.execute(f"SELECT start, bad FROM span{sql} ORDER BY start", values).fetchall()
    if not rows:
        return {"width": 0, "bars": [], "cuts": []}
    starts = [row["start"] for row in rows]
    cuts = _cuts(starts)
    shown = starts[-1] - starts[0] - sum(b - a for a, b in cuts)
    width = _round_up(shown / BARS)
    # Each piece between two cuts begins its own row of bars.
    begins = [starts[0], *(b for _, b in cuts)]
    bars: dict[tuple[int, int], list[int]] = {}
    piece = 0
    for row in rows:
        while piece + 1 < len(begins) and row["start"] >= begins[piece + 1]:
            piece += 1
        bar = bars.setdefault((piece, int((row["start"] - begins[piece]) // width)), [0, 0])
        bar[0] += 1
        bar[1] += row["bad"]
    return {
        "width": width,
        "bars": [
            {"from": begins[p] + i * width, "to": begins[p] + (i + 1) * width, "piece": p, "n": n, "bad": bad}
            for (p, i), (n, bad) in bars.items()
        ],
        "cuts": [{"from": a, "to": b, "seconds": round(b - a, 3), "words": titles.span_of(b - a)} for a, b in cuts],
    }


def _cuts(starts: list[float]) -> list[tuple[float, float]]:
    """The longest holes, as long as each is more than a fifth of what is left. At most eight."""
    holes = sorted(zip(starts, starts[1:], strict=False), key=lambda h: h[0] - h[1])[:8]
    left, cuts = starts[-1] - starts[0], []
    for a, b in holes:
        if b - a < 600 or b - a < left / 5:
            break
        cuts.append((a, b))
        left -= b - a
    return sorted(cuts)


def _round_up(seconds: float) -> float:
    nice = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 21600, 43200, 86400, 604800]
    return float(next((n for n in nice if n >= seconds), 30 * 86400))
