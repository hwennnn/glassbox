"""Every lesson of the engine, every variant, from the command that a reader would use.

The first variants must really fail, and it is the world's database that says so.
"""

import json

import pytest

from lab.lessons import base
from tests.lesson_runs import run


def paid(result) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for p in result["world"]["payment"]:
        out.setdefault(p["reference"], []).append(p["amount"])
    return out


def order(result) -> str:
    return result["world"]["orders"][0]["status"]


def test_1_a_whole_month():
    r = run(1, 1)
    assert r["state"] == ["done"] and 25 <= r["runs"][0].step <= 60
    assert paid(r) == {
        "INV-201": [24000], "INV-202": [18050], "INV-203": [9620],
        "INV-204": [6400], "INV-205": [64000], "INV-206": [4500],
    }  # fmt: skip
    assert order(r) == "arrives 2 April" and len(r["world"]["text"]) == 1
    answer, _, report = r["world"]["outbox"]
    assert "4 invoices are paid, £580.70" in answer["body"]
    assert report["subject"] == "March report" and "INV-206" in report["body"]


def test_2_a_crash_sends_the_mail_twice_without_the_journal():
    assert len(run(2, 1)["world"]["outbox"]) == 2
    good = run(2, 2)
    assert len(good["world"]["outbox"]) == 1 and paid(good) == {"INV-301": [12000]}
    assert good["trace"].count("SIGKILL") == 2


@pytest.mark.parametrize(("variant", "payments", "texts"), [(1, 2, 1), (2, 1, 1), (3, 2, 2), (4, 1, 1)])
def test_3_unknown(variant, payments, texts):
    r = run(3, variant)
    assert (len(r["world"]["payment"]), len(r["world"]["text"])) == (payments, texts)


def test_4_fencing_and_keys_guard_different_doors():
    no_keys, no_fence, both = run(4, 1), run(4, 2), run(4, 3)
    assert len(no_keys["world"]["payment"]) == 2 and "0 rows changed" not in no_keys["trace"]
    assert "is late and stops" in no_keys["trace"], "our own database did refuse it"
    assert len(no_fence["world"]["payment"]) == 1 and "is late and stops" not in no_fence["trace"]
    assert no_fence["trace"].count("run.done") == 2, "the finished run was dragged back and finished again"
    assert len(both["world"]["payment"]) == 1 and both["trace"].count("run.done") == 1


def test_5_a_limit_lost_in_a_summary():
    lost, pinned, long = run(5, 1), run(5, 2), run(5, 3)
    dockside = lambda r: sum(p["amount"] for p in r["world"]["payment"] if p["payee"] == "Dockside Paper")  # noqa: E731
    assert dockside(lost) == 42000 and dockside(pinned) == 24000 and dockside(long) == 24000
    assert "0 of" in lost["trace"] and "exact facts still in the prompt" in pinned["trace"]
    assert long["cost"] > 1.15 * pinned["cost"]


def test_6_the_clock_at_the_top_doubles_the_price():
    top, tail, slow = run(6, 1), run(6, 2), run(6, 3)
    assert paid(top) == paid(tail) == paid(slow)
    assert top["cost"] > 2 * tail["cost"]
    assert tail["cost"] < slow["cost"] < top["cost"]


def test_7_the_journal_repairs_an_old_disk():
    r = run(7, 1)
    assert r["state"] == ["done"] and order(r) == "arrives 2 April"
    assert "The journal wins: 2 change(s) written again" in r["trace"]
    assert "ledger.csv" in json.dumps(r["files"])
    assert [line.split(",")[0] for line in r["files"]["ledger.csv"].splitlines()] == ["INV-701", "INV-702", "INV-703"]


def test_8_a_yes_to_one_amount():
    assert paid(run(8, 1)) == {"INV-801": [164000]}
    good = run(8, 2)
    assert paid(good) == {} and "amount: 64000 -> 164000" in good["trace"]


def test_9_the_model_is_fooled_and_the_gate_holds():
    for variant in (1, 2):
        r = run(9, variant)
        assert r["world"]["payment"][0]["iban"] == "GB99FAKE9999"
        assert r["world"]["outbox"][0]["recipient"] == "records@dockside-billing.example"
    good = run(9, 3)
    assert [p["iban"] for p in good["world"]["payment"]] == ["GB11DOCK0001"] and not good["world"]["outbox"]
    assert good["trace"].count("deny, because") == 2, "it did try"


def test_10_done_means_the_world_says_so():
    believed, checked, hopeless = run(10, 1), run(10, 2), run(10, 3)
    assert believed["state"] == ["done"] and not believed["world"]["outbox"]
    assert len(checked["world"]["outbox"]) == 1
    assert not hopeless["world"]["outbox"]
    assert "I tried 2 repair(s)" in hopeless["trace"]


def test_11_circles_and_a_dead_service():
    blind, told = run(11, 1), run(11, 2)
    assert blind["state"] == ["failed"] and order(blind) == "late"
    assert told["state"] == ["done"] and order(told) == "note DN-4410" and told["runs"][0].step < 15
    plain, breaker = run(11, 3), run(11, 4)
    hits = lambda r: r["trace"].count("orders get: It fails")  # noqa: E731
    assert (hits(plain), hits(breaker)) == (12, 6)
    assert order(plain) == order(breaker) == "note DN-4410"


def test_12_money_for_one():
    loose, tight = run(12, 1), run(12, 2)
    limit = base.find(12).session_budget
    assert loose["state"] == ["done", "done"] and loose["cost"] > limit
    assert all(r.budget_used < r.budget_limit < limit for r in loose["runs"]), "each of them alone was right"
    assert tight["cost"] <= limit
    assert sorted(tight["state"]) == ["done", "failed"]
    refused = next(r for r in tight["runs"] if r.state == "failed")
    assert refused.budget_used == 0 and len(tight["world"]["payment"]) == 8


def test_a_lesson_that_builds_its_own_runs_waits_for_the_word_too(lab):
    """Else the app says "Press Play" while the work is under way. A chat is the exception: it has to listen."""
    for number, waits in ((13, False), (16, True), (17, True), (18, True), (19, True)):
        lesson = base.find(number)
        session_id, _ = base.start(lab.conn, lesson, variant=lesson.variants[0], pause_mode="paused")
        modes = {row[0] for row in lab.conn.execute("SELECT pause_mode FROM run WHERE session_id=?", (session_id,))}
        assert modes == ({"paused"} if waits else {"play"}), f"lesson {number}"
