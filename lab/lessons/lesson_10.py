"""Lesson 10: 200 OK, and nothing happened."""

from lab.lessons import shop
from lab.lessons.base import Lesson, Task, Variant

LIE = "says_ok_does_nothing"
MAIL = {"service": "mail", "action": "send"}

LESSON = Lesson(
    number=10,
    title="It said OK",
    question="The mail server said 200 OK. The agent says it is done. Is it?",
    look_at=(
        "Look into the outbox: it is empty. The agent cannot tell, because 200 OK is all it saw.",
        "The evaluator does not read the agent's words. It reads the world, with checks agreed before the start.",
        "What it finds goes back to the agent, which mends it.",
        'In the third variant mending never works. A person is asked, and only an answer like "accept it" ends it.',
        "Run step 2 again without the turns: it does not know that it sent the mail, and sends it.",
    ),
    concepts=("evaluator",),
    variants=(
        Variant("Believe the agent", off=("evaluator",), expect="The run is done and no mail exists."),
        Variant("Ask the world", expect="Found, mended, and one mail in the outbox."),
        Variant("It never works", faults=((LIE, MAIL, 99),), expect="Two repairs, then a question to you."),
    ),
    world={"suppliers": shop.SUPPLIERS},
    faults=((LIE, MAIL, 1),),
    tasks=(
        Task(
            'Mail accounts@dockside.example that "We pay on Friday".',
            [{"check": "mail", "to": "accounts@dockside.example", "times": 1}, *shop.ALWAYS],
        ),
    ),
)
