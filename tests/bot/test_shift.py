"""Who is next, decided from rows. Without processes, except for the fork at the end."""

import pytest

from lab import clock, replay, runs
from lab.lessons import base, play
from lab.lessons.base import start
from lab.shift import agent, foreman
from lab.tools.base import Context

ITEMS = ["ORD-1, write to a@x.example", "ORD-2, write to b@x.example"]


def call(ctx, name, **args):
    """A tool of the session that is at it now."""
    run = runs.get(ctx.db, ctx.row("SELECT run_id FROM job")["run_id"])
    context = Context(ctx.db, ctx.session, run, step=1, op_id=f"{run.id}:1:0")
    return getattr(agent, name)(context, args)


def end(ctx, state="done"):
    """The session ends, and the foreman looks."""
    ctx.db.execute("UPDATE run SET state=? WHERE id=(SELECT run_id FROM job)", (state,))
    foreman.tick(ctx.db)
    return ctx.row("SELECT job.state, run.agent, run.wake_at FROM job JOIN run ON run.id=job.run_id")


@pytest.fixture
def job(ctx):
    foreman.start(ctx, "Move them")
    call(ctx, "plan_write", contract=["Each is moved."], items=ITEMS)
    return ctx


def test_the_plan_decides_who_is_next_and_not_the_words_of_a_session(job):
    assert end(job)["agent"] == "worker"
    call(job, "item_done", item="ORD-1")
    now = end(job)  # it ended well, and an item is still open
    assert now["agent"] == "worker" and now["wake_at"] == clock.START + clock.DAY
    call(job, "item_done", item="ORD-2")
    assert end(job, "failed")["agent"] == "checker"  # it ended badly, and all is marked: somebody must look


def test_a_verdict_must_speak_about_every_item(job):
    for item in ("ORD-1", "ORD-2"):
        call(job, "item_done", item=item)
    with pytest.raises(ValueError, match="no line about: ORD-2"):
        call(job, "verdict", lines=["PASS ORD-1 | it is moved"])
    call(job, "verdict", lines=["PASS ORD-1 | it is moved", 'FAIL ORD-2 | it is "open"'])
    row = job.row("SELECT * FROM job_item WHERE no=2")
    assert (row["state"], row["why"]) == ("open again", 'it is "open"')


def test_sessions_without_an_end_stop_at_a_limit(job):
    seen = [end(job, "failed")["state"] for _ in range(foreman.MOST_SESSIONS + 1)]
    assert seen[-1] == "needs_you" and seen.count("working") == foreman.MOST_SESSIONS - 1
    assert len(job.rows("SELECT 1 FROM run")) == foreman.MOST_SESSIONS


def test_a_planner_that_leaves_no_plan_goes_to_a_person(ctx):
    foreman.start(ctx, "Move them")
    assert end(ctx)["state"] == "needs_you"


def test_a_plan_without_a_contract_is_refused(ctx):
    foreman.start(ctx, "Move them")
    with pytest.raises(ValueError):
        call(ctx, "plan_write", contract=[], items=ITEMS)


@pytest.mark.parametrize(("number", "variant", "run_number", "step"), [(17, 3, 0, 1), (19, 3, 1, 1), (19, 3, 1, 3)])
def test_a_fork_does_the_same_again_and_leaves_the_plan_alone(lab, number, variant, run_number, step):
    lesson = base.find(number)
    session, ids = start(lab.conn, lesson, variant=lesson.variants[variant - 1])
    game = play.Play(lab.supervisor, lesson, session, ids)
    game.run()
    first = [run.id for run in runs.in_session(lab.conn, session)][run_number]
    record = lambda: [  # noqa: E731
        [tuple(row) for row in lab.conn.execute(f"SELECT * FROM {table}")]
        for table in ("job", "job_item", "job_note", "skill")
    ]
    before = record()
    fork = replay.fork(lab.conn, first, step)
    again = play.Play(lab.supervisor, lesson, fork.session_id, [fork.id])
    again.until_rest()
    assert record() == before
    assert replay.verify(lab.conn, fork.id)["ok"]
    old, new = (runs.get(lab.conn, id) for id in (first, fork.id))
    assert (new.state, new.step) == (old.state, old.step)
    if step == 1:
        assert requests(lab.conn, first)[0] == requests(lab.conn, fork.id)[0]  # told what its parent was told


def requests(conn, run_id):
    rows = conn.execute("SELECT request_ref FROM model_call WHERE run_id=? ORDER BY rowid", (run_id,))
    return [row["request_ref"] for row in rows]
