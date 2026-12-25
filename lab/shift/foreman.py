"""Who is next? Code decides that, from rows. No session decides it about itself.

planner -> worker -> worker -> checker -> worker -> checker -> done

A worker that says "done" only moves the job on to the checker, and only when the plan has no open item. A checker that
finds something opens the item again. After two rounds of that a person must look, because a third would be the same.
"""

import json
import sqlite3
from typing import Any

from lab import clock, runs
from lab.bot import later
from lab.bot.ctx import Ctx
from lab.runs import Run

MOST_SESSIONS = 6
MOST_ROUNDS = 2


def start(ctx: Ctx, goal: str) -> str:
    planned = handover(ctx) == "full"
    with ctx.tx():
        job_id = ctx.new_id("job")
        run = runs.create(
            ctx.db, ctx.session_id, goal, agent="planner" if planned else "worker", settings={"job": job_id}
        )
        ctx.db.execute(
            "INSERT INTO job (id, session_id, goal, state, run_id, sessions) VALUES (?,?,?,?,?,1)",
            (job_id, ctx.session_id, goal, "planning" if planned else "working", run.id),
        )
    return run.id


def handover(ctx: Ctx) -> str:
    """full | loose_note | last_words. The last two are the mistakes of the lesson."""
    return str(ctx.session.settings.get("handover", "full"))


def tick(conn: sqlite3.Connection) -> None:
    for row in conn.execute("SELECT * FROM job WHERE state NOT IN ('done','needs_you')").fetchall():
        run = runs.get(conn, row["run_id"])
        if run.state in runs.FINAL:
            ctx = Ctx(conn, runs.get_session(conn, row["session_id"]))
            with ctx.tx():
                _next(ctx, dict(row), run)


def _next(ctx: Ctx, job: dict[str, Any], ended: Run) -> None:
    open_items = [item for item in items(ctx, job["id"]) if item["state"] != "done"]
    if ended.state == "cancelled":  # a person said stop, so nobody new begins, and the job does not look alive
        return _set(ctx, job, "needs_you", f"You stopped the {ended.agent}, {ended.id}. Open items: {len(open_items)}")
    if ended.agent == "planner":
        if not open_items:
            return _set(ctx, job, "needs_you", "The planner left no plan")
        return _session(ctx, job, "worker", "working", 0)
    if ended.agent == "checker":
        judged = ended.state == "done"  # only a verdict ends a checker well, and it needs a look at every item
        if not open_items and judged:
            return _set(ctx, job, "done", "The checker looked at every item, and all hold")
        if job["rounds"] >= MOST_ROUNDS:
            why = f"Sent back {MOST_ROUNDS} times, and it is still not right" if judged else "No checker ends well"
            return _set(ctx, job, "needs_you", why)
        ctx.db.execute("UPDATE job SET rounds=rounds+1 WHERE id=?", (job["id"],))
        if not judged:
            return _session(ctx, job, "checker", "checking", 0)
        return _session(ctx, job, "worker", "working", morning(ctx))
    if handover(ctx) != "full" and said_done(ctx, ended.id):
        return _set(ctx, job, "done", "The session says so. Nobody looked")
    if handover(ctx) == "full" and not open_items:
        return _session(ctx, job, "checker", "checking", 0)  # whatever the worker said: the plan decides
    if job["sessions"] >= MOST_SESSIONS:
        return _set(ctx, job, "needs_you", f"{job['sessions']} sessions, and items are still open")
    return _session(ctx, job, "worker", "working", morning(ctx))


def morning(ctx: Ctx) -> float:
    """The next morning at eight. The lab began at that hour."""
    return clock.START + (int((ctx.now() - clock.START) // clock.DAY) + 1) * clock.DAY


def _session(ctx: Ctx, job: dict[str, Any], agent: str, state: str, at: float) -> None:
    """A fresh run: an empty context, its own journal. It gets the goal, and what `handed_over` gives it."""
    settings = {"job": job["id"]}
    if at:
        run = later.create(ctx, job["goal"], at, "the next shift", agent=agent, settings=settings)
    else:
        run = runs.create(ctx.db, ctx.session_id, job["goal"], agent=agent, settings=settings)
    ctx.db.execute(
        "UPDATE job SET run_id=?, state=?, sessions=sessions+? WHERE id=?",
        (run.id, state, int(agent == "worker"), job["id"]),
    )
    ctx.emit("job.session", "foreman", f"{job['id']}: next is a {agent}, {run.id}")


def _set(ctx: Ctx, job: dict[str, Any], state: str, why: str) -> None:
    ctx.db.execute("UPDATE job SET state=? WHERE id=?", (state, job["id"]))
    ctx.emit(f"job.{state}", "foreman", f"{job['id']} is {state}. {why}", status="ok" if state == "done" else "fail")


# --- what is on record ---


def items(ctx: Ctx, job_id: str) -> list[dict[str, Any]]:
    return ctx.rows("SELECT * FROM job_item WHERE job_id=? ORDER BY no", job_id)


def said_done(ctx: Ctx, run_id: str) -> bool:
    return ctx.row("SELECT 1 FROM journal WHERE run_id=? AND tool='finish' AND phase='result'", run_id) is not None


def handed_over(ctx: Ctx, run: Run) -> dict[str, str]:
    """All that a new session is told besides the goal: title -> text. The old chat is not in it."""
    job = ctx.row("SELECT * FROM job WHERE id=?", run.settings["job"])
    assert job is not None
    mode, out = handover(ctx), {}
    if mode == "last_words":
        words = _last_words(ctx, job["id"], run.id)
        return {"The end of the old chat": f"THE LAST SESSION ENDED WITH THESE WORDS\n{words}"} if words else {}
    note = ctx.row("SELECT text FROM job_note WHERE job_id=? ORDER BY id DESC LIMIT 1", job["id"])
    if mode == "loose_note":
        return {"Note of the last session": f"NOTE\n{note['text']}"} if note else {}
    if job["contract_ref"]:
        out["Contract"] = "CONTRACT, what done means\n" + "\n".join(
            f"- {c}" for c in json.loads(ctx.get(job["contract_ref"]))
        )
    rows = items(ctx, job["id"])
    if run.agent == "checker":  # it is not told what the worker thinks, or it would think the same
        out["What to look at"] = "ITEMS\n" + "\n".join(f"- {row['what']}" for row in rows)
    elif rows:
        lines = [f"- [{row['state']}] {row['what']}" + (f" ({row['why']})" if row["why"] else "") for row in rows]
        out["Plan"] = "THE PLAN, as it stands now\n" + "\n".join(lines)
        out["Recovery note"] = f"NOTE\n{note['text']}" if note else "NOTE\nThe last session left none. Trust the plan."
    return out


def _last_words(ctx: Ctx, job_id: str, now: str) -> str:
    row = ctx.row(
        "SELECT j.payload_ref FROM journal j JOIN run r ON r.id=j.run_id WHERE json_extract(r.settings_json,'$.job')=?"
        " AND r.id!=? AND j.kind='model' AND j.phase='result' ORDER BY j.rowid DESC LIMIT 1",
        job_id, now,
    )  # fmt: skip
    return json.loads(ctx.get(row["payload_ref"]))["text"] if row else ""
