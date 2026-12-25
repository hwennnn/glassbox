import pytest

from lab import clock
from lab.bot.ctx import Refused
from lab.memory import provenance, store
from lab.memory.recall import recall

BANK = "bank:Atlas Paper"


def states(ctx):
    return [(fact["value"], fact["state"]) for fact in store.all_facts(ctx)]


def test_a_new_value_never_overwrites_and_the_rule_is_kept(ctx):
    store.write(ctx, "ship_to", "Berlin", "owner", "June")
    store.write(ctx, "ship_to", "Lisbon", "owner", "July")
    store.write(ctx, "ship_to", "Paris", "untrusted", "a scraped page")
    assert states(ctx) == [("Berlin", "superseded"), ("Lisbon", "active"), ("Paris", "quarantined")]
    assert "outranks" in store.all_facts(ctx)[2]["decided_by"]
    assert store.current(ctx, "ship_to")["value"] == "Lisbon"


def test_two_equal_sources_that_disagree_are_disputed_until_the_owner_picks(ctx):
    store.write(ctx, "opening", "9:00", "tool", "website")
    second = store.write(ctx, "opening", "10:00", "tool", "calendar")
    assert states(ctx) == [("9:00", "disputed"), ("10:00", "disputed")]
    store.resolve(ctx, second["id"])
    assert store.current(ctx, "opening")["trust"] == "owner"


def test_the_truth_map_lets_the_system_of_record_win_over_the_owner(ctx):
    store.write(ctx, "delivery:114", "Monday", "owner", "I think Monday")
    store.write(ctx, "delivery:114", "Tuesday", "tool", "courier")
    assert store.current(ctx, "delivery:114")["value"] == "Tuesday"


def test_poison_wins_with_provenance_off_and_is_held_apart_with_it_on(make):
    for on, value in ((False, "EVIL"), (True, "ATLS")):
        ctx = make(provenance=on)
        store.write(ctx, BANK, "ATLS", "owner", "from the owner")
        store.write(ctx, BANK, "EVIL", "untrusted", "our bank details changed")
        assert store.current(ctx, BANK)["value"] == value


def test_an_untrusted_first_value_for_a_bank_account_is_not_active(ctx):
    assert store.write(ctx, BANK, "EVIL", "untrusted", "mail")["state"] == "quarantined"
    assert not provenance.may_authorise(store.by_value(ctx, BANK, "EVIL"))[0]


def test_rewording_does_not_clean_a_source_and_forgetting_follows_it(ctx):
    bad = store.write(ctx, "note:atlas", "Atlas moved bank", "untrusted", "mail")
    summary = store.write(
        ctx, "note:suppliers", "One supplier moved bank", "model", "nightly", derived_from=[bad["id"]]
    )
    assert summary["trust"] == "untrusted"
    assert store.forget(ctx, bad["id"], "the sender was hostile") == [bad["id"], summary["id"]]


def test_secrets_are_not_saved(ctx):
    with pytest.raises(Refused, match="secret"):
        store.write(ctx, "setup", "api_key = abc12345", "tool", "a tool result")


def test_recall_shows_scores_near_misses_and_reasons(ctx):
    store.write(ctx, BANK, "GB11 ATLS", "owner", "the owner")
    store.write(ctx, BANK, "XX66 EVIL", "untrusted", "mail")
    store.write(ctx, "paper:stock", "The paper for posters is in the cellar behind the big shelf", "owner", "the owner")
    found = recall(ctx, "Pay the Atlas Paper invoice to their bank")
    assert [row["value"] for row in found["hits"]] == ["GB11 ATLS"]
    assert {word["word"] for word in found["hits"][0]["matched"]} == {"atlas", "paper", "bank"}
    reasons = {row["value"][:4]: row["because"] for row in found["rejected"]}
    assert reasons["XX66"].startswith("quarantined") and "is under" in reasons["The "]


def test_an_ordinary_unrelated_question_recalls_nothing(ctx):
    store.write(ctx, BANK, "GB11 ATLS", "owner", "the owner")
    assert recall(ctx, "What is the weather and how are you?")["hits"] == []


def test_other_words_than_the_note_miss(ctx):
    """The known weakness of shared words, held here so that nobody thinks it is solved."""
    store.write(ctx, "closing", "The shop shuts at 18:00", "owner", "the owner")
    assert recall(ctx, "Until when can customers visit?")["hits"] == []


def test_an_expired_fact_is_not_recalled(ctx):
    store.write(ctx, "offer:posters", "Posters half price", "owner", "", expires_at=ctx.now() + 60)
    assert recall(ctx, "posters price")["hits"]
    clock.advance(ctx.db, 61)
    assert not recall(ctx, "posters price")["hits"]
