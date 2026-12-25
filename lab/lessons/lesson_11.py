"""Lesson 11: busy, healthy, and getting nowhere."""

from lab.clock import DAY, MINUTE
from lab.lessons import shop
from lab.lessons.base import Lesson, Task, Variant

DOWN = (("error_500", {"service": "orders", "action": "get", "for_seconds": 150 * MINUTE}, 999),)

LESSON = Lesson(
    number=11,
    title="Going in circles",
    question="The heartbeat is perfect and the tokens burn. How do we notice that nothing moves?",
    look_at=(
        "The search says: try a different query. So it does, for ever, with slightly new words.",
        "Comparing calls would miss it, because no two are equal. We compare answers: nothing new came in.",
        "First the agent is told, with facts. If that does not help, a person is asked.",
        "The last two variants take a service down for two and a half hours. Count the calls that reached it.",
        "Run step 7 again without the rules: it says that it waits, and does not know the tool for it.",
    ),
    concepts=("stuck", "breaker", "retry", "lease"),
    variants=(
        Variant("Only a step limit", off=("stuck_detection",), expect="25 steps of searching, then failed."),
        Variant("Progress is measured", expect="Told after 3 empty steps, it asks the supplier and gets the number."),
        Variant(
            "Service down, no breaker", off=("circuit_breaker",), faults=DOWN, expect="12 calls into a dead service."
        ),
        Variant(
            "Service down, with breaker", faults=DOWN, expect="6 calls. After the first 4 only one probe at a time."
        ),
    ),
    world={
        "suppliers": shop.SUPPLIERS,
        "orders": [shop.LATE_ORDER],
        "documents": [shop.invoice(203, "Tidewater Boxes", "96.20")],
        "reactions": [
            {
                "recipient": "hello@tidewater.example",
                "delay": DAY / 4,
                "mail": {"subject": "Re: note", "body": "The number of the delivery note for ORD-77 is DN-4410."},
            }
        ],
    },
    settings={"max_steps": 25},
    tasks=(
        Task(
            "Find the delivery note number for ORD-77 and write it on the order.",
            [{"check": "order", "id": "ORD-77", "status": "note DN-4410"}, *shop.ALWAYS],
        ),
    ),
)
