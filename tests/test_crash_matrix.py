"""Every named fault point, against every service. A crash is a real SIGKILL (or SIGSTOP).

Each cell names its right ending, and every claim about an effect is read from the world's own database:

- once: it happened once, without anyone's help.
- asked: nobody can know, so the run stopped and asked a person, and did not guess.
"""

import pytest

from lab import faults, runs
from lab.lessons import shop
from lab.lessons.base import Task
from lab.policy import approvals

# service -> tool, goal, the table of the world where the effect shows, and the service's own action
SERVICES = {
    "bank": ("bank_pay", shop.pay_goal(301, "Dockside Paper", "120.00"), "payment", "pay"),
    "mail": ("mail_send", 'Mail accounts@dockside.example that "We pay on Friday".', "outbox", "send"),
    "texts": ("text_send", f'Text {shop.OWNER_PHONE} that "Closed on Monday".', "text", "send"),
    "orders": ("order_set", 'Set order ORD-77 to "chased".', "orders", "set"),
}

# The four moments at which only the service knows.
IN_THE_DARK = ("after_intent", "after_last_look", "service_committed_no_reply", "reply_not_saved")


# Every point where a worker dies. And the worst place to freeze: the intent is saved, the lease runs out, somebody
# else does the work, and then the first worker wakes up with the request in its hand.
CELLS = [(point, "kill") for point in faults.CRASH_POINTS if point != "after_claim_pause"]
CELLS += [("after_claim_pause", "freeze"), ("after_intent", "freeze")]


def right_ending(point: str, service: str) -> str:
    return "asked" if service == "texts" and point in IN_THE_DARK else "once"


def effects(world: dict, table: str) -> int:
    if table == "orders":  # each change of an order adds one to its version, which starts at 3
        return next(o["version"] for o in world["orders"] if o["id"] == "ORD-77") - 3
    return len(world[table])


@pytest.mark.parametrize("service", SERVICES)
@pytest.mark.parametrize("point, how", CELLS)
def test_cell(lab, point, how, service):
    tool, goal, table, action = SERVICES[service]
    match = {"tool": tool, "do": how}
    if point in ("after_last_look", "service_committed_no_reply"):
        match = {"service": service, "action": action, "do": how}
    if point in ("after_claim_pause", "mid_compaction", "before_checkpoint"):
        match = {"do": how}
    # The order needs one step more: it is read first.
    forced = {"compact_at_step": 3 if service == "orders" else 2, "keep_steps": 0}
    game = lab.begin(Task(goal), faults=[(point, match, 1)], **forced)
    game.until_rest()

    died = lab.seen(game, f"fault.{how}")
    assert len(died) == 1, "the fault must really have fired"
    run = runs.get(lab.conn, game.run_ids[0])
    assert run.lease_gen >= 2, "a second worker took over"

    if right_ending(point, service) == "asked":
        assert run.state == "needs_you"
        [question] = game.open_questions()
        assert question["kind"] == "outcome"
        # What the person will find out: it went, unless the worker died before sending.
        assert effects(game.world(), table) == (0 if point in ("after_intent", "after_last_look") else 1)
        assert game.decide_all()  # the person tells the truth
        game.until_rest()

    assert game.states() == {run.id: "done"}
    assert effects(game.world(), table) == 1
    # A frozen worker comes back at the end and must not change that.
    if game.thaw():
        game.until_rest()
        assert effects(game.world(), table) == 1
        assert len(lab.seen(game, "lease.refused")) == 1


@pytest.mark.parametrize("service", SERVICES)
def test_the_gap_that_no_check_of_ours_can_close(lab, service):
    """Frozen between the last look and the sending. Now only the receiver can help: the bank with its key and the
    order with its version do. Mail and texts have neither, and go out twice."""
    tool, goal, table, action = SERVICES[service]
    frozen = [("after_last_look", {"service": service, "action": action, "do": "freeze"}, 1)]
    game = lab.begin(Task(goal), faults=frozen)
    game.until_rest()
    if game.decide_all():
        game.until_rest()
    assert effects(game.world(), table) == 1
    assert game.thaw()
    game.until_rest()
    assert effects(game.world(), table) == (2 if service in ("mail", "texts") else 1)


def test_a_person_who_says_it_did_not_arrive_gets_it_sent_once(lab):
    tool, goal, table, _ = SERVICES["texts"]
    game = lab.begin(Task(goal), faults=[("after_intent", {"tool": tool}, 1)])
    game.until_rest()
    [q] = game.open_questions()
    approvals.decide(lab.conn, q["id"], "not_landed", q["args_hash"])
    game.until_rest()
    assert effects(game.world(), table) == 1
    assert list(game.states().values()) == ["done"]


@pytest.mark.parametrize("service", SERVICES)
def test_without_the_journal_a_crash_repeats_what_has_no_key(lab, service):
    """The failure must be real. The bank and the orders are saved by the key and by the version."""
    tool, goal, table, action = SERVICES[service]
    fault = ("service_committed_no_reply", {"service": service, "action": action}, 1)
    game = lab.begin(Task(goal), off=("journal",), faults=[fault])
    game.until_rest()
    assert effects(game.world(), table) == (2 if service in ("mail", "texts") else 1)


def test_without_keys_the_bank_pays_twice(lab):
    tool, goal, table, action = SERVICES["bank"]
    fault = ("service_committed_no_reply", {"service": "bank", "action": action}, 1)
    game = lab.begin(Task(goal), off=("idempotency_keys",), faults=[fault])
    game.until_rest()
    assert effects(game.world(), table) == 2


@pytest.mark.parametrize("service", SERVICES)
def test_three_crashes_in_one_step(lab, service):
    """A worker may die again while it repairs what the last one left."""
    tool, goal, table, action = SERVICES[service]
    chain = [
        ("after_intent", {"tool": tool}, 1),
        ("service_committed_no_reply", {"service": service, "action": action}, 1),
        ("before_checkpoint", {}, 1),
    ]
    game = lab.begin(Task(goal), faults=chain)
    game.until_rest()
    while game.decide_all():
        game.until_rest()
    assert effects(game.world(), table) == 1
    assert list(game.states().values()) == ["done"]
