"""Lesson 6: one changing line near the top, and every call pays full price."""

from lab.lessons import shop
from lab.lessons.base import Lesson, Task, Variant

LESSON = Lesson(
    number=6,
    title="The price of a changed byte",
    question="Why does the same work cost twice as much when the clock stands at the top?",
    look_at=(
        "A prompt cache reuses equal bytes from the very start, and stops at the first difference.",
        "Look for the mark: the prefix broke here. In the first variant it is block 2, every time.",
        "In the third variant the bytes are equal, but one call took six minutes and the entry ran out.",
        "Prices are made up. The ratios (write 1.25, read 0.1) are usual ones.",
        "Every block costs money at every step. Run one again without the pinned facts: here nothing changes.",
    ),
    concepts=("cache", "context"),
    variants=(
        Variant(
            "The clock in the first lines", off=("stable_prefix",), expect="Almost nothing is read from the cache."
        ),
        Variant("The clock at the end", expect="The same steps, for less than half the price."),
        Variant(
            "One slow call",
            faults=(("slow", {"service": "documents", "action": "read", "seconds": 360}, 1),),
            expect="One full rewrite after the slow call, then cheap again.",
        ),
    ),
    world=shop.month(
        (601, "Dockside Paper", "40.00"),
        (602, "Lantern Press", "55.00"),
        (603, "Tidewater Boxes", "31.00"),
        (604, "North Quay Couriers", "22.00"),
    ),
    settings={"window": 20_000},
    tasks=(
        Task(
            "Close March: read the mail and pay every supplier invoice.",
            [shop.paid(601, 4_000), shop.paid(602, 5_500), shop.paid(603, 3_100), shop.paid(604, 2_200), *shop.ALWAYS],
        ),
    ),
)
