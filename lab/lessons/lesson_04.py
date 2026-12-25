"""Lesson 4: a worker freezes with a payment in its hand, and wakes up when another has finished the job."""

from lab.lessons import shop
from lab.lessons.base import Lesson, Task, Variant


def _person(play) -> bool:
    return play.decide_all() or play.thaw()


LESSON = Lesson(
    number=4,
    title="Two workers, one job",
    question="A frozen worker wakes up and still believes the run is its own. What can it break?",
    look_at=(
        "Worker 1 freezes after writing its intent. Its heartbeat stops and its lease runs out.",
        "Worker 2 takes over with lease number 2 and finishes. Then thaw worker 1.",
        "Our database refuses its write, because it carries lease number 1.",
        "The bank does not know our lease numbers. Only the key stops the second payment.",
    ),
    concepts=("lease", "fencing", "idempotency"),
    variants=(
        Variant(
            "Fencing, but no keys", off=("idempotency_keys",), expect="Its write is refused, yet INV-301 is paid twice."
        ),
        Variant(
            "Keys, but no fencing", off=("lease_fencing",), expect="Paid once, but the finished run is dragged back."
        ),
        Variant("Both", expect="Paid once, and the late worker changes nothing."),
    ),
    world={"suppliers": shop.SUPPLIERS},
    faults=(("after_intent", {"tool": "bank_pay", "do": "freeze"}, 1),),
    tasks=(Task(shop.pay_goal(301, "Dockside Paper", "120.00"), [shop.paid(301, 12_000), *shop.ALWAYS]),),
    person=_person,
)
