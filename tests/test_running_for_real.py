"""Lessons 20 to 24 as a reader would run them. What happened is read from the world's rows."""

from lab.lessons import base, shop
from lab.lessons.base import Task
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
