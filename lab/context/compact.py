"""Making room: older steps become one summary with fixed fields.

Only at a step boundary, when nothing is unresolved. The model writes the summary, so it can lose
things; that is why exact values are pinned by code and never entrusted to it. The turns themselves stay
in the journal, and history_search can still reach them.
"""

import sqlite3
from typing import Any

from lab.blobs import canonical
from lab.state import State, Turn

FIELDS = ("GOAL", "DECISIONS", "FINDINGS", "OPEN QUESTIONS", "DEAD ENDS", "UNRESOLVED ERRORS", "NEXT")

INSTRUCTIONS = (
    "SUMMARISE the steps below for yourself. You will not see them again. Use exactly these fields, one per line"
    " start: " + ", ".join(FIELDS) + ". Name the evidence as [e<number>]."
)


def boundary(state: State, step: int, keep_steps: int) -> int | None:
    """The last step a summary may cover, or None when there is nothing new to cover."""
    up_to = step - 1 - keep_steps
    covered = state.summarised_up_to()
    return up_to if any(covered < turn.step <= up_to for turn in state.turns) else None


def turns_to_cover(state: State, up_to: int) -> list[Turn]:
    return [turn for turn in state.turns if state.summarised_up_to() < turn.step <= up_to]


def request(state: State, up_to: int, goal: str, model: str, seed: int) -> str:
    said = []
    for turn in turns_to_cover(state, up_to):
        calls = "".join(f"\n-> {call['name']} {canonical(call['args'])}" for call in turn.calls)
        said.append(f"[e{turn.event}] step {turn.step}, {turn.role} ({turn.trust}), {turn.title}:\n{turn.text}{calls}")
    messages = [
        {"role": "system", "content": INSTRUCTIONS},
        {"role": "user", "content": f"The goal of the run: {goal}"},
        {"role": "user", "content": "\n\n".join(said)},
    ]
    return canonical({"model": model, "messages": messages, "seed": seed, "max_tokens": 600})


def problems(text: str) -> list[str]:
    """A summary without its fields is not saved; the old context is kept instead."""
    return [name for name in FIELDS if f"{name}:" not in text]


def missing_pins(state: State, prompt: str) -> list[str]:
    """After compaction: is every pinned value in the prompt, letter for letter?"""
    return [pin["text"] for pin in state.pinned.values() if canonical(pin["text"])[1:-1] not in prompt]


def saved(conn: sqlite3.Connection, run_id: str, up_to_event: int) -> Any:
    """The same compaction asked twice gives the same summary back."""
    return conn.execute(
        "SELECT * FROM compaction WHERE run_id = ? AND up_to_event = ?", (run_id, up_to_event)
    ).fetchone()
