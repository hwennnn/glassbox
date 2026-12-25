"""The shape of a tool, and of what it gives back.

Three kinds, and the difference is what a crash can do to them:

- `local` tools change only lab.db. They run inside the transaction that journals their result, so
  there is no moment at which the change happened and the record did not.
- `read` tools change nothing. After a crash they are simply asked again.
- `effect` tools change a world we do not own. Between our intent and our result anything may have
  happened, so each needs its own way out of "unknown": the `reconcile` function.
"""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from lab.runs import Run, Session

Args = dict[str, Any]


@dataclass(frozen=True)
class Context:
    """What a tool gets besides its arguments."""

    conn: sqlite3.Connection
    session: Session
    run: Run
    step: int
    op_id: str  # "<run>:<step>:<index>", the same on every retry
    cancelling: bool = False  # only settling what was under way; the wish to cancel must not stop that


@dataclass(frozen=True)
class Result:
    """`text` is what the model reads. `data` is for code: pins, checks, the trace."""

    text: str
    data: dict[str, Any] = field(default_factory=dict)
    ok: bool = True
    # transient | permanent | ambiguous | denied | needs_approval | circuit_open; None when ok
    error: str | None = None
    # owner | system | tool | untrusted. Whose words are in `text`?
    trust: str = "tool"
    # What the run does next: park until a wait is over, need a person, or claim to be finished.
    then: Literal["park", "needs_you", "finish"] | None = None


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON schema of the arguments
    kind: Literal["local", "read", "effect"]
    perform: Callable[[Context, Args], Result]
    service: str | None = None  # which circuit breaker it shares
    # Only for effects: find out, or safely force, what happened to an intent without a result.
    # Returns None when nobody can know. Then a person is asked.
    reconcile: Callable[[Context, Args], Result | None] | None = None
    # Only for effects: the result as if the answer had come back, for when a person says that it landed. It must
    # be the same words and the same pins. A half answer would leave "not paid yet" standing in the facts.
    landed: Callable[[Context, Args], Result] | None = None
    # True if the text it returns came from outside and is worth keeping as evidence.
    evidence: bool = False

    def schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": self.parameters},
        }


def params(**properties: str | dict[str, Any]) -> dict[str, Any]:
    """params(to="Who gets it", amount={"type": "integer", ...}). Every argument is required."""
    fields = {k: {"type": "string", "description": v} if isinstance(v, str) else v for k, v in properties.items()}
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}
