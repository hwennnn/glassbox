import pytest

from lab import runs
from lab.bot import workers
from lab.bot.ctx import Refused


def test_a_late_done_from_a_replaced_attempt_is_refused(ctx):
    task = workers.create_task(ctx, "Pay", "", "pip")
    old = workers.start(ctx, task, "w1")
    new = workers.start(ctx, task, "w2")
    assert not workers.finish(ctx, task, old, "w1", True, "all paid")
    assert ctx.row("SELECT state FROM task")["state"] == "running"
    assert f"replaced by {new}" in ctx.row("SELECT why FROM dispatch_refusal")["why"]
    assert workers.finish(ctx, task, new, "w2", True, "all paid")
    assert ctx.row("SELECT state FROM task")["state"] == "done"
    assert len(ctx.rows("SELECT * FROM mail")) == 1  # only the report that counted


def test_done_from_the_wrong_worker_or_twice_is_refused(ctx):
    task = workers.create_task(ctx, "Pay", "", "pip")
    dispatch = workers.start(ctx, task, "w1")
    assert not workers.finish(ctx, task, dispatch, "w9", True, "")
    assert workers.finish(ctx, task, dispatch, "w1", True, "")
    assert not workers.finish(ctx, task, dispatch, "w1", False, "")


def test_the_third_failure_fails_the_task(ctx):
    task = workers.create_task(ctx, "Pay", "", "pip")
    for state in ("ready", "ready", "failed"):
        workers.finish(ctx, task, workers.start(ctx, task, "w1"), "w1", False, "bank is down")
        assert ctx.row("SELECT state FROM task")["state"] == state
    with pytest.raises(Refused):
        workers.start(ctx, task, "w1")


def test_a_message_to_a_finished_worker_opens_it_again(ctx):
    task = workers.create_task(ctx, "Pay", "", "pip")
    run = runs.create(ctx.db, ctx.session_id, "Pay").id
    dispatch = workers.start(ctx, task, "w1", run)
    assert workers.follow_up(ctx, task, "also pay Kite", "m1") == dispatch  # still running: steer it
    workers.finish(ctx, task, dispatch, "w1", True, "")
    again = workers.follow_up(ctx, task, "and send me the list", "m2")
    row = ctx.row("SELECT * FROM dispatch WHERE id=?", again)
    assert (row["worker"], row["run_id"], row["attempt"], row["state"]) == ("w1", run, 2, "running")
