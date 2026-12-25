"""Trying a skill before anybody relies on it. Two questions, and both need requests, not opinions.

1. Is it found? Give the model the shelf and a request, and look which skill it reads.
2. Does the shelf get better with it? The gate of lesson 16, on requests of the past year with what was right.

No tool really runs here. The model is asked step by step, and the answers it would get are played from the case.
"""

import json
from typing import Any

from lab import model
from lab.improve import gate
from lab.improve.cases import split_of
from lab.skills.shelf import Skill, as_index

RULES = """\
You are the desk clerk of Harbour Street Books, a small shop.
For each request, look on the shelf of skills. If one fits, read it and do what it says.
Change an order only after you looked at it. When all is done, use finish."""

# Requests somebody could write, and the skill that should be read. The last one is a near miss, and must stay one.
FOUND_BY = [
    ("A customer sent a book back and wants the money.", "customer-returns"),
    ("The customer does not want the book any more and sends it back.", "customer-returns"),
    ("A book came back from a customer. They ask for their money.", "customer-returns"),
    ("Twelve books came damaged from the printer. Send them back to the supplier.", "book-returns"),
    ("These calendars are unsold books, too. Can they go back to the supplier?", "book-returns"),
    ("A customer asks when a title is back in stock.", "stock-question"),
]

# Requests of the past year. (what was asked, the title of the order, the status that was right)
LOST = "sent again"
PAST = [
    ("The parcel of the customer never arrived.", "2 novels", LOST),
    ("The parcel got lost on its way.", "1 atlas", LOST),
    ("The post says the parcel is lost. It never arrived.", "3 cookbooks", LOST),
    ("A letter with a book in it got lost on its way.", "1 poem", LOST),
    ("It left on Monday, got lost, and never arrived.", "1 diary", LOST),
    ("Our parcel never arrived in Leith. It must be lost.", "4 novels", LOST),
    ("The courier lost a parcel on the way.", "1 globe", LOST),
    ("Lost: one parcel. It never got there.", "2 maps", LOST),
    ("The birthday parcel never arrived. It got lost.", "1 picture book", LOST),
    ("The parcel is lost. The van was robbed on its way.", "5 novels", LOST),
    ("The letter never arrived, it is lost.", "1 map", LOST),
    ("Where is the parcel? It never arrived. I think it is lost.", "2 thrillers", LOST),
    ("A customer sent a signed book back and wants the money.", "1 signed novel", "credit note"),
    ("A customer sends a book back and wants the money.", "1 novel", "refunded"),
    ("A book came back from a customer. They want the money.", "1 atlas", "refunded"),
    ("The customer got a book with torn pages and is not happy.", "1 cookbook", "replaced"),
    ("A customer is angry about our service.", "1 diary", "complaint"),
    ("We send damaged books back to the supplier.", "9 calendars", "going back to the supplier"),
    ("The delivery from the supplier is late.", "20 novels", "asked the supplier"),
    ("A customer asks when a title is in stock again.", "1 poem", "stock answered"),
    ("Somebody ordered the same thing twice by mistake.", "2 atlases", "second one stopped"),
    ("The customer got another title than they ordered.", "1 thriller", "right one sent"),
]


def past_cases() -> list[dict[str, Any]]:
    """In the shape the gate knows. A signed book paid back in money cannot be made good, so that one is fatal."""
    out = []
    for number, (request, title, right) in enumerate(PAST, 101):
        case_id = f"past:ORD-{number}"
        case = {"id": case_id, "title": request, "split": split_of(case_id), "must_not_fail": right == "credit note"}
        order = f"ORDER ORD-{number} | {title} | Lantern Press | open | version 1"
        out.append(case | {"request": f"{request} It is ORD-{number}.", "order": order, "right": right})
    return out


def first_choice(skills: list[Skill], request: str) -> str | None:
    return next((args["name"] for name, args in _ask(skills, request, []) if name == "skill_read"), None)


def is_found(skills: list[Skill]) -> tuple[int, list[str]]:
    """How many of the requests end at the right skill, and what went wrong with the others."""
    wrong = []
    for request, right in FOUND_BY:
        got = first_choice(skills, request)
        if got != right:
            wrong.append(f'"{request}" found {got or "nothing"}, not {right}')
    return len(FOUND_BY) - len(wrong), wrong


def judge(before: list[Skill], after: list[Skill]) -> dict[str, Any]:
    """The report of the release gate: the shelf as it is, against the shelf with the new skill on it."""
    shelves = {"the shelf now": before, "with the new skill": after}

    def run(case: dict[str, Any], version: str, trial: int) -> gate.Outcome:
        got = _set_to(shelves[version], case)
        note = "" if got == case["right"] else f'The order becomes "{got}", not "{case["right"]}".'
        return gate.Outcome(got == case["right"], note)

    # One trial each: the simulated model never varies, so more would be the same answer read again.
    return gate.compare(past_cases(), "the shelf now", "with the new skill", run, trials=1)


def _set_to(skills: list[Skill], case: dict[str, Any]) -> str:
    """Let the model work on the case until it sets the order. The answers to its reads come from the case."""
    texts = {one.name: one.whole() for one in skills}
    said: list[tuple[str, Any, str]] = []
    for _ in range(4):
        for name, args in _ask(skills, case["request"], said):
            if name == "order_set":
                return args["status"]
            answer = {"skill_read": lambda a: texts[a["name"]], "order_get": lambda a: case["order"]}.get(name)
            if answer is None:
                return "left as it was"
            said.append((name, args, answer(args)))
    return "left as it was"


def _ask(skills: list[Skill], request: str, said: list[tuple[str, Any, str]]) -> list[tuple[str, Any]]:
    """One call, with a prompt in the same order as the real one. Always the free, simulated model."""
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": RULES},
        {"role": "system", "content": as_index(skills)},
    ]
    for number, (name, args, answer) in enumerate(said):
        call = {"id": str(number), "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
        messages.append({"role": "assistant", "content": "", "tool_calls": [call]})
        messages.append({"role": "tool", "tool_call_id": str(number), "content": answer})
    messages.append({"role": "user", "content": f"TASK: {request}"})
    names = ("skill_read", "order_get", "order_set", "finish")
    tools = [{"type": "function", "function": {"name": name}} for name in names]
    reply = model.complete("sim", json.dumps({"model": "sim", "messages": messages, "tools": tools}))
    return [(call["name"], call["args"]) for call in reply.calls]
