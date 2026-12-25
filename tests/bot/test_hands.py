"""What a digest is worth, and what becomes of a slice that nobody read. Without processes."""

import pytest

from lab import runs
from lab.hands import check, team


def helper_that_read(ctx, monkeypatch, texts):
    monkeypatch.setattr(check, "_what_it_read", lambda conn, run_id: texts)


@pytest.mark.parametrize(
    ("line", "good", "refused"),
    [
        ("D-01 | 8 April | D-01 | unless we write by 8 April", 1, 0),
        ("D-01 | 9 April | D-01 | unless we write by 9 April", 0, 1),  # words that are not there
        ("D-01 | 9 April | D-01 | unless we write by 8 April", 0, 1),  # a day that its own words do not say
        ("D-02 | 8 April | D-02 | unless we write by 8 April", 0, 1),  # a document it never opened
        ("I read all of them and they are fine.", 0, 1),
    ],
)
def test_a_line_must_rest_on_words_that_were_read(ctx, monkeypatch, line, good, refused):
    helper_that_read(ctx, monkeypatch, {"D-01": {"ev1": "It renews unless we write by 8 April."}})
    seen = check.digest(ctx.db, "r1", ["D-01"], [line])
    assert (len(seen.good), len(seen.refused)) == (good, refused)
    assert not good or seen.good[0].endswith("| ev1")


def test_a_contract_that_nobody_mentions_is_named(ctx, monkeypatch):
    helper_that_read(ctx, monkeypatch, {"D-01": {"ev1": "unless we write by 8 April"}})
    seen = check.digest(ctx.db, "r1", ["D-01", "D-02"], ["D-01 | 8 April | D-01 | unless we write by 8 April"])
    assert seen.missing == ["D-02"]


def test_a_slice_that_fails_twice_is_named_and_the_lead_wakes(ctx):
    lead = runs.create(ctx.db, ctx.session_id, "Read", agent="lead", state="parked").id
    team.start(ctx, lead, ["D-01, D-02"])
    purses = []
    for _ in range(team.TRIES):
        helper = ctx.row("SELECT * FROM run WHERE agent='reader' ORDER BY rowid DESC")
        purses.append(helper["budget_limit"])
        ctx.db.execute("UPDATE run SET state='failed' WHERE id=?", (helper["id"],))
        team.tick(ctx.db)
    assert purses[1] == 2 * purses[0]
    assert len(ctx.rows("SELECT * FROM run WHERE agent='reader'")) == team.TRIES  # and not for ever
    note = ctx.row("SELECT text FROM inbound WHERE run_id=?", lead)["text"]
    assert "NOT READ D-01" in note and "NOT READ D-02" in note
    assert runs.get(ctx.db, lead).state == "ready"


def test_too_many_helpers_are_refused(ctx):
    lead = runs.create(ctx.db, ctx.session_id, "Read", agent="lead").id
    with pytest.raises(ValueError):
        team.start(ctx, lead, ["D-01"] * (team.MOST + 1))
