"""The door for questions in SQL. Each wall has a test that tries to get around it."""

import json
import sqlite3
import time

import pytest

from lab import db, paths
from lab.lessons.play import Play
from lab.traces import sql
from tests.conftest import Lab
from tests.many import play_into


@pytest.fixture(scope="module")
def played(lab: Lab) -> dict[tuple[int, int], Play]:
    return play_into(lab.supervisor, (2, 2), (3, 2), (7, 1))


GOOD_NEWS = ("Was anything paid twice?", "Which run was stuck, and is it still?")


def ask(lab: Lab, text: str) -> list[list]:
    return sql.ask(lab.conn, text)["rows"]


# --- what it is for ---


def test_every_view_answers_with_the_columns_that_the_schema_names(lab, played):
    for view in sql.schema()["views"]:
        got = sql.ask(lab.conn, f"SELECT * FROM {view['name']} LIMIT 3")
        assert got["columns"] == view["columns"] and view["about"], view["name"]
        if view["name"] != "memory":
            assert got["rows"], view["name"]


@pytest.mark.parametrize("question", sql.QUESTIONS, ids=lambda q: q["title"])
def test_every_ready_question_has_an_answer(lab, played, question):
    found = ask(lab, question["sql"])
    # In these runs nothing went that wrong. tests/monitor asks the two where it did.
    assert question["teaches"] and (found or question["title"] in GOOD_NEWS)


def test_two_attempts_and_one_payment_is_what_the_bank_says_too(lab, played):
    question = next(q for q in sql.QUESTIONS if "two journal attempts" in q["title"])
    [row] = ask(lab, question["sql"])
    [payment] = played[3, 2].world()["payment"]
    assert row[:4] == [payment["reference"], payment["amount"] / 100, 2, 1]


def test_the_time_until_the_take_over_is_the_rest_of_the_lease(lab, played):
    question = next(q for q in sql.QUESTIONS if "take-over" in q["title"])
    rows = ask(lab, question["sql"])
    assert len(rows) == 3 and all(20 <= row[-1] <= 30 for row in rows)


def test_ordinary_sql_works(lab, played):
    assert ask(lab, "WITH s AS (SELECT run, count(*) n FROM steps GROUP BY run) SELECT max(n) FROM s")[0][0] > 3
    assert ask(lab, "SELECT rank() OVER (ORDER BY cost DESC) FROM steps LIMIT 1") == [[1]]
    assert ask(lab, "-- a word first\n/* and another */ SELECT count(*) FROM journal")[0][0] > 0
    assert ask(lab, "EXPLAIN QUERY PLAN SELECT * FROM steps")


# --- the walls ---

WRITES = [
    "DELETE FROM event",
    "UPDATE run SET state = 'done'",
    "INSERT INTO event(session_id) VALUES ('x')",
    "DROP TABLE event",
    "CREATE TABLE mine(a)",
    "CREATE TEMP VIEW steps AS SELECT 1",
    "PRAGMA writable_schema = ON",
    "PRAGMA query_only = OFF",
    "ATTACH '/tmp/glassbox-stolen.db' AS other",
    "BEGIN IMMEDIATE",
    "REINDEX",
    "WITH x AS (SELECT 1) DELETE FROM event",
    "WITH x AS (SELECT 1) INSERT INTO event(session_id) SELECT 'x'",
    "EXPLAIN DELETE FROM event",
]


@pytest.mark.parametrize("text", WRITES)
def test_nothing_can_be_written(lab, played, text):
    before = db.reopen().execute("SELECT count(*) FROM event").fetchone()[0]
    with pytest.raises(sql.Refused):
        ask(lab, text)
    assert db.reopen().execute("SELECT count(*) FROM event").fetchone()[0] == before


def test_the_connection_cannot_write_even_without_the_guard(lab, played):
    """The first wall alone, with all the others taken away."""
    reader = sql.open_reader()
    reader.execute("PRAGMA query_only = OFF")
    for text in ("DELETE FROM main.event", "DELETE FROM world.payment"):
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            reader.execute(text)
    reader.close()


@pytest.mark.parametrize("front", ["", "  \n", "-- hello\n", "/* a */ ", "/* SELECT */ -- SELECT\n"])
def test_vacuum_into_cannot_copy_the_database_to_a_file(lab, played, tmp_path, front):
    """SQLite does not ask the authorizer about VACUUM, so this is the hole that a guard alone leaves open."""
    target = tmp_path / "stolen.db"
    with pytest.raises(sql.Refused):
        ask(lab, f"{front}VACUUM INTO '{target}'")
    assert not target.exists()


HIDDEN = [
    "SELECT * FROM setting",
    "SELECT * FROM session",
    "SELECT bytes FROM blob",
    "SELECT * FROM main.journal",
    "SELECT payload_ref FROM main.event",
    "SELECT * FROM world.supplier",
    "SELECT count(*) FROM blob",
    "SELECT count(*) FROM world.account",
    "SELECT count(*) FROM sqlite_master",
    "SELECT 1 FROM (SELECT 1 FROM main.blob) AS steps",
    "SELECT sql FROM sqlite_master",
    "SELECT * FROM sqlite_temp_master",
    "SELECT * FROM pragma_table_info('run')",
    "SELECT * FROM pragma_database_list",
    "SELECT (SELECT group_concat(value) FROM setting) FROM steps",
    "SELECT 1 FROM steps WHERE EXISTS (SELECT 1 FROM setting)",
    "SELECT title FROM steps UNION SELECT value FROM setting",
    # a name of ours on something that is not: SQLite tells the guard "steps" for all of these
    "WITH steps AS (SELECT value FROM main.setting) SELECT * FROM steps",
    "WITH steps AS (SELECT bytes FROM main.blob) SELECT * FROM steps",
    "WITH payments AS (SELECT iban, email FROM world.supplier) SELECT * FROM payments",
    "SELECT * FROM (SELECT value FROM setting) AS events",
    "SELECT steps.value FROM setting AS steps",
]


@pytest.mark.parametrize("text", HIDDEN)
def test_only_the_views_can_be_read(lab, played, text):
    with pytest.raises(sql.Refused):
        ask(lab, text)


@pytest.mark.parametrize(
    "text",
    [
        "SELECT load_extension('x')",
        "SELECT zeroblob(1000000000)",
        "SELECT randomblob(1000000000)",
        "SELECT hex(zeroblob(1000))",
        "SELECT sqlite_compileoption_get(1)",
        "SELECT printf('%2000000000d', 1)",
        "SELECT replace(replace(printf('%900000d', 1), ' ', 'aaaaaaaaaa'), 'a', 'bbbbbbbbbb')",
    ],
)
def test_no_function_loads_code_or_fills_the_memory(lab, played, text):
    begun = time.monotonic()
    try:
        rows = ask(lab, text)
    except sql.Refused:
        pass
    else:
        assert rows == [[None]] or len(str(rows)) < 1_100_000
    assert time.monotonic() - begun < sql.SECONDS


def test_one_statement_only(lab, played):
    for text in ("SELECT 1; DELETE FROM event", "SELECT 1; SELECT 2", "SELECT 1;;ATTACH 'x' AS y"):
        with pytest.raises(sql.Refused):
            ask(lab, text)
    assert ask(lab, "SELECT 1;") == [[1]]


@pytest.mark.parametrize(
    "text",
    [
        "SELECT count(*) FROM events a, events b, events c, events d",
        "SELECT a.words FROM events a, events b, events c, events d ORDER BY a.words || b.words || c.words",
        "SELECT group_concat(a.words) FROM events a, events b, events c, events d"
        " WHERE length(a.words || b.words || c.words || d.words) < 0",
    ],
)
def test_a_question_without_end_is_stopped(lab, played, text):
    begun = time.monotonic()
    with pytest.raises(sql.Refused, match="stopped after"):
        ask(lab, text)
    assert time.monotonic() - begun < sql.SECONDS + 1.5


def test_a_recursive_question_is_refused(lab, played):
    with pytest.raises(sql.Refused, match="recursive"):
        ask(lab, "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT count(*) FROM n")


def test_a_pattern_made_to_be_slow_is_not_slow(lab, played):
    begun = time.monotonic()
    ask(lab, f"SELECT replace(printf('%50000d', 1), ' ', 'a') LIKE '{'%a' * 90}b'")
    assert time.monotonic() - begun < sql.SECONDS


def test_too_many_rows_are_cut_and_it_says_so(lab, played):
    got = sql.ask(lab.conn, "SELECT a.event FROM events a, events b")
    assert len(got["rows"]) == sql.ROWS and got["more"]
    assert not sql.ask(lab.conn, "SELECT 1")["more"]


def test_too_many_bytes_are_cut_too(lab, played):
    got = sql.ask(lab.conn, "SELECT printf('%900000d', event) FROM events")
    assert got["more"] and len(got["rows"]) < 10


def test_the_clock_stops_a_single_slow_instruction(lab, played):
    """SQLite looks at its own stop sign only between two instructions, and here one takes seconds."""
    slow = "instr(printf('%.*c', {}, 'a'), printf('%.*c', 200000, 'a') || 'b')"
    begun = time.monotonic()
    with pytest.raises(sql.Refused, match="stopped after 2 seconds"):
        sql.ask(lab.conn, "SELECT " + ", ".join(slow.format(400_000 + n) for n in range(12)))
    assert time.monotonic() - begun < sql.SECONDS + 1.5  # with the start of the process
    assert sql.ask(lab.conn, "SELECT 1")["rows"] == [[1]]


@pytest.mark.parametrize("many", [3, 30, 90])
def test_one_row_cannot_be_larger_than_the_limit(lab, played, many):
    with pytest.raises(sql.Refused, match="larger than|memory"):
        sql.ask(lab.conn, "SELECT " + ", ".join(["printf('%999999s', 'a')"] * many))


def test_bytes_are_counted_as_they_are_sent(lab, played):
    """One sign can be four bytes long."""
    got = sql.ask(lab.conn, "SELECT replace(printf('%200000s', ''), ' ', '😀') FROM events")
    assert got["more"] and len(json.dumps(got["rows"], ensure_ascii=False).encode()) <= sql.BYTES + 100


def test_values_that_json_does_not_know(lab, played):
    assert ask(lab, "SELECT x'00ff', 9e999, -9e999") == [["00ff", "inf", "-inf"]]


def test_a_worker_can_write_while_somebody_asks(lab, played):
    """Reading in WAL mode blocks nobody. If it did, a slow question could cost a run its lease."""
    reader = sql.open_reader()
    cursor = reader.execute("SELECT * FROM events")
    cursor.fetchone()
    conn = sqlite3.connect(paths.lab_db(), timeout=0.5, isolation_level=None)
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("UPDATE clock SET now = now")
    conn.execute("COMMIT")
    conn.close()
    reader.close()


def test_the_routes(lab, played):
    from lab.server import router
    from lab.web import Request

    def call(method: str, path: str, **more) -> tuple[int, dict]:
        answer = router.call(Request(lab.conn, method, path, **more))
        return answer.status, json.loads(answer.body)

    run_id = played[3, 2].run_ids[0]
    assert call("GET", f"/api/runs/{run_id}/trace")[1]["run_id"] == run_id
    assert call("GET", f"/api/runs/{run_id}/blocks")[1]["blocks"]
    assert call("GET", "/api/explore", query={"happened": "killed"})[1]["rows"]
    assert len(call("GET", "/api/sql/schema")[1]["questions"]) == len(sql.QUESTIONS)
    assert call("POST", "/api/sql", body={"sql": "SELECT 1 AS one"})[1]["columns"] == ["one"]
    assert call("POST", "/api/sql", body={"sql": "DROP TABLE run"})[0] == 400
    assert call("POST", "/api/sql", body={})[0] == 400
    assert call("GET", "/api/runs/r999/trace")[0] == 404
    assert call("GET", "/api/runs/r999/blocks")[0] == 404
    assert call("GET", "/api/explore", query={"nope": "1"})[0] == 400
