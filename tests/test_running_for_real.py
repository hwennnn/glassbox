"""Lessons 20 to 24 as a reader would run them. What happened is read from the world's rows."""

from dataclasses import replace

import pytest

from lab.lessons import base, lesson_21, shop
from lab.lessons.base import Task, Variant
from lab.lessons.play import Play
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
