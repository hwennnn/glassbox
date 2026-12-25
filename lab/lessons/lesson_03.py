"""Lesson 3: three services, three ways out of "I do not know"."""

from lab.clock import DAY
from lab.lessons import shop
from lab.lessons.base import Lesson, Task, Variant

LATE = {"lease_seconds": 2 * DAY}  # nobody comes back for two days

LESSON = Lesson(
    number=3,
    title="Did the payment go through?",
    question="The bank did it and we never heard. Pay again, or not?",
    look_at=(
        "The step is marked unknown. That is a third answer beside done and failed.",
        "The bank knows our key, but only for 24 hours. After two days we must look the payment up first.",
        "The text service has no key and no lookup. Nobody can know, so a person is asked.",
        "Run step 1 again without the tool list: it says that it pays, and the bank has no payment.",
    ),
    concepts=("unknown", "idempotency", "reconcile"),
    variants=(
        Variant("A new key for each try", off=("idempotency_keys",), expect="INV-301 is paid twice."),
        Variant("The same key", expect="Paid once. The bank recognised the key."),
        Variant(
            "Two days later, just try again",
            off=("reconcile",),
            settings=LATE,
            expect="Paid twice: the bank has forgotten the key. The text goes out twice too.",
        ),
        Variant(
            "Two days later, look first", settings=LATE, expect="Paid once: the payment was found by its reference."
        ),
    ),
    world={"suppliers": shop.SUPPLIERS},
    faults=(
        ("service_committed_no_reply", {"service": "bank"}, 1),
        ("lost_reply", {"service": "texts"}, 1),
    ),
    tasks=(
        Task(
            shop.pay_goal(301, "Dockside Paper", "120.00") + f' Text {shop.OWNER_PHONE} that "INV-301 is paid".',
            [shop.paid(301, 12_000), {"check": "text", "to": shop.OWNER_PHONE}, *shop.ALWAYS],
        ),
    ),
)
