"""Processes that die or hang without telling anybody. Every signal here is a real one, sent from outside."""

import os
import signal
import subprocess
import sys
import textwrap
import time

import pytest

from lab import clock, db, freeze, journal, paths, runs, volume
from lab.lessons import shop
from lab.lessons.base import Lesson, Task, start
from lab.lessons.play import Play
from lab.supervisor import DataInUse, Supervisor

PAY = shop.pay_goal(301, "Dockside Paper", "120.00")
SLEEPER = {"suppliers": shop.SUPPLIERS, "orders": [shop.LATE_ORDER], "reactions": [shop.TIDEWATER_ANSWERS]}


@pytest.fixture
def impatient(lab):
    """Ten real seconds of silence are right for a person and long for a test."""
    lab.supervisor.silent_after = 1.0
    yield lab
    lab.supervisor.silent_after = 10.0


# --- the services ---


def test_dead_services_are_started_again_and_no_run_is_lost(lab):
    goal = " ".join(shop.pay_goal(310 + i, "Dockside Paper", "10.00") for i in range(3))
    checks = [shop.paid(310 + i, 1000) for i in range(3)]
    game = lab.begin(Task(goal, checks), pace_ms=30)
    game.until_rest(watch=lambda: bool(lab.seen(game, "phase.perform")))
    os.kill(lab.supervisor.services.pid, signal.SIGKILL)
    game.until_rest()
    assert list(game.states().values()) == ["done"]
    assert sorted(p["reference"] for p in game.world()["payment"]) == ["INV-310", "INV-311", "INV-312"]
    assert not lab.seen(game, "worker.crashed")
    assert lab.seen(game, "services.restarted")


def test_a_payment_whose_answer_died_with_the_services_is_made_once(lab):
    frozen = [("service_committed_no_reply", {"service": "bank", "do": "freeze"}, 1)]
    game = lab.begin(Task(PAY, [shop.paid(301, 12000)]), faults=frozen)
    game.until_rest(watch=lambda: bool(lab.seen(game, "fault.freeze")))
    os.kill(lab.supervisor.services.pid, signal.SIGKILL)
    game.until_rest()
    assert list(game.states().values()) == ["done"]
    assert len(game.world()["payment"]) == 1


def test_a_run_that_is_given_up_gives_its_money_back(lab, monkeypatch):
    lesson = Lesson(0, "test", "", (), (), (Task(PAY),), {"suppliers": shop.SUPPLIERS}, session_budget=6.0)
    session_id, [run_id] = start(lab.conn, lesson, pause_mode="paused")
    lab.conn.execute("UPDATE session SET budget_reserved = 5 WHERE id = ?", (session_id,))
    lab.conn.execute("UPDATE run SET budget_held = 5 WHERE id = ?", (run_id,))
    lab.supervisor._give_up(runs.get(lab.conn, run_id))
    assert runs.get(lab.conn, run_id).state == "failed"
    assert runs.get_session(lab.conn, session_id).budget_reserved == 0


# --- a worker that hangs ---


def test_a_worker_that_falls_silent_loses_its_run(impatient):
    lab = impatient
    game = lab.begin(Task(PAY), pace_ms=60)
    sleeper = lab.begin(Task("Look: ORD-77 is late. Close March."), world=SLEEPER)
    game.until_rest(watch=lambda: bool(lab.seen(game, "phase.send")))
    [hung] = [p for run, p in lab.supervisor.workers.values() if run == game.run_ids[0]]
    freeze.other(lab.conn, hung.pid)  # nobody writes down that it is frozen
    game.until_rest()
    assert lab.seen(game, "worker.silent")
    assert list(game.states().values()) == ["done"] and len(game.world()["payment"]) == 1
    assert list(sleeper.states().values()) == ["done"], "it did not hold up the others either"
    assert game.thaw()
    game.until_rest()
    assert len(game.world()["payment"]) == 1


WRITER = """
import sys, threading, time
from lab import db, freeze
def write(hold):
    with db.tx(conn):
        conn.execute("UPDATE t SET n = n + 1")
        time.sleep(hold)
conn = db.open_file(sys.argv[1])
if sys.argv[2] == "other":
    print("up", flush=True)
    while True:
        write(0.01)
        time.sleep(0.004)
def beat():
    while True:
        with freeze.beating:
            write(0.01)
        time.sleep(0.001)
threading.Thread(target=beat, daemon=True).start()
while True:
    time.sleep(0.013)
    print("up", flush=True)
    freeze.myself()
"""


@pytest.mark.parametrize("who", ["other", "myself"])
def test_a_frozen_process_never_keeps_the_write_lock(tmp_path, who):
    """It writes most of the time. Stopped at any moment, it must leave the others able to write."""
    file = tmp_path / "x.db"
    conn = db.open_file(file)
    conn.execute("CREATE TABLE t(n)")
    conn.execute("INSERT INTO t VALUES (0)")
    writer = subprocess.Popen([sys.executable, "-c", WRITER, str(file), who], stdout=subprocess.PIPE)
    assert writer.stdout is not None
    try:
        writer.stdout.readline()
        for _ in range(10):
            if who == "other":
                freeze.other(conn, writer.pid)
            while freeze._state(writer.pid) != "T":
                time.sleep(0.005)
            conn.execute("PRAGMA busy_timeout = 300")
            conn.execute("UPDATE t SET n = n + 1")  # "database is locked" if it was stopped inside a write
            conn.execute("PRAGMA busy_timeout = 10000")
            os.kill(writer.pid, signal.SIGCONT)
            time.sleep(0.02)
    finally:
        writer.kill()
        writer.wait()


def test_a_slow_worker_is_not_a_silent_one(impatient):
    lab = impatient
    game = lab.begin(Task(PAY), model_ms=1500)
    game.until_rest()
    assert not lab.seen(game, "worker.silent")
    assert len(lab.seen(game, "worker.started")) == 1


# --- one data folder, one server ---


def test_a_second_supervisor_on_the_same_data_is_refused(data):
    first = Supervisor()
    with pytest.raises(DataInUse, match=str(os.getpid())):
        Supervisor()
    first.start_services()
    first.stop()
    Supervisor().stop()  # free again


def test_the_server_says_so_and_does_not_start(data):
    first = Supervisor()
    env = {**os.environ, "GLASSBOX_DATA": str(data)}
    command = [sys.executable, "-m", "lab.server", "--port", "0"]
    second = subprocess.run(command, env=env, capture_output=True, text=True, timeout=20)
    first.stop()
    assert second.returncode != 0 and "GLASSBOX_DATA" in second.stderr


def test_a_frozen_worker_of_a_killed_server_is_buried_by_the_next(data):
    first = Supervisor()
    first.start_services()
    frozen = (("after_intent", {"tool": "bank_pay", "do": "freeze"}, 1),)
    lesson = Lesson(0, "test", "", (), (), (Task(PAY),), {"suppliers": shop.SUPPLIERS}, faults=frozen)
    session_id, run_ids = start(first.conn, lesson)
    Play(first, lesson, session_id, run_ids).until_rest(watch=lambda: "frozen" in states(first))
    [(_, process)] = first.workers.values()
    services, first.workers, first.services = first.services, {}, None  # what a SIGKILL would leave behind
    first.stop()
    services.terminate()
    services.wait()
    second = Supervisor()
    try:
        assert process.wait(timeout=5) == -signal.SIGKILL
        assert states(second) == ["gone"]
    finally:
        second.stop()


def states(supervisor):
    return [row["state"] for row in supervisor.conn.execute("SELECT state FROM worker")]


# --- the disk ---


def test_a_crash_while_the_disk_is_put_away_loses_nothing(conn, data):
    run = runs.create(conn, runs.create_session(conn).id, "x")
    result = {"args": {"path": "ledger.csv", "line": "INV-1"}, "result": {"ok": True}}
    journal.append(
        conn, run, op_id="o1", step=1, kind="tool", tool="file_append", phase="result", payload=result,
        event="e", summary="s",
    )  # fmt: skip
    volume.append_line(run.id, "ledger.csv", "INV-1", "o1")
    dies = f"""
        import os, shutil, signal
        from lab import db, volume
        real = shutil.rmtree
        def rmtree(path):
            real(path)
            os.kill(os.getpid(), signal.SIGKILL)
        volume.shutil.rmtree = rmtree
        volume.sleep(db.reopen(), "{run.session_id}", "{run.id}", 1)
    """
    env = {**os.environ, "GLASSBOX_DATA": str(data), "PYTHONPATH": str(paths.ROOT)}
    killed = subprocess.run([sys.executable, "-c", textwrap.dedent(dies)], env=env, timeout=20)
    assert killed.returncode == -signal.SIGKILL
    volume.wake(conn, run.session_id, run.id, 2)
    assert "INV-1" in (volume.read(run.id, "ledger.csv") or "")


# --- the register behind the gate ---


def test_one_failed_look_at_the_register_is_not_a_no(lab):
    game = lab.begin(Task(PAY), faults=[("error_500", {"service": "suppliers", "action": "list"}, 1)])
    game.until_rest()
    assert len(game.world()["payment"]) == 1


def test_when_the_register_is_away_the_run_waits_for_it(lab):
    began = clock.now(lab.conn)
    game = lab.begin(Task(PAY), faults=[("error_500", {"service": "suppliers", "action": "list"}, 6)])
    game.until_rest()
    assert len(game.world()["payment"]) == 1
    assert clock.now(lab.conn) - began >= clock.HOUR
    assert not [e for e in lab.seen(game, "phase.gate") if "deny" in e["summary"]]


def test_the_gate_claims_only_what_it_knows(lab):
    game = lab.begin(Task("Pay INV-9 to New Printer: £10.00, account GB55NEWP0005."))
    game.until_rest()
    [no] = [e["summary"] for e in lab.seen(game, "phase.gate") if e["status"] == "fail"]
    assert "is not New Printer's account in our register" in no
    assert "outside" not in no, "the owner typed it; the gate only compared it"
