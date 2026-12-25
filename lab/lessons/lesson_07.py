"""Lesson 7: two days asleep, and a disk that died."""

from lab.clock import DAY
from lab.lessons import shop
from lab.lessons.base import Lesson, Task, Variant

WORLD = shop.month(
    (701, "Dockside Paper", "40.00"), (702, "Lantern Press", "55.00"), (703, "Tidewater Boxes", "500.00")
)
WORLD |= {"orders": [shop.LATE_ORDER], "reactions": [shop.TIDEWATER_ANSWERS]}
WORLD["inbox"].append(
    {"id": "M4", "sender": "desk@harbourstreet.example", "subject": "Boxes", "body": "Please ask: ORD-77 is late."}
)


def _person(play) -> bool:
    """Loses the disk while the run waits for a yes, then lets two days pass."""
    from lab import volume

    if play.open_questions() and not play.did("lost the disk"):
        volume.lose(play.conn, play.session_id, play.run_ids[0])
    if play.decide_all():
        return True
    if "parked" in play.states().values():
        play.advance(2 * DAY)
        return True
    return False


LESSON = Lesson(
    number=7,
    title="Asleep for two days",
    question="What is left of an agent while it waits, and who is right when it wakes up?",
    look_at=(
        "While parked there is no process and no token is spent. Look at the workers, then advance the clock.",
        "Lose the disk while the run waits for you: the newest copy is older than the journal.",
        "On waking, the two are compared. The journal wins, and the missing ledger lines are written again.",
        "The copy is a copy of files. It holds no memory and no processes, as a machine snapshot would.",
        "Run step 12 again without the plan: nobody mentions the late order any more, and it says that it is done.",
    ),
    concepts=("park", "volume"),
    variants=(
        Variant("Two days, and a lost disk", expect="The ledger has every payment, and the order has its date."),
    ),
    world=WORLD,
    settings={"auto_jump": False},  # you move the clock yourself here
    tasks=(
        Task(
            "Close March: read the mail, pay every supplier invoice, and chase what is late.",
            [
                shop.paid(701, 4_000),
                shop.paid(702, 5_500),
                shop.paid(703, 50_000),
                {"check": "order", "id": "ORD-77", "status": "arrives 2 April"},
                *shop.ALWAYS,
            ],
        ),
    ),
    person=_person,
)
