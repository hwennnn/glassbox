"""POST /api/sql: ask the traces in SQL, and change nothing.

"Only SELECT" is not one check. Each wall below stops something that gets past the others, and
tests/test_sql.py tries each hole:

1. The files are opened read only, so even a bug in the rest cannot write.
2. The first word must be SELECT, WITH, VALUES or EXPLAIN. SQLite asks its authorizer about almost everything, but
   not about VACUUM INTO, which writes a full copy of the database wherever the text says.
3. The authorizer allows reading the views, and lets each view read just the columns it is made of. The view's name
   alone would not do: `WITH steps AS (SELECT ... FROM secret)` is also called "steps" when SQLite asks.
4. A clock, a limit on rows and on bytes. A join of everything with everything is a correct SELECT.
"""

import re
import sqlite3
import time
from pathlib import Path
from typing import Any

from lab import paths
from lab.db import statements
from lab.traces import table

SECONDS, ROWS, BYTES = 2.0, 1_000, 2_000_000
FIRST_WORDS = ("SELECT", "WITH", "VALUES", "EXPLAIN")
VIEWS_FILE = Path(__file__).parent / "views.sql"
# Nothing here reads a file, loads code, or makes a huge value out of a small one.
FUNCTIONS = frozenset(
    re.findall(
        r"\w+",
        """
        count sum total avg min max group_concat string_agg
        row_number rank dense_rank percent_rank cume_dist ntile lag lead first_value last_value nth_value
        abs round floor ceil ceiling sign sqrt power
        length lower upper trim ltrim rtrim substr substring instr replace printf format like glob
        coalesce ifnull nullif iif json_extract json_array_length
        date time datetime strftime julianday unixepoch
        """,
    )
)
ABOUT = {
    "steps": "One row for each step of each run, once for each worker that had a hand in it. Start here",
    "spans": "Everything with a start and an end: steps, model calls, tools, tries, waits, sleeps, crashes",
    "model_calls": "One row for each call of the model: tokens, cost, and where the cache broke",
    "context_blocks": "One row for each block in each prompt: its layer, its tokens, and what it cost in that call",
    "journal": "What the engine wrote down before and after each thing it did",
    "events": "The event log, from which all of this is made",
    "payments": "What the bank knows. This is the world's own table, not what the agent says",
    "mails": "Mail that left the shop (out) and mail that came or is on its way (in)",
    "memory": "Facts the bot kept, who said them, and by which rule they count",
}
QUESTIONS = [
    {
        "title": "What does each part of the context cost over a run?",
        "teaches": "The tool list is sent in every call. Small and always there can cost more than large and once.",
        "sql": """SELECT run, layer, count(DISTINCT call) AS calls, sum(tokens) AS tokens,
       round(sum(cost), 5) AS dollars
FROM context_blocks
GROUP BY run, layer
ORDER BY run, dollars DESC""",
    },
    {
        "title": "Which payments have two journal attempts and one bank row?",
        "teaches": "Two workers had a hand in it and the money moved once. The proof is in the bank's table,"
        " not in the agent's.",
        "sql": """SELECT p.reference, p.pounds, count(DISTINCT j.lease) AS attempts,
       count(DISTINCT p.payment) AS bank_rows,
       group_concat(DISTINCT j.phase) AS phases
FROM journal j JOIN payments p ON p.op = j.op
GROUP BY j.op
HAVING attempts > 1 AND bank_rows = 1""",
    },
    {
        "title": "How much did the cache save?",
        "teaches": "Reading costs a tenth, writing a quarter more. A prefix that stays the same is what pays.",
        "sql": """SELECT run, round(sum(cost_without_cache), 5) AS without_cache, round(sum(cost), 5) AS with_cache,
       round(100 * (1 - sum(cost) / sum(cost_without_cache))) AS saved_percent
FROM context_blocks
GROUP BY run
ORDER BY saved_percent DESC""",
    },
    {
        "title": "How long between a crash and the take-over?",
        "teaches": "Nobody can see that a process is dead. The lease has to run out, and that is the time you wait.",
        "sql": """SELECT lost.run, lost.step, lost.title, round(min(next.at) - lost.at, 1) AS seconds_until_take_over
FROM spans lost JOIN spans next ON next.run = lost.run AND next.name = 'took_over' AND next.event > lost.event
WHERE lost.name IN ('killed', 'frozen')
GROUP BY lost.span""",
    },
    {
        "title": "Which steps read things back?",
        "teaches": "After a crash the saved answer is used again: no tokens, no second payment.",
        "sql": """SELECT run, step, worker, title, tokens_in, cost
FROM steps
WHERE status = 'read_back'
ORDER BY run, step""",
    },
    {
        "title": "Which steps broke the cache, and why?",
        "teaches": "One changed byte early in the prompt, or five quiet minutes, and all that follows is paid again.",
        "sql": """SELECT m.run, m.step, m.broke_at_block, m.broke_why, m.tokens_written, round(m.cost, 5) AS dollars
FROM model_calls m
WHERE m.broke_at_block IS NOT NULL
ORDER BY m.cost DESC""",
    },
]


class Refused(ValueError):
    """The question was not asked. The words say which wall it met."""


def ask(conn: sqlite3.Connection, sql: str) -> dict[str, Any]:
    """Run one question. `conn` only brings the spans up to date; the question gets a connection of its own."""
    word = re.match(r"(?:\s|--[^\n]*(?:\n|$)|/\*.*?\*/)*(\w*)", sql, re.S)
    if word is None or word[1].upper() not in FIRST_WORDS:
        raise Refused(f"only {', '.join(FIRST_WORDS)} can be asked here")
    table.catch_up(conn)
    reader = open_reader()
    refused: list[str] = []
    begun = time.monotonic()
    try:
        reader.set_authorizer(_guard(reads_of(reader), tables_of(reader), refused))
        # Called every few thousand instructions of the query. True stops it.
        reader.set_progress_handler(lambda: time.monotonic() - begun > SECONDS, 5_000)
        cursor = reader.execute(sql)  # two statements in one text: sqlite3 itself refuses
        rows: list[list[Any]] = []
        size, more = 0, False
        for row in cursor:
            if len(rows) == ROWS or size > BYTES:
                more = True
                break
            rows.append(list(row))
            size += sum(len(v) if isinstance(v, str) else 8 for v in row)
        columns = [name for name, *_ in cursor.description or []]
    except (sqlite3.Error, sqlite3.Warning) as error:
        if time.monotonic() - begun > SECONDS:
            raise Refused(f"stopped after {SECONDS:.0f} seconds. Ask for less, or join on run and step") from None
        raise Refused(f"not allowed: {refused[0]}" if refused else str(error)) from None
    finally:
        reader.close()
    return {
        "columns": columns,
        "rows": rows,
        "more": more,  # there was more than the limit; nobody should count these rows and believe it
        "limit": ROWS,
        "ms": round((time.monotonic() - begun) * 1000, 1),
    }


def schema() -> dict[str, Any]:
    reader = open_reader()
    try:
        return {
            "views": [
                {"name": name, "about": about,
                 "columns": [row["name"] for row in reader.execute(f"PRAGMA temp.table_info({name})")]}
                for name, about in ABOUT.items()
            ],
            "questions": QUESTIONS,
            "limits": {"seconds": SECONDS, "rows": ROWS},
        }  # fmt: skip
    finally:
        reader.close()


def open_reader() -> sqlite3.Connection:
    """A connection that can see both databases and write to neither."""
    conn = sqlite3.connect(f"{paths.lab_db().resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("ATTACH ? AS world", (f"{paths.world_db().resolve().as_uri()}?mode=ro",))
    for statement in statements(VIEWS_FILE.read_text()):
        conn.execute(statement)  # temporary: they live in the memory of this connection
    conn.commit()
    conn.execute("PRAGMA query_only = ON")
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)  # one value, so replace() cannot fill the memory
    conn.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 20_000)
    conn.setlimit(sqlite3.SQLITE_LIMIT_LIKE_PATTERN_LENGTH, 200)
    return conn


def reads_of(conn: sqlite3.Connection) -> set[tuple[str, str, str]]:
    """Which columns of the real tables each view is made of: (view, table, column). SQLite is asked, so the list
    cannot fall behind the views."""
    found: set[tuple[str, str, str]] = set()

    def note(action: int, one: str | None, two: str | None, _db: str | None, view: str | None) -> int:
        if action == sqlite3.SQLITE_READ and view in ABOUT:
            found.add((view or "", one or "", two or ""))
        return sqlite3.SQLITE_OK

    conn.set_authorizer(note)
    for name in ABOUT:
        conn.execute(f"EXPLAIN SELECT * FROM temp.{name}").close()
    conn.set_authorizer(None)
    return found


def tables_of(conn: sqlite3.Connection) -> set[str]:
    """The real tables of both files."""
    both = "SELECT name FROM main.sqlite_master UNION SELECT name FROM world.sqlite_master"
    return {row["name"] for row in conn.execute(both)}


def _guard(reads: set[tuple[str, str, str]], tables: set[str], refused: list[str]) -> Any:
    """SQLite calls this while it prepares the question, once for each thing the question wants to do."""

    open_tables = {table for _, table, _ in reads}

    def allowed(action: int, one: str | None, two: str | None, db: str | None, view: str | None) -> bool:
        if action == sqlite3.SQLITE_SELECT:
            return True
        if action == sqlite3.SQLITE_FUNCTION:
            return (two or "").lower() in FUNCTIONS
        if action == sqlite3.SQLITE_READ:
            if two:
                return (one in ABOUT and db == "temp") or (view or "", one or "", two) in reads
            # No column is used, only the number of rows, as in count(*). Then SQLite does not say from which view.
            # The rows of a table behind a view are no secret; a name that is no table at all is a WITH of the asker.
            name = (one or "").lower()
            return name in open_tables or not (name in tables or name.startswith(("sqlite_", "pragma_")))
        return False

    def guard(action: int, one: str | None, two: str | None, db: str | None, view: str | None) -> int:
        if allowed(action, one, two, db, view):
            return sqlite3.SQLITE_OK
        what = {sqlite3.SQLITE_READ: f"reading {one}", sqlite3.SQLITE_FUNCTION: f"the function {two}",
                sqlite3.SQLITE_RECURSIVE: "a recursive question"}  # fmt: skip
        refused.append(what.get(action, "anything but reading the views"))
        return sqlite3.SQLITE_DENY

    return guard
