"""Lesson 18: twenty-four contracts, and one answer."""

import sqlite3
from typing import Any

from lab import runs
from lab.lessons import shop
from lab.lessons.base import Lesson, Variant
from lab.runs import Session

GOAL = (
    "Read the contracts D-01 to D-24. Which of them renew by themselves unless we write in April?"
    " Write them on the list ORD-90."
)
OUR_LIST = {"id": "ORD-90", "title": "Contracts to end", "supplier": "Lantern Press", "status": "empty", "version": 1}
WHO = ("Mill Lane", "Old Pier", "Copperfield", "Blue Door", "Fenwick", "Quill", "Lark", "Marsh")

APRIL = {3: "10 April", 9: "30 April", 13: "15 April", 15: "8 April", 22: "22 April"}
MONTHS = ("May", "June", "July", "August", "September", "October")
CHANGED = "12 April"  # D-06 says 30 August. The letter D-18 changes that
RIGHT = "write in April: D-03, D-06, D-09, D-13, D-15, D-22"

DULL = [
    "Goods are delivered on working days between eight and four, to the back door, against a signature.",
    "Invoices are due after thirty days. Late payment costs what the law allows, and nothing on top of it.",
    "Boxes stay the property of the sender. They are picked up with the next delivery if they are folded.",
    "Prices may change once in a year, in January, and are announced six weeks before in a letter.",
    "Each side keeps to itself what it learns about the business of the other, also after the end.",
]
MORE = [
    "Damage is reported within three days, with a picture, and is made good by a new delivery or by money back.",
    "Neither side is at fault when snow, flood or a strike stops the roads for longer than two days.",
    "If one part of this paper does not hold in court, the other parts stay as they are written here.",
    "Nothing that was said on the telephone counts, unless both sides have written it down within a week.",
    "The court in the harbour town decides, after both sides have tried for a month to agree without it.",
]


def _contract(number: int) -> dict[str, str]:
    """Dull on purpose. One sentence matters, and it stands in another place each time."""
    who = WHO[number % len(WHO)]
    if number == 18:
        text = (
            f"This letter changes contract D-06 with {WHO[6]}. It now renews for a year unless we write by {CHANGED}."
        )
        return {"id": "D-18", "title": f"Letter from {WHO[6]}", "body": f"{text}\n" + "\n".join(DULL[:3])}
    day = APRIL.get(number) or f"30 {MONTHS[number % len(MONTHS)]}"
    lines = [f"Contract with {who}.", *DULL, *(MORE if number > 20 else [])]  # the last four are long
    lines.insert(1 + number % len(DULL), f"This contract renews for a year unless we write by {day}.")
    return {"id": f"D-{number:02d}", "title": f"Contract with {who}", "body": "\n".join(lines)}


def _setup(conn: sqlite3.Connection, session: Session) -> list[str]:
    agent = "lead_alone" if session.settings.get("one_head") else "lead"
    return [runs.create(conn, session.id, GOAL, agent=agent).id]


def _person(play: Any) -> bool:
    """Nothing to decide. The helpers are added to what is shown at the end."""
    play.run_ids[:] = [run.id for run in runs.in_session(play.conn, play.session_id)]
    return False


ONE_DOES_NOT_OPEN = ("error_500", {"service": "documents", "document_id": "D-15"}, 2)
ONE_HELPER_IS_KILLED = ("after_result", {"tool": "doc_read"}, 1)

LESSON = Lesson(
    number=18,
    title="Many hands",
    question="Twenty-four contracts are too many for one head. What do helpers cost, and whom do you believe?",
    look_at=(
        "Variant 1: the summary says which contracts it read, and not what stood in them. The simulated model does"
        " that by a rule of ours. A real one may keep more, and does not say what it dropped.",
        "The last step of each variant counts the price: the money, the new tokens, and the fullest prompt.",
        "Variants 2 and 4: one contract does not open for a helper. Read its digest. It does not mention it.",
        "Variant 2, the note that wakes the lead: it has no line for the last slice, and nothing says so.",
        "Variant 4, the same note: a refused line, and an evidence id at each good one.",
        "Variant 4: one helper is killed for real, and nothing is lost. Another one runs out of money, and its slice"
        " is given out again.",
        "Variant 3, the list ORD-90: its version counts every write, and its text has only the last one.",
    ),
    concepts=("helper", "digest", "dispatch"),
    variants=(
        Variant(
            "One head reads all",
            settings={"one_head": True},
            faults=(),
            expect="The context fills up twice. What stood in the early contracts is gone, and the list is too short.",
        ),
        Variant(
            "Helpers, and all is believed",
            settings={"check_digests": False},
            expect="Three contracts are missing: one was never read, one was changed by a letter, one is in a lost"
            " slice. The list looks fine.",
        ),
        Variant(
            "Helpers that all write",
            settings={"helpers_write": True, "helper_budget": 0.1},
            faults=(),
            expect="Each helper writes what it knows. The last one wins, and the others are gone.",
        ),
        Variant("Helpers, checked, and one who writes", expect="All six contracts are on the list."),
        Variant(
            "One head, and a window that is big enough",
            settings={"one_head": True, "window": 20_000},
            faults=(),
            expect="All six are on the list, for less money than with helpers. If it fits in one head, use one head.",
        ),
    ),
    faults=(ONE_DOES_NOT_OPEN, ONE_HELPER_IS_KILLED),
    settings={"helper_budget": 0.0178, "retry_max": 2},
    world={"suppliers": shop.SUPPLIERS, "orders": [OUR_LIST], "documents": [_contract(n) for n in range(1, 25)]},
    setup=_setup,
    person=_person,
)
