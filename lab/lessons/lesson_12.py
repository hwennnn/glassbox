"""Lesson 12: two runs, and money for one."""

from lab.lessons import shop
from lab.lessons.base import Lesson, Task, Variant


def _task(first: int) -> Task:
    goal = " ".join(shop.pay_goal(first + n, "Dockside Paper", "10.00") for n in range(8))
    return Task(goal, [shop.paid(first + n, 1_000) for n in range(8)], budget_limit=0.045)


LESSON = Lesson(
    number=12,
    title="Money for one",
    question="Two runs look at the same purse at the same time. Who may spend?",
    look_at=(
        "Without reserving, both look, both see enough, and the limit is broken before anyone counts.",
        "With reserving, a run takes its whole ceiling out of the purse before its first call.",
        "The second run is refused at the start, not halfway. The step shows the sum.",
        "Try cancel and the kill switch here too: what is under way is settled first.",
    ),
    concepts=("budget", "cancel", "kill-switch"),
    variants=(
        Variant(
            "Look, spend, count",
            off=("budget_reserve",),
            expect="Both start, and the shared limit is broken before anyone counts.",
        ),
        Variant("Set aside, spend, settle", expect="One run finishes. The other is refused before its first call."),
    ),
    world={"suppliers": shop.SUPPLIERS},
    session_budget=0.046,
    settings={"reserved_output": 200},
    tasks=(_task(1201), _task(1221)),
)
