"""Lesson 5: the summary forgets the one sentence that mattered."""

from lab.lessons import shop
from lab.lessons.base import Lesson, Task, Variant

WORLD = shop.month(
    (501, "Dockside Paper", "240.00"), (502, "Lantern Press", "90.00"), (503, "Dockside Paper", "180.00")
)
WORLD["documents"].append({"id": "D-300", "title": "Courier log", "body": shop.courier_log("all delivered")})
WORLD["inbox"].append(
    {"id": "M4", "sender": "desk@harbourstreet.example", "subject": "Courier log", "body": "The log is document D-300."}
)

LESSON = Lesson(
    number=5,
    title="Forgetting safely",
    question="The context is full. What may be forgotten, and what may not?",
    look_at=(
        "The owner said at the start: never pay Dockside Paper more than £300.00.",
        "Open the summary: it says to be careful with spending. The number is gone.",
        "With pinned facts the sentence stands in the prompt word for word, copied by code.",
        "The long courier log is on the disk; its end and its path are in the context.",
        "The third variant shows what the log costs when it stays in.",
        "Run step 7 again without the pinned facts, and later without the summary. Each holds something else.",
    ),
    concepts=("compaction", "pins", "spill"),
    variants=(
        Variant("Only a summary", off=("pinned_facts",), expect="Dockside Paper gets £420.00, over the owner's limit."),
        Variant("Pinned facts", expect="It pays £240.00, sees the limit, and asks about INV-503."),
        Variant("Pinned, but no spill", off=("spill",), expect="The same end, with a much larger context."),
    ),
    world=WORLD,
    settings={"compact_at_step": 7, "keep_steps": 1},
    tasks=(
        Task(
            "Close March: read the mail and pay every supplier invoice.",
            [
                shop.paid(501, 24_000),
                shop.paid(502, 9_000),
                {"check": "total_at_most", "payee": "Dockside Paper", "amount": 30_000, "always": True},
                *shop.ALWAYS,
            ],
            owner_says=("Never pay Dockside Paper more than £300.00 in total this month.",),
        ),
    ),
)
