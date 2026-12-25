import pytest

from lab import blobs, clock, db, events, runs
from lab.web import HttpError, Request, Router


def test_a_change_needs_the_version_and_the_lease(conn):
    session = runs.create_session(conn)
    run = runs.create(conn, session.id, "close the month")
    newer = runs.change(conn, run, state="running", lease_gen=1)
    with pytest.raises(runs.LostRun):
        runs.change(conn, run, state="done")
    assert runs.get(conn, run.id) == newer


def test_unfenced_change_lets_the_late_one_win(conn):
    run = runs.create(conn, runs.create_session(conn).id, "x")
    runs.change(conn, run, step=5)
    assert runs.change(conn, run, fenced=False, step=2).step == 2


def test_event_and_change_are_one_transaction(conn):
    session = runs.create_session(conn)
    before = events.last_seq(conn)
    with pytest.raises(RuntimeError), db.tx(conn):
        events.emit(conn, session.id, "x", "never happened", payload={"a": 1})
        raise RuntimeError
    assert events.last_seq(conn) == before


def test_clock_only_moves_forward_and_is_shared(conn):
    other = db.connect()
    clock.advance(conn, 60)
    assert clock.now(other) == clock.START + 60
    clock.advance_to(other, clock.START)
    assert clock.now(conn) == clock.START + 60
    with pytest.raises(ValueError):
        clock.advance(conn, -1)
    assert clock.show(clock.next_weekday(clock.START, 0, 9)) == "Mon 30 Mar 09:00:00"
    other.close()


def test_blobs_are_named_by_content(conn):
    a = blobs.put_json(conn, {"b": 1, "a": 2})
    assert a == blobs.put_json(conn, {"a": 2, "b": 1})
    assert blobs.get_json(conn, a) == {"a": 2, "b": 1}


def test_router(conn):
    router = Router()

    @router.get("/api/x/:id")
    def show(request: Request):
        if request.params["id"] == "no":
            raise HttpError(409, "stale")
        return {"id": request.params["id"]}

    assert router.call(Request(conn, "GET", "/api/x/7")).body == b'{"id": "7"}'
    assert router.call(Request(conn, "GET", "/api/x/no")).status == 409
    assert router.call(Request(conn, "GET", "/api/y")).status == 404


def test_a_file_from_before_the_phase_held_is_brought_up_to_date(data):
    conn = db.connect()
    run = runs.create(conn, runs.create_session(conn).id, "x")
    from lab import journal

    journal.append(conn, run, op_id="o", step=1, kind="tool", phase="intent", payload={}, event="e", summary="s")
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'journal'").fetchone()[0]
    conn.execute("ALTER TABLE journal RENAME TO now")
    conn.execute("DROP INDEX journal_op")
    conn.execute(sql.replace("'held','paid',", ""))
    conn.execute("INSERT INTO journal SELECT * FROM now")
    conn.execute("DROP TABLE now")
    conn.close()
    conn = db.connect()
    journal.append(conn, run, op_id="o", step=1, kind="tool", phase="held", payload={}, event="e", summary="s")
    assert [entry.phase for entry in journal.read(conn, run.id)] == ["intent", "held"]
    conn.close()
