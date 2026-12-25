"""What may still leave the house: after a takeover, a kill switch or a cancel, and after a person said it landed.

Every claim about an effect is read from the world's own database.
"""

import subprocess
import time

import pytest

from lab import clock, faults, journal, settings
from lab.lessons import shop
from lab.lessons.base import Task
from lab.policy import approvals
from lab.state import fold

PAY = shop.pay_goal(301, "Dockside Paper", "120.00")


@pytest.fixture(autouse=True)
def switch_off_again(lab):
    yield
    settings.put(lab.conn, "stopped", "0")


def let_late_worker_run(lab, game):
    assert game.thaw()
    deadline = time.monotonic() + 10
    while not lab.seen(game, "lease.refused") and time.monotonic() < deadline:
        time.sleep(0.01)
    game.until_rest()


def until_frozen(lab, game):
    """Stop looking while the frozen worker still has its lease: nobody has taken over yet."""
    lab.supervisor.jump_after = 60
    game.until_rest(watch=lambda: bool(lab.seen(game, "fault.freeze")))
    lab.supervisor.jump_after = 0
    [pid] = [process.pid for run, process in lab.supervisor.workers.values() if run in game.run_ids]
    while "T" not in subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout:
        time.sleep(0.01)


def closed(lab, game):
    return [e for e in journal.read(lab.conn, game.run_ids[0]) if e.kind == "tool" and e.phase in journal.CLOSED]


# --- a person says it landed ---


def test_a_person_who_says_the_payment_landed_ends_it_like_the_bank_would(lab):
    normal = lab.begin(Task(PAY))
    normal.until_rest()
    game = lab.begin(Task(PAY, [shop.paid(301, 12000)]), faults=[("lost_reply", {"service": "bank"}, 3)])
    game.until_rest()
    assert [q["kind"] for q in game.open_questions()] == ["outcome"]
    [q] = game.open_questions()
    approvals.decide(lab.conn, q["id"], "landed", q["args_hash"])
    game.until_rest()
    assert len(game.world()["payment"]) == 1
    assert list(game.states().values()) == ["done"]
    paid, said = (next(e.payload["result"] for e in closed(lab, g) if e.tool == "bank_pay") for g in (normal, game))
    assert (said["text"], said["data"]["pins"]) == (paid["text"], paid["data"]["pins"])


@pytest.mark.parametrize(
    "service, goal, pin",
    [
        ("mail", 'Mail accounts@dockside.example that "We pay on Friday".', None),
        ("orders", 'Set order ORD-77 to "chased".', "order ORD-77"),
    ],
)
def test_every_tool_can_say_what_landed(lab, service, goal, pin):
    normal, game = lab.begin(Task(goal)), lab.begin(Task(goal))
    normal.until_rest()
    game.until_rest()
    from lab import runs
    from lab.closer import CLOSER
    from lab.tools.base import Context

    run = runs.get(lab.conn, game.run_ids[0])
    entry = next(e for e in closed(lab, game) if e.tool in ("mail_send", "order_set"))
    tool = next(t for t in CLOSER.tools if t.name == entry.tool)
    ctx = Context(lab.conn, runs.get_session(lab.conn, run.session_id), run, entry.step, entry.op_id)
    landed = tool.landed(ctx, entry.payload["args"])
    assert landed.text == entry.payload["result"]["text"]
    assert landed.data.get("pins") == entry.payload["result"]["data"].get("pins")
    assert pin is None or pin in landed.data["pins"]


# --- the late worker ---


def test_after_two_days_a_late_worker_does_not_pay_again(lab):
    """The bank forgets a key after a day, so here the key alone would not help."""
    game = lab.begin(Task(PAY), faults=[("after_intent", {"tool": "bank_pay", "do": "freeze"}, 1)])
    game.until_rest()
    assert len(game.world()["payment"]) == 1
    clock.advance(lab.conn, 2 * clock.DAY)
    let_late_worker_run(lab, game)
    assert len(game.world()["payment"]) == 1


def test_a_late_worker_leaves_one_line_and_touches_nothing_shared(lab):
    game = lab.begin(Task(PAY), faults=[("after_intent", {"tool": "bank_pay", "do": "freeze"}, 1)])
    game.until_rest()
    faults.add(lab.conn, game.session_id, "rate_limited", {"service": "bank", "action": "pay"}, 4)
    before = lab.conn.execute("SELECT max(seq) FROM event").fetchone()[0]
    now = clock.now(lab.conn)
    let_late_worker_run(lab, game)
    assert clock.now(lab.conn) == now, "it did not wait and move everybody's clock"
    assert not lab.conn.execute("SELECT 1 FROM breaker WHERE state != 'closed'").fetchall()
    its_words = lab.conn.execute(
        "SELECT type FROM event WHERE seq > ? AND actor != 'supervisor' AND actor != 'you'", (before,)
    ).fetchall()
    assert [row["type"] for row in its_words] == ["lease.refused"]


def test_a_late_worker_does_not_write_over_a_spilled_file(lab):
    from lab import volume

    world = {
        "suppliers": shop.SUPPLIERS,
        "documents": [{"id": "D-9", "title": "log", "body": shop.courier_log("all fine")}],
        "inbox": [{"id": "M1", "sender": "x@x.example", "subject": "log", "body": "See document D-9"}],
    }
    frozen = [("reply_not_saved", {"tool": "doc_read", "do": "freeze"}, 1)]
    game = lab.begin(Task("Close March."), world=world, faults=frozen)
    game.until_rest()
    [spilled] = [f["path"] for f in volume.listing(game.run_ids[0]) if f["path"].startswith("outputs/")]
    volume.write(game.run_ids[0], spilled, "written by the new owner")
    let_late_worker_run(lab, game)
    assert volume.read(game.run_ids[0], spilled) == "written by the new owner"


# --- the kill switch and cancel ---


def test_the_kill_switch_stops_a_payment_whose_intent_is_already_saved(lab):
    game = lab.begin(Task(PAY), faults=[("after_intent", {"tool": "bank_pay", "do": "freeze"}, 1)])
    until_frozen(lab, game)
    settings.put(lab.conn, "stopped", "1")
    game.thaw()
    game.until_rest()
    assert not game.world()["payment"]
    settings.put(lab.conn, "stopped", "0")
    game.until_rest()
    assert len(game.world()["payment"]) == 1, "nothing is lost: it goes on where it was"
    assert not game.open_questions()


def test_the_kill_switch_stops_the_next_try(lab):
    bank = {"service": "bank", "action": "pay"}
    # It freezes with the refusal of the first try in its hand, so the switch surely comes before the second.
    freeze = ("service_committed_no_reply", {**bank, "do": "freeze"}, 1)
    game = lab.begin(Task(PAY), faults=[("rate_limited", bank, 1), freeze])
    until_frozen(lab, game)
    settings.put(lab.conn, "stopped", "1")
    game.thaw()
    game.until_rest()
    assert lab.seen(game, "attempt") and not game.world()["payment"]
    settings.put(lab.conn, "stopped", "0")
    game.until_rest()
    assert len(game.world()["payment"]) == 1


def test_a_text_that_was_held_back_needs_no_person(lab):
    """The intent alone would mean "unknown", and a text cannot be looked up. But here we know: it never left."""
    goal = f'Text {shop.OWNER_PHONE} that "Closed on Monday".'
    game = lab.begin(Task(goal), faults=[("after_intent", {"tool": "text_send", "do": "freeze"}, 1)])
    until_frozen(lab, game)
    settings.put(lab.conn, "stopped", "1")
    game.thaw()
    game.until_rest()
    settings.put(lab.conn, "stopped", "0")
    game.until_rest()
    assert list(game.states().values()) == ["done"]
    assert len(game.world()["text"]) == 1


def test_a_cancel_stops_a_payment_whose_intent_is_already_saved(lab):
    game = lab.begin(Task(PAY), faults=[("after_intent", {"tool": "bank_pay", "do": "freeze"}, 1)])
    until_frozen(lab, game)
    lab.conn.execute("UPDATE run SET cancel_requested = 1 WHERE id = ?", (game.run_ids[0],))
    game.thaw()
    game.until_rest()
    assert list(game.states().values()) == ["cancelled"]
    assert not game.world()["payment"]
    assert [op["phase"] for op in fold(journal.read(lab.conn, game.run_ids[0])).ops.values()] == ["held"]


# --- the breaker, and what a person accepts ---


def test_a_call_that_works_does_not_open_the_breaker(lab):
    game = lab.begin(Task(PAY), faults=[("rate_limited", {"service": "bank", "action": "pay"}, 3)])
    game.until_rest()
    assert len(game.world()["payment"]) == 1 and not lab.seen(game, "breaker")


def test_only_a_plain_yes_ends_a_run_that_is_not_right(lab):
    never = [("says_ok_does_nothing", {"service": "mail", "action": "send"}, 99)]
    check = {"check": "mail", "to": "accounts@dockside.example", "times": 1}
    game = lab.begin(Task('Mail accounts@dockside.example that "We pay on Friday".', [check]), faults=never)
    for answer in ("Not acceptable. Do not finish until the mail is out.", "I do not accept that."):
        game.until_rest()
        [q] = game.open_questions()
        approvals.decide(lab.conn, q["id"], "answer", q["args_hash"], answer=answer)
    game.until_rest()
    assert list(game.states().values()) == ["needs_you"]
    [q] = game.open_questions()
    approvals.decide(lab.conn, q["id"], "answer", q["args_hash"], answer="accept as it is")
    game.until_rest()
    assert list(game.states().values()) == ["done"]
