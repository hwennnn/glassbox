"""Errors by kind, the breaker, the late worker, and what "done" means."""

import dataclasses

import pytest

from lab import db, faults, journal, runs
from lab.heal import evaluator, stuck
from lab.lessons import shop
from lab.lessons.base import Task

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
    from lab import leases

    one, two = db.connect(), db.connect()
    run = runs.create(one, runs.create_session(one).id, "x")
    first = leases.claim(one, run.id, "w1", 30)
    assert first is not None and leases.claim(two, run.id, "w2", 30) is None
    one.close()
    two.close()
