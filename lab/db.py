"""Opening lab.db, and the one way to write to it.

Every process (server, workers) opens its own connection to the same file. WAL mode lets
readers carry on while one writer writes.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from lab import paths

SCHEMA_DIR = Path(__file__).parent / "schema"


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    """Open lab.db and make sure every table in lab/schema/*.sql exists. For the start of a process."""
    conn = open_file(path or paths.lab_db())
    old_journal = _set_old_journal_aside(conn)
    for file in sorted(SCHEMA_DIR.glob("*.sql")):
        load(conn, file.read_text())
    _add_column(conn, "worker", "beat_at", "REAL")
    _add_column(conn, "run", "outcome", "TEXT")
    _add_column(conn, "event", "worker", "TEXT")
    _add_column(conn, "model_call", "prices_json", "TEXT")
    if old_journal:
        with tx(conn):
            conn.execute("INSERT OR IGNORE INTO journal SELECT * FROM journal_before")
            conn.execute("DROP TABLE journal_before")
    return conn


def _add_column(conn: sqlite3.Connection, table: str, column: str, kind: str) -> None:
    """For a file from before the column. Two processes may open an old file at once, so look and change are one."""
    with tx(conn):
        if column not in [row["name"] for row in conn.execute(f"PRAGMA table_info({table})")]:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")


def _set_old_journal_aside(conn: sqlite3.Connection) -> bool:
    """A file from before the phases "held" and "paid" refuses them. SQLite cannot change a CHECK, so the rows move."""
    with tx(conn):
        sql = "SELECT sql FROM sqlite_master WHERE name = 'journal'"
        found = conn.execute(sql).fetchone()
        if found and "'paid'" not in found["sql"]:
            conn.execute("DROP INDEX IF EXISTS journal_op")
            conn.execute("ALTER TABLE journal RENAME TO journal_before")
        moved = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'journal_before'").fetchone()
    return moved is not None


def reopen() -> sqlite3.Connection:
    """Open lab.db when the tables are known to exist. For a thread or a request; takes no write lock."""
    return open_file(paths.lab_db())


def open_file(path: Path | str) -> sqlite3.Connection:
    # isolation_level=None: Python starts no transaction behind our back. We say BEGIN ourselves,
    # because where a transaction starts and ends is exactly what this app is about.
    conn = sqlite3.connect(path, isolation_level=None, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute("PRAGMA journal_mode = WAL")
    # NORMAL survives a killed process, which is what we test. It can lose the last
    # commits if the whole computer loses power; FULL would not.
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


@contextmanager
def tx(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """All or nothing. A tx inside a tx joins the outer one.

    IMMEDIATE takes the write lock at the start, so what we read inside cannot be
    changed by another process before we write.
    """
    if conn.in_transaction:
        yield conn
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def new_id(conn: sqlite3.Connection, prefix: str) -> str:
    """Short, readable ids: r1, r2, s1. Counted in the database, so two processes never share one."""
    with tx(conn):
        row = conn.execute(
            "INSERT INTO counter(name, n) VALUES (?, 1) ON CONFLICT(name) DO UPDATE SET n = n + 1 RETURNING n",
            (prefix,),
        ).fetchone()
    return f"{prefix}{row['n']}"


def load(conn: sqlite3.Connection, script: str) -> None:
    # Several processes may open a new file at the same moment, so the tables are made
    # inside one write transaction, and every CREATE says IF NOT EXISTS.
    with tx(conn):
        for statement in statements(script):
            conn.execute(statement)


def statements(script: str) -> Iterator[str]:
    part = ""
    for line in script.splitlines(keepends=True):
        part += line
        if sqlite3.complete_statement(part):
            yield part
            part = ""
