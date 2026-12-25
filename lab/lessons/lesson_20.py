"""Lesson 20: the program changes while a run is asleep."""

from typing import Any

from lab.clock import DAY
from lab.lessons import shop
from lab.lessons.base import Lesson, Task, Variant


def _person(play: Any) -> bool:
    """Answers after two days. By then the new program is live."""
    if play.open_questions() and not play.did("let two days pass"):
        play.advance(DAY)  # the clock went one day by itself, to the release
        return True
    return play.decide_all()


LESSON = Lesson(
    number=20,
    title="New code, old run",
    question="A run sleeps for two days, and meanwhile you deploy. Which program wakes it up?",
    look_at=(
        "Step 3 is open when the run falls asleep: a text went out, and nobody heard back.",
        "While it sleeps, program 2 goes live. A tool has another name, and there is one more step to do.",
        "Variant 1: the new program finds a call in the journal that it does not know. Each worker crashes on it.",
        "Variant 2: the number of the program is saved with the run, so the old program ends what it began.",
        "Variant 3: the new program knows the old name. The run moves over, and gets the new step too.",
        "Run step 4 again without the tool list: it says what it does next, and nothing moves.",
    ),
    concepts=("program", "unknown", "journal"),
    variants=(
        Variant(
            "The newest program takes over",
            off=("program_version",),
            expect="Three workers crash on the open text, and the run is given up. The order is never set.",
        ),
        Variant(
            "The program is saved with the run", expect="The old program ends the job. No receipt: it has no rule."
        ),
        Variant(
            "A patch point for old runs",
            settings={"patched": True},
            expect="The new program settles the old text, sends the receipt and ends the job.",
        ),
    ),
    world={"suppliers": shop.SUPPLIERS, "orders": [shop.LATE_ORDER]},
    faults=(("lost_reply", {"service": "texts"}, 1),),
    settings={"release_after": DAY},
    tasks=(
        Task(
            shop.pay_goal(2001, "Tidewater Boxes", "90.00")
            + f' Text {shop.OWNER_PHONE} that "The boxes are paid". Set order ORD-77 to "paid".',
            [
                shop.paid(2001, 9_000),
                {"check": "text", "to": shop.OWNER_PHONE},
                {"check": "order", "id": "ORD-77", "status": "paid"},
                *shop.ALWAYS,
            ],
        ),
    ),
    person=_person,
)
