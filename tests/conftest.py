import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from lab import db


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("GLASSBOX_DATA", str(tmp_path))
    return tmp_path


@pytest.fixture
def conn(data: Path) -> Iterator[sqlite3.Connection]:
    connection = db.connect()
    yield connection
    connection.close()
