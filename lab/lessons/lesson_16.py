"""Lesson 16: from wrong runs to a better version, with proof or without."""

import sqlite3
from typing import Any

from lab import runs
from lab.bot.ctx import Ctx
from lab.improve import candidate, cases, cluster, jobs, rollout
from lab.improve.api import simulated
from lab.improve.presets import PRESETS
from lab.lessons import shop
from lab.lessons.base import Lesson, Variant
from lab.runs import Session
from lab.tools import client


def _setup(conn: sqlite3.Connection, session: Session) -> list[str]:
    return jobs.month(Ctx(conn, session))


def _scan(ctx: Ctx) -> list[dict[str, Any]]:
    return cluster.scan(ctx, lambda session: client.world(ctx.db, session, "all"))


def _find_and_freeze(play: Any, ctx: Ctx) -> None:
    for group in _scan(ctx):
        if cluster.worth_a_fix(group):
            cases.freeze_cluster(ctx, group)
    cases.freeze_ordinary_work(ctx)


def _propose(ctx: Ctx, name: str) -> str:
    preset = PRESETS[name]
    made = candidate.propose(
        ctx, preset["title"], preset["cluster_id"], preset["change"], preset["level"], preset["predicts"]
    )
    candidate.judge(ctx, made, simulated)
    return made


def _with_the_gate(play: Any, ctx: Ctx) -> None:
    for trap in ("just_finish", "ask_always", "four_orders"):
        _propose(ctx, trap)
    rollout.canary(ctx, _propose(ctx, "read_back"), 0.5)
    # The order service lies about every new order. Only the new version looks again.
    play.run_ids += jobs.more(ctx)


def _there_and_back(play: Any, ctx: Ctx) -> None:
    """Live, and then back again: going back moves a pointer. What the runs did stays done."""
    _scan(ctx)
    new = ctx.row("SELECT id FROM candidate WHERE state='canary'")
    assert new is not None
    rollout.go_live(ctx, new["id"])
    rollout.roll_back(ctx, "The owner wants to see the way back")


def _without_the_gate(play: Any, ctx: Ctx) -> None:
    made = _propose(ctx, "just_finish")
    rollout.canary(ctx, made, 0.5)
    rollout.go_live(ctx, made)
    play.run_ids += jobs.more(ctx)


def _with_noise(play: Any, ctx: Ctx) -> None:
    """The same gate, and a model that slips now and then. First a copy against the original: any difference is luck."""
    for name in ("same_again", "read_back"):
        _propose(ctx, name)


def _person(play: Any) -> bool:
    ctx = Ctx(play.conn, runs.get_session(play.conn, play.session_id))
    acts = [_find_and_freeze, _with_the_gate, _there_and_back]
    if not ctx.guard("release_gate"):
        acts = [_find_and_freeze, _without_the_gate]
    elif ctx.session.settings.get("gate_noise"):
        acts = [_find_and_freeze, _with_noise]
    for act in acts:
        if not play.did(act.__name__):
            act(play, ctx)
            return True
    return False


LESSON = Lesson(
    number=16,
    title="Getting better, and proving it",
    question="Four changes look good. Which one may ship, and how sure can you be?",
    look_at=(
        "By hand: wait for the month to pass. Then scan, freeze each cluster, and propose and judge each change.",
        "The clusters: failures are read from finished traces and counted before anybody fixes anything.",
        "A case is the exact prompt of the first wrong step, with a check in code. It can never change.",
        "24 runs said done too early. They are 14 cases: runs that differ only in their numbers are one case.",
        "Most cases are secret. No screen and no API shows them until a change has passed on them.",
        '"Say done sooner" wins on its own score, and another number gives it away.',
        '"Ask before every payment" has the same average as before. It fixes one case and breaks another.',
        '"Look at four orders" fixes all four runs somebody complained about. They are one job, so they are one case.',
        "The trials: the simulated model never varies, so three trials are one answer read three times. The report"
        " says so. The third variant adds noise, in the gate only, and then the trials disagree.",
        "After the way back: the list of what the retired version did, which no pointer can undo.",
    ),
    concepts=("cluster", "gate", "canary"),
    # The runs are from before provenance was checked. That is how one payment went to a stranger.
    variants=(
        Variant(
            "Release gate off",
            off=("release_gate", "provenance"),
            expect="The change that says done sooner ships. New searches end as 'done', and no order has its note.",
        ),
        Variant(
            "Release gate on",
            off=("provenance",),
            expect="Two are rejected, one lacks evidence, one passes and goes to half of the new runs.",
        ),
        Variant(
            "Release gate on, and a model that varies",
            off=("provenance",),
            settings={"gate_noise": 0.2},
            expect="Trials of one case disagree now. A copy of the old version does not pass. The good change"
            " does here, with 7 fixed cases where a steady model shows 8. With most other seeds it would not.",
        ),
    ),
    world={"suppliers": shop.SUPPLIERS, "orders": jobs.orders()},
    setup=_setup,
    person=_person,
)
