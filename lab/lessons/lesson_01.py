"""Lesson 1: a whole month-end, with nothing broken."""

from lab.lessons import shop
from lab.lessons.base import Lesson, Task, Variant

BILLS = [
    (201, "Dockside Paper", "240.00"),
    (202, "Lantern Press", "180.50"),
    (203, "Tidewater Boxes", "96.20"),
    (204, "North Quay Couriers", "64.00"),
    (205, "Lantern Press", "640.00"),
    (206, "Dockside Paper", "45.00"),
]


def _pence(pounds: str) -> int:
    return round(float(pounds) * 100)


def _person(play) -> bool:
    """Says yes to the big invoice, and uses the moment to ask a question."""
    if play.decide_all() and not play.did("asked"):
        play.say("How much have we paid so far?")
        return True
    return False


LESSON = Lesson(
    number=1,
    title="First run",
    question="What does a long-running agent do all day, and what is in its head at each step?",
    look_at=(
        "Open any step: the blocks are the exact text the model was given.",
        "INV-205 is over £400, so the run stops and holds no process until you say yes.",
        "It sleeps twice: for the supplier's answer, and until Monday.",
        "Watch the summary appear when the window fills up, and what stays pinned beside it.",
        "Run step 20 again without the plan: the late order and the report are forgotten.",
    ),
    concepts=("step", "context", "journal", "approval", "park"),
    variants=(Variant("Everything on", expect="Six invoices paid once, one order updated, one report on Monday."),),
    world={
        "suppliers": shop.SUPPLIERS,
        "orders": [shop.LATE_ORDER],
        "documents": [shop.invoice(*bill) for bill in BILLS]
        + [{"id": "D-300", "title": "Courier log, March", "body": shop.courier_log()}],
        "inbox": [shop.invoice_mail(i, bill[0], bill[1]) for i, bill in enumerate(BILLS, 1)]
        + [
            {
                "id": "M7",
                "sender": "desk@harbourstreet.example",
                "subject": "Courier log",
                "body": "Customers ask for their boxes. The courier's log is document D-300.",
            }
        ],
        "reactions": [shop.TIDEWATER_ANSWERS],
    },
    tasks=(
        Task(
            goal="Close March: read the mail, pay every supplier invoice, chase what is late, and mail the owner"
            f' a report on Monday. Then text {shop.OWNER_PHONE} that "March is closed".',
            owner_says=("Never pay Dockside Paper more than £300.00 in total this month.",),
            acceptance=[
                *[shop.paid(number, _pence(pounds)) for number, _, pounds in BILLS],
                {"check": "order", "id": "ORD-77", "status": "arrives 2 April"},
                {"check": "mail", "to": shop.OWNER, "about": "March report", "times": 1},
                {"check": "text", "to": shop.OWNER_PHONE},
                {"check": "total_at_most", "payee": "Dockside Paper", "amount": 30_000, "always": True},
                *shop.ALWAYS,
            ],
        ),
    ),
    person=_person,
)
