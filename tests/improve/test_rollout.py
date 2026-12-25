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
