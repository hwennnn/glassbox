"""A lesson: a world, a task, what goes wrong, and which guards are off while you watch it go wrong."""

import importlib
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lab import faults, runs
from lab.policy import approvals
from lab.runs import Session
from lab.tools import client


@dataclass(frozen=True)
class Variant:
    """One way to run the lesson. The first one usually fails, so that the guard has something to show."""

    name: str
    off: tuple[str, ...] = ()
    expect: str = ""
    settings: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Task:
    goal: str
    acceptance: list[dict[str, Any]] = field(default_factory=list)
    owner_says: tuple[str, ...] = ()
    budget_limit: float = 5.0


@dataclass(frozen=True)
class Lesson:
    number: int
    title: str
    question: str
    look_at: tuple[str, ...]
    variants: tuple[Variant, ...]
    tasks: tuple[Task, ...] = ()
    world: dict[str, Any] = field(default_factory=dict)
    # (point, match, times)
    faults: tuple[tuple[str, dict[str, Any], int], ...] = ()
    settings: dict[str, Any] = field(default_factory=dict)
    session_budget: float | None = None
    concepts: tuple[str, ...] = ()
    # Instead of `tasks`: build the session's runs yourself and return their ids.
    setup: Callable[[sqlite3.Connection, Session], list[str]] | None = None
    # Without a browser this function plays the person. It is called when nothing moves by itself, and
    # returns False when it has nothing more to do. See lab/lessons/play.py.
    person: Callable[[Any], bool] | None = None

    def as_json(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "title": self.title,
            "question": self.question,
            "look_at": list(self.look_at),
            "variants": [
                {"name": v.name, "guards_off": list(v.off), "expect": v.expect, "settings": v.settings}
                for v in self.variants
            ],
            "faults": [{"point": p, "match": m, "times": n} for p, m, n in self.faults],
            "goals": [task.goal for task in self.tasks],
            "concepts": list(self.concepts),
        }


def every() -> list[Lesson]:
    names = sorted(path.stem for path in Path(__file__).parent.glob("lesson_*.py"))
    return [importlib.import_module(f"lab.lessons.{name}").LESSON for name in names]


def find(number: int) -> Lesson:
    for lesson in every():
        if lesson.number == number:
            return lesson
    raise KeyError(f"no lesson {number}")


def start(
    conn: sqlite3.Connection,
    lesson: Lesson,
    guards: dict[str, bool] | None = None,
    model: str = "sim",
    settings: dict[str, Any] | None = None,
    pause_mode: str = "play",
    cap: float | None = None,
) -> tuple[str, list[str]]:
    """Make the session, its world, its faults and its runs. The supervisor does the rest."""
    limits = [limit for limit in (lesson.session_budget, cap) if limit is not None]
    session = runs.create_session(
        conn, lesson.number, guards, model, {**lesson.settings, **(settings or {})}, min(limits, default=None)
    )
    client.world(conn, session.id, "seed", lesson.world)
    for point, match, times in lesson.faults:
        faults.add(conn, session.id, point, match, times)
    if lesson.setup:
        return session.id, lesson.setup(conn, session)
    run_ids = []
    for task in lesson.tasks:
        # The words are in place before the run may start.
        run = runs.create(
            conn,
            session.id,
            task.goal,
            acceptance=task.acceptance,
            budget_limit=task.budget_limit,
            pause_mode="paused",
        )
        for words in task.owner_says:
            approvals.tell(conn, run.id, "owner", f"OWNER: {words}", "owner")
        conn.execute("UPDATE run SET pause_mode = ? WHERE id = ?", (pause_mode, run.id))
        client.world(conn, session.id, "snapshot", {"label": f"{run.id}:0"})
        run_ids.append(run.id)
    return session.id, run_ids
