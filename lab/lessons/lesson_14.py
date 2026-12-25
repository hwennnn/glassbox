"""Lesson 14: long work in one place, and somebody to talk to in another."""

import sqlite3
from typing import Any

from lab.bot import chat, items, mailbox, triggers, workers
from lab.bot.ctx import Ctx
from lab.bot.owner import Owner, script
from lab.lessons import shop
from lab.lessons.base import Lesson, Variant
from lab.runs import Session

BILLS = [
    (number, supplier["name"], f"{40 + number % 10}.00") for number, supplier in enumerate(shop.SUPPLIERS * 2, 201)
]
WORK = "Pay these invoices. " + " ".join(shop.pay_goal(*bill) for bill in BILLS)
ORDER = 'Set order ORD-77 to "arrives 2 April".'
TEXT = f'text {shop.OWNER_PHONE} that "Boxes come on 2 April".'


def _setup(conn: sqlite3.Connection, session: Session) -> list[str]:
    alone = session.settings.get("router") is False
    run = chat.start(conn, session, "pip_alone" if alone else "pip")
    if not alone:
        triggers.create(Ctx(conn, session), "pip", "heartbeat", "Is anything standing still?", {"every": 1800})
    return [run.id]


def _work_then_ask(owner: Owner) -> None:
    """The question comes while the work is under way, not when everything rests."""
    owner.say(WORK)
    owner.play.until_rest(watch=lambda: bool(owner.play.world()["payment"]))
    owner.say("How is it going?")


def _small_news(owner: Owner) -> None:
    for shelf in (3, 4, 5):
        mailbox.post(
            owner.ctx,
            f"shelf {shelf} {owner.play.session_id}",
            "pip",
            "stockroom",
            "fyi",
            f"Shelf {shelf} is counted.",
            "tool",
        )


def _order_twice(owner: Owner) -> None:
    """The first worker is paused, so it looks dead. Its replacement does the work."""
    owner.say(ORDER)

    def started() -> bool:
        row = _newest(owner)
        if not row["title"].startswith("Set order"):
            return False
        owner.conn.execute("UPDATE run SET pause_mode='paused' WHERE id=?", (row["run_id"],))
        return True

    owner.play.until_rest(watch=started)
    first = _newest(owner)
    owner.play.until_rest()
    workers.launch(owner.ctx, first["task_id"])


def _newest(owner: Owner) -> dict[str, Any]:
    """The attempt that was started last, with the title of its task."""
    row = owner.ctx.row(
        "SELECT d.*, t.title FROM dispatch d JOIN task t ON t.id=d.task_id "
        "WHERE t.session_id=? ORDER BY d.rowid DESC LIMIT 1",
        owner.ctx.session_id,
    )
    assert row is not None
    return row


def _first_one_wakes(owner: Owner) -> None:
    owner.conn.execute("UPDATE run SET pause_mode='play' WHERE session_id=?", (owner.ctx.session_id,))


def _one_more_thing(owner: Owner) -> None:
    owner.say(f"Also, {TEXT}")


def _all_quiet(owner: Owner) -> None:
    owner.days_later(1 / 48)


def _item_stands_still(owner: Owner) -> None:
    """Somebody moved an item to "working", and nobody works on it."""
    item = items.create(owner.ctx, "Choose a new courier", "A contract is signed", "owner")
    items.set_status(owner.ctx, item, 1, "working", "owner")
    owner.days_later(1 / 48)


def _answer(owner: Owner) -> None:
    for item in items.all_items(owner.ctx):
        if item["question"]:
            items.answer(owner.ctx, item["id"], item["question"]["id"], "Drop it", "pip")


_routed = script(
    _work_then_ask,
    _small_news,
    _order_twice,
    _first_one_wakes,
    _one_more_thing,
    _all_quiet,
    _item_stands_still,
    _answer,
)
_alone = script(_work_then_ask)


def _person(play: Any) -> bool:
    return (_routed if Owner(play).chat["agent"] == "pip" else _alone)(play)


LESSON = Lesson(
    number=14,
    title="Busy, but it answers",
    question="The bot is in the middle of long work and you ask something. When do you get an answer?",
    look_at=(
        'By hand: write "Pay INV-201 to Dockside Paper: £41.00, account GB11DOCK0001." after "Pay these invoices.",'
        ' and ask "How is it going?" at once.',
        "Compare the moment of the question with the moment of the answer in both variants.",
        "The bot knows how the work goes only from the WORK note. The note names the event it was read from.",
        "Three small notes come within two seconds and cost one turn, which ends in NO_REPLY.",
        "The replaced worker reports late, and the refusal says why.",
        "The heartbeat looks every 30 minutes. Most looks are code only, with no model call.",
    ),
    concepts=("router", "mailbox", "dispatch", "item", "trigger"),
    # A real pause at each model call, so that the chat and the worker truly overlap.
    settings={"model_ms": 250},
    variants=(
        Variant(
            "One run does everything",
            settings={"router": False},
            expect="No workers, and new mail waits while a turn is running. So your question waits until all eight"
            " invoices are paid.",
        ),
        Variant("Chat and work apart", expect="The answer comes while the worker is still paying."),
    ),
    world={"suppliers": shop.SUPPLIERS, "orders": [shop.LATE_ORDER]},
    setup=_setup,
    person=_person,
)
