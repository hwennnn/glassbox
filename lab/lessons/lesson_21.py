"""Lesson 21: two of three things are done, and the third cannot be."""

import sqlite3
from typing import Any

from lab import runs
from lab.lessons import shop
from lab.lessons.base import Lesson, Variant
from lab.runs import Session

GOAL = "Get the shelves here on 2 April. Order ORD-21, pay INV-2101 and book the van VAN-9."
GOAL += " " + shop.pay_goal(2101, "Tidewater Boxes", "180.00")
WHOLE = {"check": "whole_job", "order": "ORD-21", "reference": "INV-2101", "amount": 18_000, "van": "VAN-9"}


def _setup(conn: sqlite3.Connection, session: Session) -> list[str]:
    checks: list[dict[str, Any]] = [WHOLE, *shop.ALWAYS]
    return [runs.create(conn, session.id, GOAL, agent="errands", acceptance=checks, pause_mode="paused").id]


KILLED = (("service_committed_no_reply", {"service": "bank", "action": "refund"}, 1),)

LESSON = Lesson(
    number=21,
    title="Undo half a job",
    question="Order, pay, book. The order is in, the money is gone, and there is no van. What now?",
    look_at=(
        "The van is full. That is a clear no: trying again will not help.",
        "Variant 1: shelves are ordered and paid, and nobody can bring them. The run asks you what to do.",
        "Variant 2 takes it back, newest first, and is killed after the bank gave the money back. The next worker asks"
        " with a new key, and the money comes back twice.",
        "Variant 3: the same kill. Each opposite has its own line in the journal and its own key, so it happens once.",
        "Nothing is rubbed out. The bank shows the payment and the refund, and the ledger has a second line.",
    ),
    concepts=("undo", "idempotency", "journal"),
    variants=(
        Variant("Leave it half done", off=("undo",), faults=(), expect="Ordered and paid, and no van."),
        Variant(
            "Take it back, with a new key for each try",
            off=("idempotency_keys",),
            faults=KILLED,
            expect="Killed in the middle, and the money comes back twice.",
        ),
        Variant("Take it back, each thing once", faults=KILLED, expect="Killed in the middle, and still each once."),
    ),
    world={
        "suppliers": shop.SUPPLIERS,
        "orders": [
            {"id": "ORD-21", "title": "3 shelves", "supplier": "Tidewater Boxes", "status": "new", "version": 1},
            {
                "id": "VAN-9",
                "title": "Van on 2 April",
                "supplier": "North Quay Couriers",
                "status": "full",
                "version": 1,
            },
        ],
    },
    settings={"all_or_nothing": True},
    setup=_setup,
)
