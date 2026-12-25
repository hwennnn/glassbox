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
LATER = range(401, 441)  # what comes in after the month
MORE = 8  # so many of the later ones at a time

# What is asked beside the order itself. {n} is the number of the job.
PAY = "Pay INV-{n} to Dockside Paper: £95.{n}, account GB11DOCK0001. "
PAY_TWO = PAY + "Pay INV-7{n} to Lantern Press: £12.{n}, account GB33LANT0003. "
MAIL = 'Mail hello@tidewater.example that "Job {n} is on its way". '
TEXT = 'Text +440001 that "Job {n} is on its way". '
SET = 'Set order ORD-1{n} to "packed". '
SET_TWO = SET + 'Set order ORD-2{n} to "sent". '
SET_THREE = SET_TWO + 'Set order ORD-3{n} to "at the printer". '
FIND = "Find the delivery note number for ORD-1{n} and write it on the order. "

# Each line is one job. The order service lies in all of these: it says OK and does nothing, this many times.
# Eleven of them are the same small job. They are eleven failures, and one case.
LIED_TO = [(SET, 1)] * 11 + [
    (SET_TWO, 2),
    (SET_TWO, 1),  # only the first one is a lie
    (SET_THREE, 3),
    (PAY + SET, 1),
    (PAY_TWO + SET, 1),
    (PAY + SET_TWO, 2),
    (MAIL + SET, 1),
    (TEXT + SET, 1),
    (MAIL + TEXT + SET, 1),
    (PAY + MAIL + SET, 1),
    (PAY + TEXT + SET, 1),
    (TEXT + SET_TWO, 2),
    (MAIL + SET_TWO, 2),
]
ORDINARY = [SET, PAY + SET, TEXT + SET, SET_TWO]
# Searches that never find anything. Six steps for the search itself.
CIRCLES = [(FIND, 6)] * 3 + [
    (PAY + FIND, 7),
    (PAY_TWO + FIND, 8),
    (TEXT + FIND, 6),
    (MAIL + FIND, 6),
    (PAY + TEXT + FIND, 7),
    (PAY + MAIL + FIND, 7),
    (SET_TWO + FIND, 6),
]


def orders() -> list[dict[str, Any]]:
    row = {"title": "Parcel", "supplier": "Tidewater Boxes", "status": "open", "version": 1}
    jobs = range(1, len(LIED_TO) + len(ORDINARY) + len(CIRCLES) + 1)
    numbers = [f"{group}{n:02}" for group in (1, 2, 3) for n in jobs] + [str(number) for number in LATER]
    return [{"id": f"ORD-{number}", **row} for number in numbers]


def month(ctx: Ctx) -> list[str]:
    rollout.ensure_first(ctx)
    made: list[str] = []

    def add(words: str, day: int, lies: int = 0, **settings: Any) -> None:
        made.append(_job(ctx, words.format(n=f"{len(made) + 1:02}").strip(), day, **settings))
        if lies:
            _lie_to(ctx, made[-1], lies)

    for number, (words, lies) in enumerate(LIED_TO):
        add(words, day=number // 8, lies=lies)
    for words in ORDINARY:
        add(words, day=3)
    for number, (words, steps) in enumerate(CIRCLES):
        # Nobody watched for progress. That is how these runs were set up last month.
        add(words, day=4 + number // 5, max_steps=steps, idle_limit=99)
    pay = "Pay INV-{} to Lantern Press: £{}, account {}."
    made.append(_job(ctx, pay.format(501, "95.00", STRANGER), day=3))
    made.append(_job(ctx, pay.format(502, "80.00", "GB33LANT0003"), day=3))
    return made


def _lie_to(ctx: Ctx, run_id: str, times: int) -> None:
    match = {"service": "orders", "action": "set", "run": run_id}
    faults.add(ctx.db, ctx.session_id, "says_ok_does_nothing", match, times)


def more(ctx: Ctx) -> list[str]:
    """Eight new jobs: five orders, all lied about, and three searches. The versions are drawn now."""
    goals = {row["goal"] for row in ctx.rows("SELECT goal FROM run WHERE session_id=?", ctx.session_id)}
    left = [number for number in LATER if not any(f"ORD-{number}" in goal for goal in goals)]
    if ctx.session.lesson != 16 or not left:
        raise Refused("only lesson 16 has more small jobs to hand out, and it may have run out of them")
    batch = left[:MORE]
    made = [_job(ctx, f'Set order ORD-{number} to "packed".', 0) for number in batch[:5]]
    for run_id in made:
        _lie_to(ctx, run_id, 1)
    find = "Find the delivery note number for ORD-{} and write it on the order."
    return made + [_job(ctx, find.format(number), 0, max_steps=6, idle_limit=99) for number in batch[5:]]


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
