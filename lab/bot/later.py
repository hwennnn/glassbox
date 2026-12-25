"""A run that is saved now and starts at a later time. It is a row that sleeps, like any other parked run."""

from typing import Any

from lab import clock, events, runs
from lab.bot.ctx import Ctx
from lab.db import new_id
from lab.runs import Run


def create(ctx: Ctx, goal: str, wake_at: float, why: str, **more: Any) -> Run:
    """The scheduler wakes it like a run that went to sleep by itself. Quiet: there is nothing to tell it."""
    with ctx.tx():
        run = runs.create(ctx.db, ctx.session_id, goal, state="parked", **more)
        run = runs.change(ctx.db, run, wake_at=wake_at, wait_reason=why)
        ctx.db.execute(
            "INSERT INTO wait(id, run_id, kind, match_json, wake_at, reason) VALUES (?, ?, 'timer', ?, ?, ?)",
            (new_id(ctx.db, "w"), run.id, '{"quiet":true}', wake_at, why),
        )
        words = f"Starts at {clock.show(wake_at)}: {why}"
        events.emit(ctx.db, ctx.session_id, "run.parked", words, run_id=run.id, status="info")
    return run
