"""Who is next, decided from rows. Without processes, except for the fork at the end."""

import pytest

from lab import clock, journal, replay, runs
from lab.lessons import base, play
from lab.lessons.base import start
from lab.shift import agent, foreman
from lab.tools.base import Context

CONTRACT = ['Each order on the list has the status "moved".']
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
    call(ctx, "plan_write", contract=CONTRACT, items=ITEMS)
    return ctx


def look(ctx, order, status, ok=True):
    """The session that is at it opens an order. The answer stands in its journal, like any other."""
    run = runs.get(ctx.db, ctx.row("SELECT run_id FROM job")["run_id"])
    text = f"ORDER {order} | boxes | Tidewater Boxes | {status} | version 2" if ok else "ERROR 500"
    payload = {"args": {"order_id": order}, "result": {"text": text, "ok": ok}}
    more = {"kind": "tool", "phase": "result", "event": "phase.act", "summary": text, "tool": "order_get"}
    journal.append(ctx.db, run, op_id=f"{run.id}:1:{order}", step=1, payload=payload, fenced=False, **more)


@pytest.fixture
def checking(job):
    """The worker has marked everything, and the checker is next."""
    end(job)
    for item in ("ORD-1", "ORD-2"):
        call(job, "item_done", item=item)
    assert end(job)["agent"] == "checker"
    return job


def test_the_plan_decides_who_is_next_and_not_the_words_of_a_session(job):
    assert end(job)["agent"] == "worker"
    call(job, "item_done", item="ORD-1")
    now = end(job)  # it ended well, and an item is still open
    assert now["agent"] == "worker" and now["wake_at"] == clock.START + clock.DAY
    call(job, "item_done", item="ORD-2")
    assert end(job, "failed")["agent"] == "checker"  # it ended badly, and all is marked: somebody must look


def test_a_verdict_must_speak_about_every_item(checking):
    look(checking, "ORD-1", "moved")
    look(checking, "ORD-2", "open")
    with pytest.raises(ValueError, match="no line about: ORD-2"):
        call(checking, "verdict", lines=["PASS ORD-1 | it is moved"])
    call(checking, "verdict", lines=["PASS ORD-1 | it is moved", 'FAIL ORD-2 | it is "open"'])
    row = checking.row("SELECT * FROM job_item WHERE no=2")
    assert (row["state"], row["why"]) == ("open again", 'it is "open"')


def test_a_pass_without_a_look_does_not_count(checking):
    look(checking, "ORD-1", "moved")
    look(checking, "ORD-2", "moved", ok=False)  # it asked, and got no answer. That is not a look
    with pytest.raises(ValueError, match="not looked at: ORD-2"):
        call(checking, "verdict", lines=["PASS ORD-1 | fine", "PASS ORD-2 | fine"])
    assert end(checking, "failed")["state"] == "checking"  # so nobody has checked, and another one must


def test_a_pass_that_its_own_look_denies_is_a_fail(checking):
    look(checking, "ORD-1", "moved")
    look(checking, "ORD-2", "old courier")
    call(checking, "verdict", lines=["PASS ORD-1 | fine", "PASS ORD-2 | fine"])
    assert checking.row("SELECT state, why FROM job_item WHERE no=2") == {
        "state": "open again", "why": 'the order says "old courier"'
    }  # fmt: skip
    assert end(checking)["agent"] == "worker"


def test_checkers_that_never_come_to_a_verdict_end_with_a_person(checking):
    seen = [end(checking, "failed")["state"] for _ in range(foreman.MOST_ROUNDS + 1)]
    assert seen == ["checking"] * foreman.MOST_ROUNDS + ["needs_you"]


def test_one_order_is_not_another_with_a_longer_number(ctx):
    foreman.start(ctx, "Move them")
    call(ctx, "plan_write", contract=["Moved"], items=["ORD-10, write to a@x.example", "ORD-1, write to b@x.example"])
    call(ctx, "item_done", item="ORD-1")
    assert [row["state"] for row in foreman.items(ctx, "job1")] == ["open", "done"]


@pytest.mark.parametrize("who", ["planner", "worker", "checker"])
def test_a_job_whose_session_you_stop_says_so(ctx, who):
    foreman.start(ctx, "Move them")
    if who != "planner":
        call(ctx, "plan_write", contract=CONTRACT, items=ITEMS)
        end(ctx)
    if who == "checker":
        for item in ("ORD-1", "ORD-2"):
            call(ctx, "item_done", item=item)
        end(ctx)
    now = end(ctx, "cancelled")
    assert (now["agent"], now["state"]) == (who, "needs_you")
    said = ctx.row("SELECT summary FROM event WHERE type='job.needs_you'")["summary"]
    assert f"You stopped the {who}" in said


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
