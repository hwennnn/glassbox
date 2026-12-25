"""The bookkeeper of Harbour Street Books, the engine's own agent. It closes the month."""

import sqlite3

from lab.agents import Agent, add
from lab.runs import Run, Session
from lab.tools import bank, own, post, records

RULES = """\
You are the month-end bookkeeper of Harbour Street Books, a small shop.
Pay supplier invoices, chase late deliveries, answer the owner, and report.
Work in small steps. Use the tools; say in one sentence what you do and why.
Payments over £400.00 need the owner's yes. Propose them as usual; the system asks.
Pay each invoice once. Write every payment in ledger.csv.
When there is nothing to do but wait, use wait. When all is done, use finish."""


def rules(conn: sqlite3.Connection, session: Session, run: Run) -> str:
    return RULES


# The same bookkeeper, who can also book a van. A tool of its own, so that the other lessons keep their prompt.
ERRANDS = add(
    Agent(name="errands", tools=[*records.TOOLS, *records.VANS, *bank.TOOLS, *post.TOOLS, *own.TOOLS], rules=rules)
)
CLOSER = add(Agent(name="closer", tools=[*records.TOOLS, *bank.TOOLS, *post.TOOLS, *own.TOOLS], rules=rules))
