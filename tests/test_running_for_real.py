"""Lessons 20 to 24 as a reader would run them. What happened is read from the world's rows."""

import re
from dataclasses import replace

import pytest

from lab import clock, cockpit, runs, server
from lab.lessons import base, lesson_21, lesson_22, lesson_23, shop
from lab.lessons.base import Task, Variant
from lab.lessons.play import Play
from lab.web import Request
from tests.lesson_runs import run


def said(result, name: str) -> list[str]:
    """The lines of the trace with this name."""
    return [line for line in result["trace"].splitlines() if line[4:].split(" ")[0] == name]


# --- 20: new code, old run ---


def test_20_the_newest_program_does_not_fit_the_old_journal():
    end = run(20, 1)
    assert end["state"] == ["failed"] and len(said(end, "worker.crashed")) == 3
    world = end["world"]
    assert (len(world["payment"]), len(world["text"]), world["orders"][0]["status"]) == (1, 1, "late"), "half a job"


def test_20_a_pinned_run_ends_with_the_program_it_began_with():
    end = run(20, 2)
    assert end["state"] == ["done"] and not said(end, "worker.crashed")
    assert end["world"]["orders"][0]["status"] == "paid" and len(end["world"]["text"]) == 1
    assert not end["world"]["outbox"], "program 1 knows nothing of receipts"


def test_20_a_patch_point_lets_an_old_run_move():
    end = run(20, 3)
    assert end["state"] == ["done"] and len(end["world"]["text"]) == 1
    assert [mail["subject"] for mail in end["world"]["outbox"]] == ["Receipt INV-2001"]


def test_20_a_run_that_begins_after_the_release_has_the_new_program(lab):
    """The number is saved per run, and not for the whole session."""
    game = lab.begin([Task(shop.pay_goal(2002, "Dockside Paper", "10.00"))], release_after=0)
    game.run()
    assert [mail["subject"] for mail in game.world()["outbox"]] == ["Receipt INV-2002"]
    assert not lab.seen(game, "worker.crashed")


def test_a_lesson_names_only_guards_and_concepts_that_exist():
    from lab.concepts import CONCEPTS
    from lab.guards import GUARDS

    for lesson in base.every():
        assert {name for v in lesson.variants for name in v.off} <= set(GUARDS)
        assert set(lesson.concepts) <= set(CONCEPTS), lesson.number


# --- 21: undo half a job ---


def shelves(world) -> tuple[str, list[int], str]:
    status = {order["id"]: order["status"] for order in world["orders"]}
    return status["ORD-21"], [p["amount"] for p in world["payment"]], status["VAN-9"]


def test_21_without_undo_the_job_stays_half_done():
    end = run(21, 1)
    assert shelves(end["world"]) == ("ordered", [18_000], "full")
    assert "NOT DONE: the job is done as a whole" in end["trace"], "the judge did see it"


def test_21_a_new_key_pays_the_money_back_twice():
    assert shelves(run(21, 2)["world"]) == ("cancelled", [18_000, -18_000, -18_000], "full")


def test_21_each_opposite_runs_once_newest_first():
    end = run(21, 3)
    assert shelves(end["world"]) == ("cancelled", [18_000, -18_000], "full")
    done = [e for e in said(end, "result") if "200 OK. INV-2101 was paid back" in e or "cancelled" in e]
    assert "paid back" in done[0] and "cancelled" in done[1]
    book = end["files"]["ledger.csv"].splitlines()
    assert len(book) == 2 and book[1].startswith("TAKEN BACK INV-2101")


def job(lab, *faults, van="full"):
    lesson = lesson_21.LESSON
    orders = [{**o, "status": van} if o["id"] == "VAN-9" else o for o in lesson.world["orders"]]
    changed = replace(lesson, world={**lesson.world, "orders": orders}, variants=(Variant("t", faults=faults),))
    session_id, run_ids = base.start(lab.conn, changed, variant=changed.variants[0])
    return Play(lab.supervisor, changed, session_id, run_ids)


@pytest.mark.parametrize("tool", ["bank_refund", "order_set", "file_append"])
@pytest.mark.parametrize("point", ["before_intent", "after_intent", "reply_not_saved", "after_result"])
def test_a_crash_anywhere_in_the_undo_changes_nothing(lab, point, tool):
    if tool == "file_append" and point in ("after_intent", "reply_not_saved"):
        pytest.skip("a change on our own disk has no such moment")
    game = job(lab, (point, {"tool": tool, "step": 5}, 1))
    game.run()
    assert len(lab.seen(game, "fault.kill")) == 1, "the fault must really have fired"
    assert shelves(game.world()) == ("cancelled", [18_000, -18_000], "full")


def test_a_whole_job_is_left_alone(lab):
    game = job(lab, van="free")
    game.run()
    assert shelves(game.world()) == ("ordered", [18_000], "booked")
    assert not lab.seen(game, "undo.started") and set(game.states().values()) == {"done"}


def test_a_cancel_takes_the_job_back_too(lab):
    game = job(lab, van="free")
    game.until_rest(watch=lambda: bool(game.world()["payment"]))
    lab.conn.execute("UPDATE run SET cancel_requested = 1 WHERE id = ?", (game.run_ids[0],))
    game.run()
    assert set(game.states().values()) == {"cancelled"}
    assert shelves(game.world()) == ("cancelled", [18_000, -18_000], "free")


# --- 22: the job that kills every worker ---


def crashes_before_the_others(end) -> int:
    lines = end["trace"].splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith("r2 step 1"))
    return sum("worker.crashed" in line for line in lines[:first])


def test_22_without_a_budget_the_others_wait_for_every_crash():
    end = run(22, 1)
    assert len(said(end, "worker.crashed")) == crashes_before_the_others(end) == 12


def test_22_three_tries_and_then_the_shelf():
    end = run(22, 2)
    assert len(said(end, "worker.crashed")) == 3 and crashes_before_the_others(end) == 1
    waits = [int(re.search(r"in (\d+) s", line).group(1)) for line in said(end, "run.set_back")]
    assert len(waits) == 2 and 30 <= waits[0] <= 60 <= waits[1] <= 120, "each wait is longer, with some luck in it"
    assert len(said(end, "run.shelved")) == 1 and end["state"] == ["done"] * 3
    assert sorted(p["amount"] for p in end["world"]["payment"]) == [3_000, 4_500, 7_500]


def test_what_is_still_broken_comes_back_to_the_shelf_after_three_more_tries(lab):
    lesson = lesson_22.LESSON
    changed = replace(lesson, variants=(Variant("t", faults=lesson_22._empty(5)),))
    session_id, run_ids = base.start(lab.conn, changed, variant=changed.variants[0])
    game = Play(lab.supervisor, changed, session_id, run_ids)
    game.until_rest()
    assert list(game.states().values()) == ["needs_you", "done", "done"] and len(lab.seen(game, "worker.crashed")) == 3
    [card] = game.open_questions()
    assert "NoneType" in card["shown"], "a person must see why"
    game.run()
    assert len(lab.seen(game, "worker.crashed")) == 5 and len(lab.seen(game, "run.shelved")) == 1
    assert set(game.states().values()) == {"done"} and len(game.world()["payment"]) == 3


# --- how it ends, in one word that every page reads ---


def test_a_clean_undo_has_an_outcome_of_its_own():
    assert [r.outcome for r in run(21, 3)["runs"]] == ["taken_back"]


@pytest.mark.parametrize(("number", "variant"), [(21, 1), (21, 2), (20, 1), (20, 2)])
def test_nothing_else_is_called_taken_back(number, variant):
    assert [r.outcome for r in run(number, variant)["runs"]] == [None]


def test_money_that_came_back_twice_is_not_told_as_a_payment_below_nothing():
    trace = run(21, 2)["trace"]
    assert "£180.00 was paid back twice" in trace and "£-180.00 is paid" not in trace


# --- 23: the alarm that rings twice ---


def mornings(world) -> list[str]:
    return sorted(p["reference"].removeprefix("INV-23") for p in world["payment"])


def test_23_without_a_key_two_schedulers_pay_twice_and_the_weekend_is_lost():
    end = run(23, 1)
    assert mornings(end["world"]) == ["27", "27", "30", "30"] and not said(end, "alarm.kept")


def test_23_a_planned_time_has_one_run_and_the_run_says_what_was_skipped():
    end = run(23, 2)
    assert mornings(end["world"]) == ["27", "30"] and len(said(end, "alarm.kept")) == 2
    assert "2 time(s) before it were missed" in said(end, "alarm.rang")[-1]


def test_23_missed_times_are_made_up_for_once_each():
    end = run(23, 3)
    assert mornings(end["world"]) == ["27", "28", "29", "30"] and len(said(end, "alarm.kept")) == 4
    assert [line.rpartition(", ")[2] for line in said(end, "alarm.rang")[1:3]] == ["48 hours late", "24 hours late"]


@pytest.mark.parametrize("change", ["pause_mode = 'paused'", "state = 'cancelled'"])
def test_nothing_rings_in_a_lesson_that_was_paused_or_stopped(lab, change):
    session_id, run_ids = base.start(lab.conn, lesson_23.LESSON, variant=lesson_23.LESSON.variants[2])
    lab.conn.execute(f"UPDATE run SET {change} WHERE id = ?", (run_ids[0],))
    Play(lab.supervisor, lesson_23.LESSON, session_id, run_ids).until_rest()
    assert len(runs.in_session(lab.conn, session_id)) == 1


@pytest.mark.parametrize(
    ("lesson", "variant", "guard", "times"),
    [(lesson_21.LESSON, 2, "undo", 1), (lesson_22.LESSON, 1, "try_budget", 3), (lesson_23.LESSON, 1, "due_key", 2)],
)
def test_the_bar_shows_that_the_guard_stepped_in(lab, lesson, variant, guard, times):
    session_id, run_ids = base.start(lab.conn, lesson, variant=lesson.variants[variant])
    Play(lab.supervisor, lesson, session_id, run_ids).run()
    [shown] = [g for g in cockpit.guards_of(lab.conn, runs.get_session(lab.conn, session_id)) if g["name"] == guard]
    assert len(shown["hits"]) == times


def test_23_has_the_same_days_after_a_lesson_that_moved_the_clock(lab):
    clock.advance(lab.conn, 12 * clock.DAY + 5 * clock.HOUR)
    lesson = lesson_23.LESSON
    session_id, run_ids = base.start(lab.conn, lesson, variant=lesson.variants[2])
    game = Play(lab.supervisor, lesson, session_id, run_ids)
    game.run()
    assert mornings(game.world()) == ["27", "28", "29", "30"]
    assert "rang for Mon 30 Mar" in lab.seen(game, "alarm.rang")[-1]["summary"]


@pytest.mark.parametrize("variant", [0, 1])
@pytest.mark.parametrize("crashes", [1, 3])
def test_a_job_that_kills_its_workers_can_still_be_stopped(lab, variant, crashes):
    lesson = lesson_22.LESSON
    session_id, run_ids = base.start(lab.conn, lesson, variant=lesson.variants[variant])
    game = Play(lab.supervisor, lesson, session_id, run_ids)
    game.until_rest(watch=lambda: len(lab.seen(game, "worker.crashed")) >= crashes)
    server.cancel(Request(lab.conn, "POST", "/"), runs.get(lab.conn, run_ids[0]))
    game.until_rest()
    assert game.states() == {run_ids[0]: "cancelled", run_ids[1]: "done", run_ids[2]: "done"}
    assert len(lab.seen(game, "worker.crashed")) <= crashes + 1
