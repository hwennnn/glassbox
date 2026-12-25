"""What makes one agent different from another. The loop is the same for all of them.

An agent is a row of hooks the loop calls at fixed phases. Register one with `add(Agent(...))` at
import time; `get` imports the modules that hold them.
"""

import importlib
import importlib.util
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from lab.runs import Run, Session
from lab.tools.base import Tool


@dataclass(frozen=True)
class Note:
    """A piece of text on its way into the context, and why it is there."""

    title: str
    text: str
    reason: str
    origin_event: int | None = None
    trust: str = "system"  # owner | system | tool | untrusted


@dataclass(frozen=True)
class Recalled:
    """What memory offered for this step: what goes in, and what does not (with its reason)."""

    chosen: list[Note] = field(default_factory=list)
    left_out: list[Note] = field(default_factory=list)


Hook = Callable[[sqlite3.Connection, Session, Run], Any]


@dataclass(frozen=True)
class Agent:
    name: str
    tools: list[Tool]  # none at all: the run is done when it has answered
    # Block 2, role and rules. Must give the same bytes on every step of a run.
    rules: Callable[[sqlite3.Connection, Session, Run], str]
    # Block 3, home notes as given at the start. Called once, at the first step; the answer is journalled.
    home: Callable[[sqlite3.Connection, Session, Run], list[Note]] = lambda conn, session, run: []
    # Phase "deliver": what is new for this run. Called inside the transaction that journals the answer,
    # so marking something as delivered and delivering it are one act.
    deliver: Callable[[sqlite3.Connection, Session, Run], list[Note]] = lambda conn, session, run: []
    # Phase "recall": memory for this step. `query` is the task and the newest words, as text.
    recall: Callable[[sqlite3.Connection, Session, Run, str], Recalled] = lambda conn, session, run, query: Recalled()
    # After a compaction is saved, in the same transaction. The bot clears its receipts here. What it
    # returns is told at once, so the call that follows the compaction does not go out without it.
    compacted: Callable[[sqlite3.Connection, Session, Run], list[Note]] = lambda conn, session, run: []
    # At the end of a step, in the checkpoint transaction. The bot puts lost memory lines back here.
    # `reply` is the text the model wrote in this step.
    step_ended: Callable[[sqlite3.Connection, Session, Run, str], None] = lambda conn, session, run, reply: None


_agents: dict[str, Agent] = {}

# Imported when an agent is first asked for. A part that is not there yet is skipped.
MODULES = ("lab.closer", "lab.bot.agent")


def add(agent: Agent) -> Agent:
    _agents[agent.name] = agent
    return agent


def get(name: str) -> Agent:
    for module in MODULES:
        parent = module.rpartition(".")[0]
        if importlib.util.find_spec(parent) and importlib.util.find_spec(module):
            importlib.import_module(module)
    if name not in _agents:
        raise KeyError(f"no agent called {name}")
    return _agents[name]
