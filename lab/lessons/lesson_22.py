"""Lesson 22: one job of three kills every worker that touches it."""

from typing import Any

from lab.lessons import shop
from lab.lessons.base import Lesson, Task, Variant


def _person(play: Any) -> bool:
    """Reads the card on the shelf, and sends the job again."""
    from lab.policy import approvals

    questions = play.open_questions()
    for q in questions:
        approvals.decide(
            play.conn, q["id"], "answer", q["args_hash"], answer="The page has its text now. Send it again."
        )
    return bool(questions)


def _empty(times: int) -> tuple[tuple[str, dict[str, Any], int], ...]:
    """The page comes without text so many times. After that the supplier has sent it again."""
    return (("empty_page", {"service": "documents", "document_id": "D-2201"}, times),)


LESSON = Lesson(
    number=22,
    title="The job that kills every worker",
    question="Three jobs in a row, one worker. The first job crashes whoever touches it. What happens to the others?",
    look_at=(
        "The page D-2201 has no text in it. Our own code does not expect that, and the process really dies.",
        "Variant 1: the job is first in the row, so it is handed out first, each time. Two good jobs wait six minutes.",
        "Variant 2: after a crash the job waits, longer each time. The others get their turn.",
        "After three tries it lies on the shelf, with its last error. Nothing runs until you send it again.",
        "No tokens are lost: the choice of the model is in the journal, and each new worker reads it back.",
    ),
    concepts=("poison", "crash", "retry"),
    variants=(
        Variant(
            "Try again at once, for ever",
            off=("try_budget",),
            faults=_empty(12),
            expect="Twelve workers die on the same page. Only when it is mended do the others get their money.",
        ),
        Variant(
            "Three tries, longer waits, and a shelf",
            faults=_empty(3),
            expect="The good jobs are paid at once. The bad one waits on the shelf, and ends when you send it again.",
        ),
    ),
    world={"suppliers": shop.SUPPLIERS, "documents": [shop.invoice(2201, "Lantern Press", "75.00")]},
    settings={"one_by_one": True, "crash_wait": 60.0, "shelf": True},
    tasks=(
        Task("Pay the invoice in document D-2201.", [shop.paid(2201, 7_500), *shop.ALWAYS]),
        Task(shop.pay_goal(2202, "Dockside Paper", "30.00"), [shop.paid(2202, 3_000), *shop.ALWAYS]),
        Task(shop.pay_goal(2203, "Tidewater Boxes", "45.00"), [shop.paid(2203, 4_500), *shop.ALWAYS]),
    ),
    person=_person,
)
