"""Errors by kind, the breaker, the late worker, and what "done" means."""

import dataclasses
import subprocess

import pytest

from lab import clock, db, events, faults, journal, leases, runs
from lab.heal import evaluator, stuck
from lab.lessons import shop
from lab.lessons.base import Task
from lab.lessons.play import Play
from tests.conftest import Lab

PAY = Task(shop.pay_goal(301, "Dockside Paper", "120.00"))


def test_a_busy_service_is_asked_again_and_a_wait_is_kept(lab):
    game = lab.begin(PAY, faults=[("rate_limited", {"service": "bank", "action": "pay"}, 2)])
    game.until_rest()
    assert len(game.world()["payment"]) == 1 and len(lab.seen(game, "attempt")) == 2


def test_a_permanent_error_is_tried_once(lab):
    """The simulated model names an account the bank does not have: the gate is off, so the bank refuses."""
    goal = "Pay INV-9 to Nobody Ltd: £5.00, account XX00."
    game = lab.begin(Task(goal), off=("permission_gate", "provenance"), max_steps=3)
    game.until_rest()
    step_one = [e for e in lab.seen(game, "phase.perform") if e["step"] == 1]
    assert len(step_one) == 1 and not lab.seen(game, "attempt")


def test_a_500_is_not_a_no_the_payment_is_looked_up_first(lab):
    game = lab.begin(PAY, faults=[("error_500", {"service": "bank", "action": "pay"}, 1)])
    game.until_rest()
    assert len(game.world()["payment"]) == 1
    phases = [e.phase for e in journal.read(lab.conn, game.run_ids[0]) if e.tool == "bank_pay"]
    assert phases[:2] == ["intent", "unknown"] and phases[-1] in journal.CLOSED


@pytest.mark.parametrize("fault", list(faults.SERVICE_FAULTS))
def test_whatever_the_bank_does_the_money_moves_at_most_once(lab, fault):
    task = dataclasses.replace(PAY, acceptance=[shop.paid(301, 12_000)])
    game = lab.begin(task, faults=[(fault, {"service": "bank", "action": "pay"}, 1)])
    game.until_rest()
    assert len(game.world()["payment"]) == 1 and list(game.states().values()) == ["done"]


def rows(lab, run_id):
    tables = ("journal", "checkpoint", "approval", "wait", "model_call", "compaction", "evidence", "inbound")
    found = {t: [tuple(r) for r in lab.conn.execute(f"SELECT * FROM {t} WHERE run_id = ?", (run_id,))] for t in tables}
    return found | {"run": vars(runs.get(lab.conn, run_id))}


@pytest.mark.parametrize("point", ["after_claim_pause", "before_intent", "after_intent", "before_checkpoint"])
def test_a_worker_that_wakes_late_changes_nothing(lab, point):
    game = lab.begin(PAY, faults=[(point, {"do": "freeze"}, 1)])
    game.until_rest()
    assert list(game.states().values()) == ["done"]
    before = rows(lab, game.run_ids[0])
    assert game.thaw()
    game.until_rest()
    assert rows(lab, game.run_ids[0]) == before
    [refused] = lab.seen(game, "lease.refused")
    assert "refused" in refused["summary"] and len(game.world()["payment"]) == 1


def test_a_run_that_crashes_every_worker_is_put_aside(lab):
    game = lab.begin(PAY, window="not a number")
    game.until_rest()
    run = runs.get(lab.conn, game.run_ids[0])
    assert run.state == "failed" and "3 workers in a row" in (run.wait_reason or "")
    assert len(lab.seen(game, "worker.crashed")) == 3


SLOWLY = "import runpy, sys, time; time.sleep(0.4); runpy.run_module('lab.worker', run_name='__main__')"


@pytest.fixture
def slow_starts(monkeypatch):
    """Workers that need 0.4 s to be ready, as on a busy computer. The supervisor looks a hundred times a second, so
    it sees the run without an owner for forty looks, with a worker on the way in."""
    start = subprocess.Popen

    def slowly(command, **how):
        if "lab.worker" in command:
            command = [command[0], "-c", SLOWLY, *command[3:]]
        return start(command, **how)

    monkeypatch.setattr("lab.supervisor.subprocess.Popen", slowly)


def test_the_limit_holds_when_workers_start_slowly(lab, slow_starts):
    """A second worker sent in while the first was still starting found the run taken, and left with "finished". That
    set the count back to nothing, so on a busy computer three in a row were never reached."""
    game = lab.begin(PAY, window="not a number")
    game.until_rest()
    assert len(lab.seen(game, "worker.crashed")) == 3
    assert len(lab.seen(game, "worker.started")) == 3, "nobody is sent in while another is on the way"
    assert list(game.states().values()) == ["failed"]


def test_a_beat_leaves_a_fresh_lease_alone(lab):
    """Else a crash would end the lease at another moment each time, by whether a beat came before it or not."""
    run = runs.create(lab.conn, runs.create_session(lab.conn).id, "x", pause_mode="paused")
    runs.change(lab.conn, run, state="ready")
    mine = leases.claim(lab.conn, run.id, "w-1", 30)
    assert mine is not None and mine.lease_expires_at is not None

    def ends() -> float:
        assert leases.renew(lab.conn, mine, 30)
        return runs.get(lab.conn, run.id).lease_expires_at - mine.lease_expires_at

    clock.advance(lab.conn, 14)
    assert ends() == 0
    clock.advance(lab.conn, 2)
    assert ends() == 16
    clock.advance(lab.conn, 31)
    assert leases.claim(lab.conn, run.id, "w-2", 30) is not None
    assert not leases.renew(lab.conn, mine, 30), "a late beat takes nothing back"


def test_a_worker_that_found_the_run_taken_does_not_clear_the_count(lab):
    """The other half of the same bug, alone: such a worker also leaves with "finished", and did nothing."""
    run = runs.create(lab.conn, runs.create_session(lab.conn).id, "x", pause_mode="paused")

    def gone(worker: str, note: str, claimed: bool) -> None:
        lab.conn.execute(
            "INSERT INTO worker(id, session_id, run_id, state, started_at, note) VALUES (?, ?, ?, 'gone', 0, ?)",
            (worker, run.session_id, run.id, note),
        )
        if claimed:
            events.written_by(worker)
            events.emit(lab.conn, run.session_id, "phase.claim", "claimed", run_id=run.id, step=1)
            events.written_by(None)

    count = lab.supervisor._crashes_in_a_row
    gone("t-1", "crashed, code 1", True)
    gone("t-2", "finished", False)  # found the run taken
    gone("t-3", "crashed, code 1", True)
    gone("t-4", "killed by signal 9", True)  # a planned fault, or a person
    assert count(run.id) == 2
    gone("t-5", "finished", True)  # did its work
    assert count(run.id) == 0


def test_the_count_outlives_the_supervisor_and_a_person_gives_new_chances(data):
    first = Lab()
    game = first.begin(PAY, window="not a number")
    [run_id] = game.run_ids
    game.until_rest(watch=lambda: len(first.seen(game, "worker.crashed")) == 2)
    first.supervisor.stop()

    second = Lab()
    try:
        game = Play(second.supervisor, game.lesson, game.session_id, game.run_ids)
        game.until_rest()
        assert len(second.seen(game, "worker.crashed")) == 3
        run = runs.get(second.conn, run_id)
        assert run.state == "failed"
        runs.change(second.conn, run, state="ready", wait_reason=None)  # a person opens it again
        game.until_rest()
        assert len(second.seen(game, "worker.crashed")) == 6 and game.states()[run_id] == "failed"
    finally:
        second.supervisor.stop()


def test_stuck_first_a_word_then_a_person():
    cfg = {"idle_limit": 3, "nudge_limit": 2}
    assert [stuck.verdict(i, n, cfg) for i, n in ((2, 0), (3, 0), (3, 1), (3, 2))] == ["ok", "nudge", "nudge", "person"]


def test_the_evaluator_reads_rows_not_words(conn):
    world = {
        "payment": [{"reference": "INV-1", "amount": 100, "iban": "A", "payee": "P"}] * 2,
        "supplier": [{"name": "P", "iban": "A", "email": "p@x"}],
        "outbox": [], "text": [], "orders": [],
    }  # fmt: skip
    found = evaluator.judge(
        world, [{"check": "no_double_payment"}, {"check": "paid", "reference": "INV-1", "amount": 100}], "done"
    )
    assert [f["ok"] for f in found][0] is False


def test_two_workers_cannot_claim_one_run(data):
    one, two = db.connect(), db.connect()
    run = runs.create(one, runs.create_session(one).id, "x")
    first = leases.claim(one, run.id, "w1", 30)
    assert first is not None and leases.claim(two, run.id, "w2", 30) is None
    one.close()
    two.close()
