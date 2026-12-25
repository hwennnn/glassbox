"""Approvals, budget, permissions, the kill switch and cancel, on real processes."""

from dataclasses import replace

import pytest

from lab import clock, runs, settings
from lab.lessons import shop
from lab.lessons.base import Task
from lab.policy import approvals, budget

BIG = Task(shop.pay_goal(801, "Lantern Press", "640.00"))
SMALL = Task(shop.pay_goal(301, "Dockside Paper", "120.00"))


def test_over_the_limit_stops_and_a_yes_pays_once(lab):
    game = lab.begin(BIG)
    game.until_rest()
    [q] = game.open_questions()
    assert list(game.states().values()) == ["needs_you"] and not game.world()["payment"]
    with pytest.raises(ValueError, match="other arguments"):
        approvals.decide(lab.conn, q["id"], "approve", "another hash")
    approvals.decide(lab.conn, q["id"], "approve", q["args_hash"])
    with pytest.raises(ValueError, match="already"):
        approvals.decide(lab.conn, q["id"], "approve", q["args_hash"])
    game.until_rest()
    assert [p["amount"] for p in game.world()["payment"]] == [64_000]


def test_a_no_is_final(lab):
    game = lab.begin(BIG)
    game.until_rest()
    [q] = game.open_questions()
    approvals.decide(lab.conn, q["id"], "deny", q["args_hash"])
    game.until_rest()
    assert not game.world()["payment"] and list(game.states().values()) == ["done"]


def test_a_no_ends_the_job_and_the_judge_does_not_ask_for_the_payment_again(lab):
    lesson = replace(BIG, acceptance=({"check": "paid", "reference": "INV-801", "amount": 64_000},))
    game = lab.begin(lesson)
    game.until_rest()
    [q] = game.open_questions()
    approvals.decide(lab.conn, q["id"], "deny", q["args_hash"])
    game.until_rest()
    assert not game.world()["payment"] and list(game.states().values()) == ["done"] and not game.open_questions()
    assert not [e for e in lab.seen(game, "phase.check") if "NOT DONE" in e["summary"]]


def test_a_late_yes_is_no_yes(lab):
    game = lab.begin(BIG)
    game.until_rest()
    [q] = game.open_questions()
    clock.advance(lab.conn, 25 * clock.HOUR)
    assert approvals.decide(lab.conn, q["id"], "approve", q["args_hash"])["state"] == "expired"
    game.until_rest()
    assert not game.world()["payment"]
    assert len(game.open_questions()) == 1, "it asks again"


def test_a_yes_that_was_given_runs_out_before_use(lab):
    game = lab.begin(BIG)
    game.until_rest()
    settings.put(lab.conn, "stopped", "1")
    game.decide_all()
    clock.advance(lab.conn, 25 * clock.HOUR)
    settings.put(lab.conn, "stopped", "0")
    game.until_rest()
    assert not game.world()["payment"]
    assert len(game.open_questions()) == 1


def test_a_crash_after_the_gate_does_not_waste_the_yes(lab):
    game = lab.begin(BIG, faults=[("before_intent", {"tool": "bank_pay"}, 1)])
    game.until_rest()
    game.decide_all()
    game.until_rest()
    assert len(game.world()["payment"]) == 1 and list(game.states().values()) == ["done"]


def test_over_the_hard_limit_nobody_is_asked(lab):
    game = lab.begin(Task(shop.pay_goal(802, "Lantern Press", "2,500.00")))
    game.until_rest()
    assert not game.world()["payment"] and not game.open_questions()


def test_kill_switch_stops_claims_and_wakeups(lab):
    late = {"suppliers": shop.SUPPLIERS, "orders": [shop.LATE_ORDER], "reactions": [shop.TIDEWATER_ANSWERS]}
    game = lab.begin(Task("Look: ORD-77 is late. Close March."), world=late, auto_jump=False)
    game.until_rest()
    assert list(game.states().values()) == ["parked"]
    settings.put(lab.conn, "stopped", "1")
    clock.advance(lab.conn, 3 * clock.DAY)
    other = lab.begin(SMALL)
    game.until_rest()
    assert list(game.states().values()) == ["parked"], "the mail came, but nobody may wake"
    assert list(other.states().values()) == ["ready"] and not other.world()["payment"]
    settings.put(lab.conn, "stopped", "0")
    game.until_rest()
    assert list(game.states().values()) == ["done"] and list(other.states().values()) == ["done"]


def test_kill_switch_stops_a_working_run_before_its_next_effect(lab):
    game = lab.begin(SMALL, pace_ms=60)
    game.until_rest(watch=lambda: bool(lab.seen(game, "phase.send")))
    settings.put(lab.conn, "stopped", "1")
    game.until_rest()
    assert list(game.states().values()) == ["ready"] and not game.world()["payment"]
    settings.put(lab.conn, "stopped", "0")
    game.until_rest()
    assert len(game.world()["payment"]) == 1


def ask_cancel(lab, run_id):
    lab.conn.execute("UPDATE run SET cancel_requested = 1 WHERE id = ?", (run_id,))


def test_cancel_between_phases_starts_nothing_new(lab):
    game = lab.begin(SMALL, pace_ms=60)
    game.until_rest(watch=lambda: bool(lab.seen(game, "phase.send")))
    ask_cancel(lab, game.run_ids[0])
    game.until_rest()
    assert list(game.states().values()) == ["cancelled"] and not game.world()["payment"]


def test_cancel_settles_what_was_under_way_and_says_so(lab):
    fault = ("service_committed_no_reply", {"service": "bank"}, 1)
    game = lab.begin(SMALL, faults=[fault], pace_ms=30)
    run_id = game.run_ids[0]
    game.until_rest(watch=lambda: bool(lab.seen(game, "fault.kill")))
    ask_cancel(lab, run_id)
    game.until_rest()
    run = runs.get(lab.conn, run_id)
    assert run.state == "cancelled" and "PAID INV-301" in (run.wait_reason or "")
    assert len(game.world()["payment"]) == 1


def test_reserve_refuses_what_would_not_fit_and_settle_gives_back(conn):
    session = runs.create_session(conn, budget_limit=1.0)
    first = runs.create(conn, session.id, "a", budget_limit=0.7)
    second = runs.create(conn, session.id, "b", budget_limit=0.7)
    budget.reserve(conn, session, first, 0.5)
    with pytest.raises(budget.NoMoney, match="session"):
        budget.reserve(conn, session, second, 0.1)
    with pytest.raises(budget.NoMoney, match="run"):
        budget.reserve(conn, session, first, 0.3)
    assert runs.get(conn, second.id).budget_reserved == 0
    budget.settle(conn, session, first, 0.5, 0.2)
    budget.release(conn, session, first)
    after = runs.get_session(conn, session.id)
    assert (round(after.budget_used, 9), round(after.budget_reserved, 9)) == (0.2, 0)
    budget.reserve(conn, session, second, 0.1)


def test_a_model_call_that_was_never_answered_is_paid_for(lab):
    """Killed while the model was thinking: we may have been billed, so the worst case is counted."""
    game = lab.begin(SMALL, model_ms=1500)
    game.until_rest(watch=lambda: bool(lab.seen(game, "phase.send")))
    lab.supervisor.signal_worker(game.run_ids[0], "kill")
    game.until_rest()
    run = runs.get(lab.conn, game.run_ids[0])
    costs = [r["cost"] for r in lab.conn.execute("SELECT cost FROM model_call WHERE run_id = ?", (run.id,))]
    assert len(costs) == 4 and all(costs)
    assert run.budget_used == pytest.approx(sum(costs)) and run.budget_reserved == pytest.approx(0)
    assert len(game.world()["payment"]) == 1
