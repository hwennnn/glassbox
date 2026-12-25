"""What a digest is worth, and what becomes of a slice that nobody read. Without processes."""

import pytest

from lab import runs
from lab.hands import agent, check, team
from lab.lessons import base, play
from lab.lessons.base import start
from lab.policy import approvals
from lab.tools.base import Context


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


LETTER = "This letter changes contract D-06 with Lark. It now renews for a year unless we write by 12 April."
READ = {
    "D-01": {"ev1": "This contract renews for a year unless we write by 30 June.\nBoxes come by 2 May."},
    "D-02": {"ev2": "This contract renews for a year unless we write by 22 April."},
    "D-18": {"ev3": LETTER},
}


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("D-02 | 30 June | D-01 | unless we write by 30 June", "D-01 is not its paper"),
        ("D-15 | 30 June | D-01 | unless we write by 30 June", "D-01 is not its paper"),
        ("D-15 | 30 June | D-15 | unless we write by 30 June", "never read D-15"),
        ("D-01 | 0 June | D-01 | unless we write by 30 June", "do not say"),
        ("D-01 | 0 June | D-01 | 0 June.", "do not say"),
        ("D-02 | 2 April | D-02 | unless we write by 22 April", "do not say"),
        ("D-02 | 2 April | D-02 | 2 April.", "do not say"),
        ("D-01 | y | D-01 | by", "do not say"),
        ("D-01 | 30 June | D-01 | 30 June", "do not say"),  # a day, and nothing about what it is for
        ("D-01 | 2 May | D-01 | Boxes come by 2 May", "do not say"),
        ("D-18 | 12 April | D-18 | unless we write by 12 April", "D-18 changes D-06"),
        ("D-07 | 12 April | D-18 | unless we write by 12 April", "D-18 changes D-06"),
    ],
)
def test_a_line_is_held_against_the_paper_it_names_on_whole_values(ctx, monkeypatch, line, why):
    helper_that_read(ctx, monkeypatch, READ)
    seen = check.digest(ctx.db, "r1", ["D-01", "D-02", "D-18"], [line])
    assert not seen.good and why in seen.refused[0]


def test_a_refused_line_hides_no_gap(ctx, monkeypatch):
    helper_that_read(ctx, monkeypatch, READ)
    seen = check.digest(ctx.db, "r1", ["D-01", "D-02"], ["D-15 | 30 June | D-01 | unless we write by 30 June"])
    assert seen.missing == ["D-01", "D-02"]


def test_a_letter_speaks_for_the_contract_that_it_changes(ctx, monkeypatch):
    helper_that_read(ctx, monkeypatch, READ)
    seen = check.digest(ctx.db, "r1", ["D-18"], ["D-06 | 12 April | D-18 | unless we write by 12 April"])
    assert (len(seen.good), seen.refused, seen.missing) == (1, [], [])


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


def test_a_lead_cannot_finish_while_its_helpers_read(ctx):
    lead = runs.create(ctx.db, ctx.session_id, "Read", agent="lead").id
    context = Context(ctx.db, ctx.session, runs.get(ctx.db, lead), step=1, op_id=f"{lead}:1:0")
    agent.helpers_start(context, {"slices": ["D-01, D-02"]})
    with pytest.raises(ValueError, match="still read"):
        agent.finish(context, {"report": "All is read."})
    with pytest.raises(ValueError, match="already"):
        agent.helpers_start(context, {"slices": ["D-01, D-02"]})
    assert agent.helpers_wait(context, {"say": "They read."}).then == "park"


def test_a_question_to_the_lead_does_not_end_the_reading(lab):
    """Real workers. You ask while the helpers read, and one of them runs out of money."""
    lesson = base.find(18)
    session, ids = start(lab.conn, lesson, variant=lesson.variants[3])
    game = play.Play(lab.supervisor, lesson, session, ids)
    asleep = "SELECT 1 FROM run WHERE id=? AND state='parked'"
    game.until_rest(40, watch=lambda: lab.conn.execute(asleep, (ids[0],)).fetchone())
    with approvals.tx(lab.conn):  # what POST /api/messages does
        approvals.tell(lab.conn, ids[0], "owner", "OWNER: How is it going?", "owner")
        lab.conn.execute("UPDATE wait SET state='done' WHERE run_id=?", (ids[0],))
        runs.change(lab.conn, runs.get(lab.conn, ids[0]), state="ready", wake_at=None, wait_reason=None)
    game.until_rest(60)
    said = lab.conn.execute("SELECT summary FROM event WHERE type='lead.said'").fetchall()
    assert len(said) == 1 and "helpers still read" in said[0]["summary"]
    rows = [row for row in game.world()["orders"] if row["id"] == "ORD-90"]
    assert rows[0]["status"] == "write in April: D-03, D-06, D-09, D-13, D-15, D-22"
    assert runs.get(lab.conn, ids[0]).state == "done"
