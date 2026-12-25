"""Lesson 23: an alarm that rings twice, and one that does not ring at all."""

import sqlite3

from lab import alarm
from lab.clock import HOUR
from lab.lessons import shop
from lab.lessons.base import Lesson, Variant
from lab.runs import Session


def _setup(conn: sqlite3.Connection, session: Session) -> list[str]:
    return alarm.start(conn, session)


LESSON = Lesson(
    number=23,
    title="The alarm that rings twice",
    question="Pay the courier each morning at 8. Two schedulers run, and the machine is off all weekend. What is paid?",
    look_at=(
        "Each morning has an invoice of its own: INV-2327 is for Friday the 27th.",
        "Two schedulers run at once, as after a deploy that forgot to stop the old one. Both ring.",
        "Variant 1: each ring starts a run, and each run does its job well. So Friday and Monday are paid twice.",
        "Variants 2 and 3: the planned time is the key. The second ring finds a run and starts nothing.",
        "The machine is off from Friday evening to Monday morning. One rule skips the weekend, one makes up for it.",
    ),
    concepts=("due_time", "idempotency"),
    variants=(
        Variant(
            "Each ring starts a run",
            off=("due_key",),
            settings={"missed": "skip"},
            expect="Friday and Monday are paid twice, Saturday and Sunday not at all. Every run says that it is done.",
        ),
        Variant(
            "A key for each planned time, and missed ones are skipped",
            settings={"missed": "skip"},
            expect="Friday and Monday are paid once. The weekend is not paid, and Monday's run says so.",
        ),
        Variant(
            "A key for each planned time, and missed ones are made up for",
            settings={"missed": "catch_up"},
            expect="Four mornings, four payments. Two of them come late, and say how late.",
        ),
    ),
    world={"suppliers": shop.SUPPLIERS},
    settings={
        "alarm_goal": shop.pay_goal(2300, "North Quay Couriers", "15.00").replace("2300", "23DAY"),
        "alarm_checks": [c for c in shop.ALWAYS if c["check"] != "no_double_payment"],
        "machine_off": [12 * HOUR, 71.5 * HOUR],
    },
    own_clock=True,
    setup=_setup,
)
