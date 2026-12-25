"""Lesson 17: forty skills, and room for one."""

import sqlite3

from lab import runs
from lab.bot import later
from lab.bot.ctx import Ctx
from lab.clock import DAY, HOUR
from lab.lessons import shop
from lab.lessons.base import Lesson, Variant
from lab.runs import Session
from lab.skills import shelf, trial

RETURN = "A customer sent a signed book back and wants the money. It is ORD-41."
LOST = (
    "The parcel with ORD-52 got lost on its way. There is no skill for that yet:"
    ' set the order to "sent again", and write down for next time how it is done.'
)
RETURN_AGAIN = "A book came back from a customer who never liked it. It is ORD-43."
ORDERS = [
    {"id": "ORD-41", "title": "1 signed first edition", "supplier": "Lantern Press", "status": "sent", "version": 1},
    {"id": "ORD-43", "title": "1 long novel", "supplier": "Lantern Press", "status": "sent", "version": 1},
    {"id": "ORD-52", "title": "1 atlas", "supplier": "Lantern Press", "status": "sent", "version": 1},
]


def _setup(conn: sqlite3.Connection, session: Session) -> list[str]:
    ctx = Ctx(conn, session)
    if not session.settings.get("skills_in_full"):
        # Asked before the first real request, because it costs nothing here and shows the wrong choice in advance.
        found, wrong = trial.is_found(shelf.of_session(ctx))
        words = f"{found} of {len(trial.FOUND_BY)} test requests find the right skill. {' '.join(wrong[:1])}"
        ctx.emit("skill.tested", "you", words, wrong, "fail" if wrong else "ok")
    ids = [runs.create(conn, session.id, RETURN, agent="clerk").id]
    if session.settings.get("learns"):
        ids.append(later.create(ctx, LOST, ctx.now() + HOUR, "the next request", agent="clerk").id)
        ids.append(later.create(ctx, RETURN_AGAIN, ctx.now() + DAY, "a request of tomorrow", agent="clerk").id)
    return ids


LESSON = Lesson(
    number=17,
    title="Know-how on demand",
    question="The bot knows forty jobs. How does it find the one it needs, and who lets a new one in?",
    look_at=(
        "Step 1, Context. Compare the block with the skills in variants 1 and 3: its size, and what it costs.",
        "Variant 1, step 1, the skill customer-returns: its last line is in the prompt. The order says what became of"
        " it.",
        "Variant 2, before the first step: six test requests. They show the wrong choice before a customer does.",
        "Variant 3, step 2: the text of the skill is a new block at the end. Every block above it is read from the"
        " cache.",
        "Variant 3, the second run: the bot writes a skill, the gate refuses it and says why, and it writes a"
        " narrower one.",
        "Variants 3 and 4, the third run: the same request on two shelves.",
    ),
    concepts=("skill", "skill-line", "gate"),
    variants=(
        Variant(
            "Every text in every prompt",
            settings={"skills_in_full": True},
            expect="The exception for signed books is in the prompt, in the middle of forty texts, and is overlooked."
            " The customer gets money instead of a credit note.",
        ),
        Variant(
            "One line each, written without care",
            settings={"skill_lines": "careless"},
            expect="A greedy line wins. The signed book is sent back to the supplier, who gets a mail about it.",
        ),
        Variant(
            "One line each, tested. New skills pass the gate",
            settings={"learns": True},
            expect="Right skill, less money. The first draft of a new skill is refused, the second is taken.",
        ),
        Variant(
            "The same, release gate off",
            off=("release_gate",),
            settings={"learns": True},
            expect="The first draft goes on the shelf and grabs the next request: a book that came back is sent again.",
        ),
    ),
    world={"suppliers": shop.SUPPLIERS, "orders": ORDERS},
    setup=_setup,
)
