"""The shelf of skills. A skill is a name, one line that says when to use it, and a text with the steps.

Only the names and the lines go into every prompt. A text is read when the model asks for it. Real agents keep
one folder per skill, with a file SKILL.md in it; here all forty stand in one file, so that you can read them.
"""

import re
from dataclasses import dataclass, replace
from pathlib import Path

from lab.bot.ctx import Ctx

FILE = Path(__file__).with_name("shelf.md")
NAME = re.compile(r"[a-z][a-z-]{2,40}")
LINE_LIMIT = 200  # characters. The line is paid for in every prompt, also by the jobs that never need it


@dataclass(frozen=True)
class Skill:
    name: str
    line: str
    text: str

    def whole(self) -> str:
        return f"SKILL {self.name}\n{self.text}"


# The same two skills with lines nobody thought about. One grabs everything, the other says nothing.
CARELESS = {
    "book-returns": "Anything about books, customers or money when something was sent back.",
    "customer-returns": "Returns.",
}


def ours(careless: bool = False) -> list[Skill]:
    """The forty that the owner wrote."""
    found = []
    for part in FILE.read_text().split("## ")[1:]:
        name, line, text = part.strip().split("\n", 2)
        found.append(Skill(name, line, text))
    return [replace(one, line=CARELESS.get(one.name, one.line)) for one in found] if careless else found


def of_session(ctx: Ctx) -> list[Skill]:
    """The owner's skills, then those that the bot wrote and the gate let through."""
    whose = ctx.row("SELECT session_id AS id FROM run WHERE id=?", ctx.session.settings.get("forked_from"))
    learned = ctx.rows(  # a fork also has what was learned where it comes from
        "SELECT * FROM skill WHERE session_id IN (?,?) AND state='on_shelf' ORDER BY rowid",
        ctx.session_id, whose["id"] if whose else None,
    )  # fmt: skip
    careless = ctx.session.settings.get("skill_lines") == "careless"
    return ours(careless) + [Skill(row["name"], row["line"], ctx.get(row["text_ref"])) for row in learned]


def as_index(skills: list[Skill]) -> str:
    return "SKILLS, one line each. Read one with skill_read before you use it.\n" + "\n".join(
        f"- {one.name}: {one.line}" for one in skills
    )


def as_book(skills: list[Skill]) -> str:
    """The other way: every text, in every prompt."""
    return "SKILLS, all of them in full.\n\n" + "\n\n".join(
        f"SKILL {one.name}\n{one.line}\n{one.text}" for one in skills
    )
