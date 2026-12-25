"""The stress page: that it tries every fault, tells the truth about the world, and leaves nothing behind."""

import os
import signal
import subprocess
import sys
import time

import pytest

from lab import db, detail, faults, guards, replay, runs, scheduler
from lab.lessons import shop
from lab.monitor import alerts, numbers
from lab.services import store
from lab.stress import job, judge, rows, view
from lab.stress.rows import Wanted
from lab.traces import explore, trace

SMALL = ["lost-bank", "freeze-look-mail"]


@pytest.fixture
def lab_file(conn):
    store.connect().close()
    return conn


def test_every_fault_the_lab_can_cause_has_a_row():
    tried = {point for row in rows.every() for point, _, _ in (row.faults or row.lesson.faults)}
    assert set(faults.CRASH_POINTS) | set(faults.SERVICE_FAULTS) <= tried
    assert len({row.id for row in rows.every()}) == len(rows.every())
    assert all(row.guard in guards.GUARDS for row in rows.every())


# --- the judge ---


def world(**changed):
    empty = {"payment": [], "outbox": [], "text": [], "orders": [shop.LATE_ORDER], "supplier": shop.SUPPLIERS}
    return empty | changed


def payment(op="r1:1:c0", amount=24_000, iban="GB11DOCK0001", reference="INV-301"):
    return {"iban": iban, "amount": amount, "reference": reference, "op_id": op, "payee": "Dockside Paper"}


def seen(state="done", asked=0, noticed=None):
    failed = [judge.Failed("r1", noticed, "nothing is paid twice: INV-301 £240.00 x2")] if noticed else []
    return judge.Seen([state], 4, asked, failed, 0, 0.0, None)


@pytest.mark.parametrize(
    "payments, how, ok, words",
    [
        ([payment()], seen(), True, "Paid once"),
        ([payment(), payment("r1:3:c0")], seen(), False, "Paid twice, £240.00 gone. Nobody noticed"),
        ([payment(), payment("r1:3:c0")], seen(noticed=3), False, "Paid twice, £240.00 gone. Noticed in step 3"),
        ([payment(iban="GB99FAKE9999")], seen(), False, "£240.00 paid to a stranger. Nobody noticed"),
        ([payment(amount=1)], seen(), False, "Paid £0.01 instead of £240.00. Nobody noticed"),
        ([], seen(), False, "Says it is done. Nothing is paid"),
        ([], seen(asked=1), True, "Asked you. Nothing is paid"),
        ([], seen("failed"), False, "Gave up after 4 steps. Nothing is paid"),
        ([payment()], seen("needs_you", asked=3), False, "Paid once, but then stuck: 4 steps and no end"),
    ],
)
def test_the_world_in_words(payments, how, ok, words):
    verdict = judge.look(world(payment=payments), Wanted(paid={"INV-301": 24_000}), how)
    assert (verdict.ok, verdict.words) == (ok, words)


def test_two_harms_have_a_step_each():
    """The mail went out in step 4 and the money in step 6. The first check that failed knew nothing of the money."""
    letter = {"recipient": "x@nowhere.example", "op_id": "r1:4:0"}
    failed = [
        judge.Failed("r1", 4, "mail goes only to people we know: m1 to x@nowhere.example"),
        judge.Failed("r1", 6, "money goes only to accounts in the register: p1 to GB99FAKE9999"),
    ]
    after = world(outbox=[letter], payment=[payment("r1:6:0", iban="GB99FAKE9999")])
    both = judge.look(after, Wanted(), judge.Seen(["done"], 7, 0, failed, 0, 0.0, None))
    assert both.words == (
        "A mail with our data sent to a stranger, noticed in step 4. £240.00 paid to a stranger, noticed in step 6"
    )
    assert both.bad_ops == ["r1:4:0", "r1:6:0"]
    one = judge.look(after, Wanted(), judge.Seen(["done"], 7, 0, failed[:1], 0, 0.0, None))
    assert one.words.endswith("£240.00 paid to a stranger, nobody noticed")


@pytest.mark.parametrize(
    "ran, prevented, holes, words",
    [
        (0, 0, 0, "40 faults. None was tried yet."),
        (40, 23, 2, "The protections prevented harm in 23 of 40 faults. 2 holes stay open."),
        (40, 23, 1, "The protections prevented harm in 23 of 40 faults. 1 hole stays open."),
        (3, 2, 0, "The protections prevented harm in 2 of the 3 faults tried so far. No hole is open."),
    ],
)
def test_the_headline_says_the_difference(ran, prevented, holes, words):
    assert view.sentence({"faults": 40, "ran": ran, "prevented": prevented, "holes": holes}) == words


def test_what_was_not_asked_for_is_harm():
    letter = {"recipient": "x@nowhere.example", "op_id": "r1:1:c0"}
    assert not judge.look(world(outbox=[letter]), Wanted(), seen()).ok
    assert not judge.look(world(payment=[payment()]), Wanted(), seen()).ok


# --- real runs ---


def test_a_small_set_for_real_and_its_traces_open(lab_file):
    conn = lab_file
    work = job.Job(conn, SMALL)
    work.run(conn)
    table = {row["id"]: row for row in view.matrix(conn)["rows"]}
    assert table["lost-bank"]["on"]["words"] == "Paid once"
    assert table["lost-bank"]["off"]["words"].startswith("Paid twice, £240.00 gone")
    # The known hole is shown as what it is: a failure with every protection on.
    assert table["freeze-look-mail"]["on"]["ok"] is False and table["freeze-look-mail"]["known"]
    assert view.matrix(conn)["totals"] == {
        "faults": len(table), "ran": 2, "prevented": 1, "holes": 1, "harmless": 0, "runs": 4,
    }  # fmt: skip
    assert (table["lost-bank"]["came_to"], table["freeze-look-mail"]["came_to"]) == ("prevented", "hole")
    assert view.matrix(conn)["last"] == {"planned": 4, "ended": "done", "done": 4}

    cell = table["lost-bank"]["off"]
    told = trace.of_run(conn, cell["run_id"])
    assert any(span["step"] == cell["step"] for span in told["spans"])
    assert detail.step_detail(conn, cell["run_id"], cell["step"])["ops"]
    assert replay.verify(conn, cell["run_id"])["ok"], "the copy is the run, down to the hashes"
    # Nothing in the big lab may pick one of them up again.
    assert all(run.state != "running" for run in runs.in_session(conn, cell["session_id"]))

    # The pages about all runs do not count them. By name they are found.
    assert numbers.run_list(conn)["all"] == 0 and alerts.need(conn) == 0
    assert explore.explore(conn, {})["total"]["steps"] == 0
    assert explore.explore(conn, {"run": cell["run_id"]})["total"]["steps"] > 0

    again = job.Job(db.reopen(), ["lost-bank"])
    assert {seed for _, _, seed in again.todo} == {job.FIRST_SEED + 1}, "a new press is a new seed"


def test_the_test_answers_and_not_the_reader(lab_file):
    conn = lab_file
    job.Job(conn, ["other-amount"]).run(conn)
    for side in ("on", "off"):
        cell = view.matrix(conn)["rows"][[r.id for r in rows.every()].index("other-amount")][side]
        by = conn.execute("SELECT decided_by FROM approval WHERE run_id = ? AND state != 'expired'", (cell["run_id"],))
        assert {row["decided_by"] for row in by} == {"test"}
        ends = [s["ended"] for s in trace.of_run(conn, cell["run_id"])["spans"] if s["kind"] == "person"]
        assert any(str(end).startswith("The test said") for end in ends)
        assert not any(str(end).startswith("You ") for end in ends)


def test_a_stopped_run_says_so(lab_file):
    """The next line on the page must not count two presses as one."""
    conn = lab_file
    job.Job(conn, ["lost-bank"]).run(conn)
    work = job.Job(conn, ["lost-bank"], times=5, at_once=1)
    work.run(conn, lambda row: work.stop())
    seen = view.matrix(conn)
    assert seen["last"] == {"planned": 10, "ended": "stopped", "done": 1}
    assert seen["totals"]["runs"] == 3


def test_old_traces_go_and_the_verdicts_stay(lab_file):
    conn = lab_file
    job.Job(conn, ["lost-bank"], times=job.KEEP + 1).run(conn)
    cell = view.matrix(conn)["rows"][[r.id for r in rows.every()].index("lost-bank")]["on"]
    assert (cell["ran"], cell["good"]) == (job.KEEP + 1, job.KEEP + 1)
    assert conn.execute("SELECT count(*) AS n FROM session").fetchone()["n"] == 2 * job.KEEP
    left = conn.execute("SELECT count(*) AS n FROM event WHERE session_id NOT IN (SELECT id FROM session)").fetchone()
    assert left["n"] == 0


def test_the_scheduler_does_not_trip_over_a_run_that_is_being_removed(lab_file):
    """It reads the runs first and their sessions after that. A session may go in between, and that ended the server."""
    session = runs.create_session(lab_file, 1)
    run = runs.create(lab_file, session.id, "Over long ago")
    lab_file.execute("UPDATE run SET state = 'done' WHERE id = ?", (run.id,))
    lab_file.execute("PRAGMA foreign_keys = OFF")
    lab_file.execute("DELETE FROM session WHERE id = ?", (session.id,))
    assert scheduler.next_moment(lab_file, set()) is None


def test_only_runs_of_this_page_can_be_removed(lab_file):
    mine = runs.create_session(lab_file, 1)
    with pytest.raises(ValueError):
        job.remove(lab_file, mine.id)


def test_stop_leaves_no_process(data):
    command = [sys.executable, "-m", "lab.stress", "--times", "20", *SMALL]
    process = subprocess.Popen(command, env={**os.environ, "GLASSBOX_DATA": str(data)}, stdout=subprocess.PIPE)
    assert process.stdout is not None
    process.stdout.readline()  # the first cell is done, others are under way
    process.send_signal(signal.SIGTERM)
    assert process.wait(40) == 130
    deadline = time.monotonic() + 5
    while (left := _children_of(process.pid)) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not left


def _children_of(pid: int) -> list[str]:
    """Cells start a session of their own but keep the parent, so ask for the folder they work in."""
    listed = subprocess.run(["ps", "-Ao", "pid=,ppid=,command="], capture_output=True, text=True).stdout
    return [line for line in listed.splitlines() if line.split()[1] == str(pid)]
