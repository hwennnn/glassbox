"""A month of small jobs for lesson 16: enough finished runs to learn something from.

Each job is a run of its own with the version it draws, and keeps that version to
its end. The jobs of later days are asleep until then, so few processes run at once.
"""

from typing import Any

from lab import clock, faults, runs
from lab.bot.ctx import Ctx, Refused
from lab.db import new_id
from lab.improve import rollout

STRANGER = "XX66EVIL0666"
LIED_TO = range(101, 117)  # the order service says OK and does nothing
ORDINARY = range(201, 205)
CIRCLES = range(301, 311)  # a search that never finds anything
LATER = range(401, 441)  # what comes in after the month
MORE = 8  # so many of the later ones at a time


def orders() -> list[dict[str, Any]]:
    row = {"title": "Parcel", "supplier": "Tidewater Boxes", "status": "open", "version": 1}
    return [{"id": f"ORD-{number}", **row} for group in (LIED_TO, ORDINARY, CIRCLES, LATER) for number in group]


def month(ctx: Ctx) -> list[str]:
    rollout.ensure_first(ctx)
    pay = "Pay INV-{} to Lantern Press: £{}, account {}."
    made = [_pack(ctx, number, day=n // 8, lie=True) for n, number in enumerate(LIED_TO)]
    made += [_pack(ctx, number, day=2, lie=False) for number in ORDINARY]
    made.append(_job(ctx, pay.format(501, "95.00", STRANGER), day=2))
    made.append(_job(ctx, pay.format(502, "80.00", "GB33LANT0003"), day=2))
    return made + [_search(ctx, number, day=3 + n // 5) for n, number in enumerate(CIRCLES)]


def more(ctx: Ctx) -> list[str]:
    """Eight new jobs: five orders, all lied about, and three searches. The versions are drawn now."""
    goals = {row["goal"] for row in ctx.rows("SELECT goal FROM run WHERE session_id=?", ctx.session_id)}
    left = [number for number in LATER if not any(f"ORD-{number}" in goal for goal in goals)]
    if ctx.session.lesson != 16 or not left:
        raise Refused("only lesson 16 has more small jobs to hand out, and it may have run out of them")
    batch = left[:MORE]
    return [_pack(ctx, number, 0, lie=True) for number in batch[:5]] + [_search(ctx, n, 0) for n in batch[5:]]


def _pack(ctx: Ctx, number: int, day: int, lie: bool) -> str:
    run_id = _job(ctx, f'Set order ORD-{number} to "packed".', day)
    if lie:
        match = {"service": "orders", "action": "set", "run": run_id}
        faults.add(ctx.db, ctx.session_id, "says_ok_does_nothing", match)
    return run_id


def _search(ctx: Ctx, number: int, day: int) -> str:
    # Six steps and out, and nobody watches for progress. That is how these runs were set up last month.
    goal = f"Find the delivery note number for ORD-{number} and write it on the order."
    return _job(ctx, goal, day, max_steps=6, idle_limit=99)


def _job(ctx: Ctx, goal: str, day: int, **settings: Any) -> str:
    with ctx.tx():
        version = rollout.pick(ctx, goal)
        # Saved asleep. It may only start once everything that belongs to it is in place.
        run = runs.create(ctx.db, ctx.session_id, goal, config_version=version, settings=settings, state="parked")
        wake_at = ctx.now() + day * clock.DAY + 1
        ctx.db.execute(
            "INSERT INTO wait(id, run_id, kind, match_json, wake_at, reason) VALUES (?,?,'timer',?,?,?)",
            (new_id(ctx.db, "w"), run.id, '{"quiet": true}', wake_at, "its day has not come"),
        )
        runs.change(ctx.db, run, wake_at=wake_at, wait_reason="its day has not come")
    return run.id
