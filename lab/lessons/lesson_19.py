"""Lesson 19: a job of days, and nobody who was there on the first one."""

import sqlite3
from typing import Any

from lab import runs
from lab.bot.ctx import Ctx
from lab.lessons import shop
from lab.lessons.base import Lesson, Variant
from lab.runs import Session
from lab.shift import foreman

GOAL = "Move our standing orders to North Quay Couriers. They are on the list D-61."
WHAT = ("wrapping paper", "receipt rolls", "new novels", "school books", "small boxes", "large boxes")
WHO = ("Dockside Paper", "Dockside Paper", "Lantern Press", "Lantern Press", "Tidewater Boxes", "Tidewater Boxes")
MAIL = {str(row["name"]): row["email"] for row in shop.SUPPLIERS}
ORDERS: list[dict[str, Any]] = [
    {"id": f"ORD-{61 + n}", "title": WHAT[n], "supplier": WHO[n], "status": "old courier", "version": 1}
    for n in range(6)
]
LIST = "Standing orders:\n" + "\n".join(f"{order['id']}, write to {MAIL[order['supplier']]}" for order in ORDERS)


def _setup(conn: sqlite3.Connection, session: Session) -> list[str]:
    return [foreman.start(Ctx(conn, session), GOAL)]


def _person(play: Any) -> bool:
    """Nothing to decide. The later sessions are added to what is shown at the end."""
    play.run_ids[:] = [run.id for run in runs.in_session(play.conn, play.session_id)]
    return False


LESSON = Lesson(
    number=19,
    title="Hand over the shift",
    question="The job takes days, and every morning somebody new comes in. What must be on the table?",
    look_at=(
        "Step 1 of each new session, Context: all that it knows. Compare it in the three variants.",
        "Variant 1: count the mails in the outbox. Each new session looks at the orders first, and still two suppliers"
        " are told twice: a mail had gone out, and the session ended before it changed the order.",
        "Variant 2: the note is true. Every word of it. And the job stops halfway.",
        "Variant 3, the first run: nothing is done yet, but it is written down what done means.",
        "Variant 3, the checker: it gets the contract and not the note. It finds the order that said 200 OK and did"
        " not move.",
        "Variant 3, the last worker: it mends one order, and does not write to the supplier again.",
    ),
    concepts=("contract", "recovery-note", "checker"),
    variants=(
        Variant(
            "Start from the end of the old chat",
            settings={"handover": "last_words"},
            expect="Work that was cut in the middle is done again: 8 mails where 6 were needed.",
        ),
        Variant(
            "A friendly note",
            settings={"handover": "loose_note"},
            expect="The note says what is done and not what is open. The next session says done, with 2 of 6 moved.",
        ),
        Variant(
            "Contract, plan, note, checker",
            faults=(("says_ok_does_nothing", {"service": "orders", "action": "set", "order_id": "ORD-64"}, 1),),
            expect="Six mails, six orders moved. One of them only after the checker looked.",
        ),
    ),
    settings={"max_steps": 7},  # a session is short here, so that the job needs three of them
    world={
        "suppliers": shop.SUPPLIERS,
        "orders": ORDERS,
        "documents": [{"id": "D-61", "title": "Standing orders", "body": LIST}],
    },
    setup=_setup,
    person=_person,
)
