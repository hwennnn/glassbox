import pytest

from lab.bot import triggers
from lab.bot.ctx import Refused
from tests.bot.conftest import wait


def outcomes(ctx):
    return [row["outcome"] for row in ctx.rows("SELECT outcome FROM trigger_firing ORDER BY id")]


def test_two_days_asleep_is_one_wake_not_many(ctx):
    triggers.create(ctx, "pip", "timer", "Hourly", {"every": 3600})
    wait(ctx, 2 * 86400 + 10)
    assert len(triggers.fire_due(ctx)) == 1
    assert triggers.fire_due(ctx) == []
    assert triggers.next_wake(ctx) > ctx.now()


def test_the_same_event_wakes_once(ctx):
    triggers.create(ctx, "pip", "event", "Mail from Atlas", {"match": {"from": "atlas"}})
    for _ in range(3):
        triggers.on_event(ctx, "inbox:7", {"from": "Atlas Paper", "text": "invoice"})
    triggers.on_event(ctx, "inbox:8", {"from": "Kite Press", "text": "hello"})
    assert outcomes(ctx) == ["woke", "duplicate", "duplicate", "no_match"]
    assert len(ctx.rows("SELECT * FROM mail")) == 1


def test_a_one_time_wait_ends_with_the_event_or_the_deadline_not_both(ctx):
    triggers.create(ctx, "pip", "once", "Courier", {"match": {"from": "courier"}, "by": ctx.now() + 100})
    assert triggers.on_event(ctx, "inbox:1", {"from": "courier", "text": "Tuesday"})
    wait(ctx, 200)
    assert triggers.fire_due(ctx) == []
    triggers.create(ctx, "pip", "once", "Courier", {"match": {"from": "courier"}, "by": ctx.now() + 100})
    wait(ctx, 200)
    assert len(triggers.fire_due(ctx)) == 1
    assert triggers.on_event(ctx, "inbox:2", {"from": "courier", "text": "late"}) == []


def test_a_wait_needs_a_deadline(ctx):
    with pytest.raises(Refused, match="deadline"):
        triggers.create(ctx, "pip", "once", "Courier", {"match": {}})


def test_the_heartbeat_is_quiet_until_something_is_wrong(ctx):
    triggers.create(ctx, "pip", "heartbeat", "Stuck?", {"every": 1800})
    wait(ctx, 1800)
    assert triggers.fire_due(ctx, look=list) == []
    wait(ctx, 1800)
    assert len(triggers.fire_due(ctx, look=lambda: ["item1 is idle"])) == 1
    assert outcomes(ctx) == ["quiet", "woke"]


def test_booking_the_same_purpose_again_moves_it(ctx):
    for n in range(5):
        triggers.create(ctx, "pip", "timer", "Check the till", {"every": 3600 + n}, key="till")
    assert len(ctx.rows('SELECT * FROM "trigger"')) == 1
    for n in range(triggers.MAX_PENDING - 1):
        triggers.create(ctx, "pip", "timer", str(n), {"every": 3600})
    with pytest.raises(Refused, match="already has"):
        triggers.create(ctx, "pip", "timer", "one more", {"every": 3600})
