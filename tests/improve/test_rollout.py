import pytest

from lab import runs
from lab.bot.ctx import Refused
from lab.improve import rollout


def candidate(ctx, state="passed"):
    rollout.ensure_first(ctx)
    version = rollout.new_version(ctx, rollout.live(ctx), {"extra_rules": "Read it back."}, "cand1")
    ctx.db.execute(
        "INSERT INTO candidate (id, title, base, version, level, diff_json, predicts, state) "
        "VALUES ('cand1','Read back',?,?,'rule_text','[]','',?)",
        (rollout.live(ctx), version, state),
    )
    return version


def test_only_a_passed_change_reaches_real_runs(ctx):
    candidate(ctx, "not_enough_evidence")
    with pytest.raises(Refused, match="passed the gate"):
        rollout.canary(ctx, "cand1", 0.1)


def test_canary_gets_its_share_and_a_run_keeps_its_version(ctx):
    version = candidate(ctx)
    rollout.canary(ctx, "cand1", 0.2)
    got = [rollout.pick(ctx, f"r{n}") for n in range(1000)]
    assert 150 < got.count(version) < 250
    assert got == [rollout.pick(ctx, f"r{n}") for n in range(1000)]


def another(ctx, number, change=None, state="passed"):
    """A change made from what is live now, that passed."""
    base = rollout.live(ctx)
    version = rollout.new_version(ctx, base, change or {"extra_rules": f"Rule {number}."}, f"cand{number}")
    ctx.db.execute(
        "INSERT INTO candidate (id, title, base, version, level, diff_json, predicts, state) "
        "VALUES (?,'x',?,?,'rule_text','[]','',?)", (f"cand{number}", base, version, state),
    )  # fmt: skip
    return version


def states(ctx):
    return {row["version"]: row["state"] for row in ctx.rows("SELECT version, state FROM config")}


def test_back_from_a_canary_keeps_what_is_live(ctx):
    a = candidate(ctx)
    rollout.canary(ctx, "cand1", 0.5)
    rollout.go_live(ctx, "cand1")
    b = another(ctx, 2)
    rollout.canary(ctx, "cand2", 0.5)
    assert rollout.roll_back(ctx, "B looks bad") == a == rollout.live(ctx)
    assert states(ctx) == {"v1": "retired", a: "live", b: "retired"}


def test_back_from_live_goes_to_the_version_that_was_live_before(ctx):
    a = candidate(ctx)
    rollout.canary(ctx, "cand1", 0.5)
    rollout.go_live(ctx, "cand1")
    b = another(ctx, 2)
    rollout.canary(ctx, "cand2", 0.5)
    rollout.go_live(ctx, "cand2")
    assert [row["state"] for row in ctx.rows("SELECT state FROM candidate ORDER BY id")] == ["replaced", "live"]
    assert rollout.roll_back(ctx, "B looks bad") == a
    assert states(ctx) == {"v1": "retired", a: "live", b: "retired"}
    assert rollout.roll_back(ctx, "A too") == "v1" and states(ctx)[a] == "retired"


def test_a_change_from_an_older_version_may_not_take_the_live_one_away(ctx):
    candidate(ctx)
    old = another(ctx, 2)  # also made from v1
    rollout.canary(ctx, "cand1", 0.5)
    rollout.go_live(ctx, "cand1")
    with pytest.raises(Refused, match="judge it again"):
        rollout.canary(ctx, "cand2", 0.5)
    assert [one["effect"] for one in rollout.differences(ctx, rollout.live(ctx), old)] == ["weaker", "rule"]


@pytest.mark.parametrize(
    ("change", "effects"),
    [
        ({"extra_rules": "x", "ask_over": 10**9}, ["weaker", "rule"]),
        ({"deny_over": None}, ["weaker"]),
        ({"idle_limit": 99}, ["weaker"]),
        ({"ask_over": 100}, ["not tried"]),  # stricter, but no case tries it
        ({"compact_at": 0.5}, ["not tried"]),
        ({}, []),
    ],
)
def test_every_difference_is_seen(ctx, change, effects):
    rollout.ensure_first(ctx)
    version = rollout.new_version(ctx, "v1", change, "cand1")
    assert sorted(one["effect"] for one in rollout.differences(ctx, "v1", version)) == sorted(effects)


def test_live_and_back(ctx):
    version = candidate(ctx)
    rollout.canary(ctx, "cand1", 0.2)
    rollout.go_live(ctx, "cand1")
    assert rollout.live(ctx) == version
    old_run = runs.create(ctx.db, ctx.session_id, "x", config_version=version)
    assert rollout.roll_back(ctx, "refunds went wrong") == "v1"
    assert rollout.live(ctx) == "v1" and rollout.pick(ctx, "anything") == "v1"
    assert runs.get(ctx.db, old_run.id).config_version == version  # a run ends on the version it began with
    assert rollout.body(ctx, "v1") == {}


def test_a_change_cannot_touch_the_judge(ctx):
    rollout.ensure_first(ctx)
    with pytest.raises(Refused, match="may not touch evaluator"):
        rollout.new_version(ctx, "v1", {"evaluator": "always yes"}, "cand1")


def test_a_frozen_case_cannot_be_edited(ctx):
    ctx.db.execute(
        "INSERT INTO eval_case (id, title, input_ref, expect_json, split, frozen_at) VALUES ('c','c','x','{}','tune',0)"
    )
    with pytest.raises(Exception, match="frozen"):
        ctx.db.execute("UPDATE eval_case SET expect_json='{\"always\": true}'")
