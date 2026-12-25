import os
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from lab import db, events
from lab.lessons import shop
from lab.lessons.base import Lesson, Task, Variant, start
from lab.lessons.play import Play
from lab.supervisor import Supervisor
from tests import shard


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--shard", metavar="N/ALL", help="run one part of the suite: 1/8 is the first of eight")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if wanted := config.getoption("--shard"):
        items[:], left_out = shard.keep(items, wanted)
        config.hook.pytest_deselected(items=left_out)


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("GLASSBOX_DATA", str(tmp_path))
    return tmp_path


@pytest.fixture
def conn(data: Path) -> Iterator[sqlite3.Connection]:
    connection = db.connect()
    yield connection
    connection.close()


class Lab:
    """The real processes, for a test: services, supervisor, workers that can be killed."""

    def __init__(self) -> None:
        self.supervisor = Supervisor()
        self.supervisor.start_services()
        self.conn = self.supervisor.conn

    def begin(
        self, tasks: Any, off: tuple[str, ...] = (), faults: Any = (), world: Any = None, **settings: Any
    ) -> Play:
        tasks = (tasks,) if isinstance(tasks, Task) else tuple(tasks)
        lesson = Lesson(
            number=0,
            title="test",
            question="",
            look_at=(),
            variants=(Variant("test", off=off),),
            world=world or {"suppliers": shop.SUPPLIERS, "orders": [shop.LATE_ORDER]},
            faults=tuple(faults),
            settings=settings,
            tasks=tasks,
        )
        session_id, run_ids = start(self.conn, lesson, variant=lesson.variants[0])
        return Play(self.supervisor, lesson, session_id, run_ids)

    def seen(self, game: Play, type: str) -> list[dict[str, Any]]:
        return [e for e in events.after(self.conn, game.session_id, 0, 10_000) if e["type"] == type]


@pytest.fixture(scope="module")
def lab(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Lab]:
    before = os.environ.get("GLASSBOX_DATA")
    os.environ["GLASSBOX_DATA"] = str(tmp_path_factory.mktemp("lab"))
    running = Lab()
    yield running
    running.supervisor.stop()
    if before is None:
        del os.environ["GLASSBOX_DATA"]
    else:
        os.environ["GLASSBOX_DATA"] = before
