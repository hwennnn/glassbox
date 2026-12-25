import pytest

from lab.bot import items, triggers, workers
from lab.bot.ctx import Refused


@pytest.fixture
def item(ctx):
    item_id = items.create(ctx, "Close March", "All invoices paid", "owner")
    items.set_status(ctx, item_id, 1, "working", "pip")
    return item_id


def test_a_stale_write_is_refused_and_says_what_to_do(ctx, item):
    with pytest.raises(items.Stale, match="you read version 1, it is now 2"):
        items.set_status(ctx, item, 1, "done", "pip")
    assert items.get(ctx, item)["status"] == "working"


def test_nothing_running_is_computed_from_facts(ctx, item):
    look = lambda: items.nothing_running(ctx, items.get(ctx, item))  # noqa: E731
    assert look() == items.NOTE
    task = workers.create_task(ctx, "Pay", "pay them", "pip", item)
    dispatch = workers.start(ctx, task, "w1")
    assert look() is None
    workers.finish(ctx, task, dispatch, "w1", True, "paid")
    assert look() == items.NOTE
    triggers.create(ctx, "pip", "once", "Reply from the courier", {"by": ctx.now() + 60, "match": {}}, item)
    assert look() is None


def test_the_note_is_said_once_per_version(ctx, item):
    [idle] = items.idle_notes(ctx)
    items.noted(ctx, item, idle["version"])
    assert items.idle_notes(ctx) == []
    items.set_status(ctx, item, idle["version"], "working", "pip")
    assert len(items.idle_notes(ctx)) == 1


def test_question_and_answer(ctx, item):
    first = items.ask(ctx, item, 2, "Cancel or wait?", ["Cancel", "Wait"], "pip", "owner")
    with pytest.raises(Refused, match="open question"):
        items.set_status(ctx, item, 3, "waiting", "pip")
    second = items.ask(ctx, item, 3, "Cancel, wait or refund?", ["Cancel", "Wait", "Refund"], "pip", "owner")
    with pytest.raises(Refused, match="not the open question"):
        items.answer(ctx, item, first, "Wait", "pip")
    assert items.answer(ctx, item, second, "Wait", "pip") == "accepted"
    assert items.answer(ctx, item, second, "Wait", "pip") == "duplicate"
    assert items.get(ctx, item)["status"] == "working"


def test_owed_mail_is_sent_once_even_after_a_crash_between_post_and_mark(ctx, item):
    items.set_status(ctx, item, 2, "waiting", "owner", tell="pip")
    [event] = ctx.rows("SELECT * FROM item_event WHERE mail='owed'")
    items.send_owed_mail(ctx)
    # As if we had died after the post and before the mark:
    ctx.db.execute("UPDATE item_event SET mail='owed' WHERE id=?", (event["id"],))
    items.send_owed_mail(ctx)
    assert len(ctx.rows("SELECT * FROM mail WHERE to_addr='pip'")) == 1


def test_an_item_with_a_live_worker_cannot_be_closed(ctx, item):
    workers.start(ctx, workers.create_task(ctx, "Pay", "", "pip", item), "w1")
    with pytest.raises(Refused, match="live worker"):
        items.set_status(ctx, item, 2, "done", "pip")
