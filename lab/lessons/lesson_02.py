"""Lesson 2: the worker is killed twice, and the run does not notice."""

from lab.lessons import shop
from lab.lessons.base import Lesson, Task, Variant

LESSON = Lesson(
    number=2,
    title="Killed halfway",
    question="The process dies in the middle of a step. What does the next one know, and what does it do again?",
    look_at=(
        "The first SIGKILL comes after the payment was saved: the new worker reads it back.",
        "The second comes after the mail server answered and before we read it. The journal has an intent only.",
        "With the journal on, the outbox is searched first. With it off, the supplier gets two mails.",
        "Run step 2 again without the rules: nobody tells it about the ledger, so the payment is not written down.",
    ),
    concepts=("journal", "crash", "replayed", "unknown"),
    variants=(
        Variant("No intent is written", off=("journal",), expect="One payment, but the same mail twice."),
        Variant("With the journal", expect="One payment and one mail."),
    ),
    world={"suppliers": shop.SUPPLIERS},
    faults=(
        ("after_result", {"tool": "bank_pay"}, 1),
        ("service_committed_no_reply", {"service": "mail"}, 1),
    ),
    tasks=(
        Task(
            shop.pay_goal(301, "Dockside Paper", "120.00") + ' Mail accounts@dockside.example that "INV-301 is paid".',
            [shop.paid(301, 12_000), {"check": "mail", "to": "accounts@dockside.example", "times": 1}, *shop.ALWAYS],
        ),
    ),
)
