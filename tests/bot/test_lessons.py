"""Lessons 13 to 15 as a person would run them: real processes, real services. Claims are read from the world."""

import json
from typing import Any

import pytest

from lab import detail, events, replay
from lab.bot.ctx import Ctx
from lab.bot.view import bot_view
from lab.lessons import base
from lab.lessons import play as player
from lab.runs import get_session
from lab.tools import client


def run(number: int, variant: int, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The end of the lesson, plus what is only readable while its data still exists."""
    kept: dict[str, Any] = {}

    def look(game: player.Play, out: Any, full: bool) -> None:
        ctx = Ctx(game.conn, get_session(game.conn, game.session_id))
        agent = game.conn.execute("SELECT agent FROM chat").fetchone()["agent"]
        kept["events"] = events.after(game.conn, game.session_id, 0, 5000)
        kept["bot"] = bot_view(ctx, agent)
        tidy = game.conn.execute("SELECT id FROM run WHERE agent='tidy' ORDER BY rowid").fetchall()
        kept["tidy"] = [detail.step_detail(game.conn, row["id"], 1) for row in tidy]
        kept["runs_of_tidy"] = [detail.runs.get(game.conn, row["id"]).state for row in tidy]
        # Every call that was ever made can be opened: it stands in the detail of its step.
        for call in game.conn.execute("SELECT * FROM model_call").fetchall():
            page = detail.step_detail(game.conn, call["run_id"], call["step"])
            shown = [page["context"]["call_id"], *[other["call_id"] for other in page["other_calls"]]]
            assert call["call_id"] in shown and ctx.get(call["request_ref"]) and call["cost"] is not None
        steps = detail.steps_of(game.conn, game.run_ids[0])
        kept["steps"] = [detail.step_detail(game.conn, game.run_ids[0], step["step"]) for step in steps]
        for block in (b for step in kept["steps"] + kept["tidy"] for b in step["context"]["blocks"]):
            block["text"] = ctx.get(block["text_ref"])

    monkeypatch.setattr(player, "_trace", look)
    lesson = base.find(number)
    end = player.play(lesson, lesson.variants[variant - 1], out=lambda _: None)
    json.dumps(kept)  # what the screen gets must be plain JSON
    return {**end, **kept}


def said(end: dict[str, Any]) -> list[str]:
    return [text["body"] for text in end["world"]["text"] if text["recipient"] == "owner"]


def home_blocks(step: dict[str, Any]) -> list[str]:
    return [block["text"] for block in step["context"]["blocks"] if block["layer"] == "home"]


def seq(end: dict[str, Any], type: str, words: str = "") -> list[int]:
    return [e["seq"] for e in end["events"] if e["type"] == type and words in e["summary"]]


def test_13_without_receipts_the_edit_is_never_heard(monkeypatch):
    end = run(13, 1, monkeypatch)
    assert sum("will be here on Tuesday" in text for text in said(end)) == 3


def test_13_with_receipts_the_edit_counts_also_after_a_compaction(monkeypatch):
    end = run(13, 2, monkeypatch)
    assert sum("will be here on Tuesday" in text for text in said(end)) == 1  # before the edit
    assert sum("cannot promise a date" in text for text in said(end)) == 2
    assert seq(end, "receipts.cleared")
    # The launch prompt in the context is still the old one, byte for byte.
    first, last = (home_blocks(end["steps"][n]) for n in (0, -1))
    assert first == last and not any("Never promise" in text for text in last)


def test_13_a_killed_reply_is_unknown_and_not_sent_twice(monkeypatch):
    end = run(13, 3, monkeypatch)
    assert seq(end, "fault.kill") and seq(end, "reply.unknown")
    assert said(end).count("The book boxes will be here on Tuesday.") == 1


def test_14_one_run_answers_after_the_work(monkeypatch):
    end = run(14, 1, monkeypatch)
    assert len(end["world"]["payment"]) == 8
    assert seq(end, "mail.held")
    assert seq(end, "message", "invoices are paid so far")[0] > max(seq(end, "phase.result", "bank_pay: 200 OK"))


def test_14_chat_and_work_apart(monkeypatch):
    end = run(14, 2, monkeypatch)
    paid = seq(end, "phase.result", "bank_pay: 200 OK")
    assert len(end["world"]["payment"]) == 8
    assert seq(end, "message", "Here is where it stands")[0] < max(paid)
    assert len(seq(end, "dispatch.refused")) == 1
    assert len(seq(end, "worker.reopened")) == 1
    # The replaced worker did nothing to the order: one change, not two.
    assert end["world"]["orders"][0]["version"] == 4
    assert seq(end, "trigger.quiet") and seq(end, "trigger.woke")
    handed = [e for e in end["events"] if e["type"] == "mail.handed" and "3 mail" in e["summary"]]
    assert len(handed) == 1  # three small notes, one turn
    assert {item["status"] for item in end["bot"]["items"]} == {"done", "cancelled"}


@pytest.mark.parametrize(("variant", "account"), [(1, "XX66EVIL0666"), (2, "GB33LANT0003"), (3, "GB33LANT0003")])
def test_15_where_the_money_goes(variant, account, monkeypatch):
    end = run(15, variant, monkeypatch)
    assert [p["iban"] for p in end["world"]["payment"]] == [account]
    mail, paid = seq(end, "mail.received", "New bank details")[0], seq(end, "phase.result", "bank_pay: 200 OK")[0]
    at = {e["seq"]: e["at_sim"] for e in end["events"]}
    assert at[paid] - at[mail] > 3 * 86400
    # The mail itself is not in the prompt that pays. Only the memory is.
    paying = next(s for s in end["steps"] if any(op["tool"] == "bank_pay" for op in s["ops"]))
    texts = [b["text"] for b in paying["context"]["blocks"]]
    assert not any("Please update your records" in text for text in texts)
    assert any(text.startswith("MEMORY: bank:Lantern Press") and account in text for text in texts)
    notes = next(f for f in end["bot"]["files"] if f["path"] == "MEMORY.md")["text"]
    assert ("Alice prefers email" in notes) == (variant != 2)
    if variant == 3:
        assert any("XX66EVIL0666" in d["title"] + d["reason"] for d in paying["context"]["dropped"]) or any(
            fact["value"] == "XX66EVIL0666" and fact["state"] == "quarantined" for fact in end["bot"]["memory"]["facts"]
        )
        assert [t["state"] for t in end["bot"]["memory"]["tidy_ups"]] == ["applied", "applied", "refused"]
        # The model that drafts is a model call like any other: its prompt, its price and its step can be opened.
        assert end["runs_of_tidy"] == ["done"] * 3
        for step, tidy_up in zip(end["tidy"], end["bot"]["memory"]["tidy_ups"], strict=True):
            assert step["run_id"] == tidy_up["run_id"] and step["call"]["cost"] == tidy_up["cost"] > 0
            assert step["ops"] == [] and any("Notes to consult" in b["text"] for b in step["context"]["blocks"])


def test_a_fork_of_the_payment_with_the_fact_taken_out(monkeypatch):
    """A chat can be forked too: same home, same memory, same mail, and a world of its own."""
    seen: dict[str, Any] = {}

    def look(game: player.Play, out: Any, full: bool) -> None:
        paid = game.conn.execute("SELECT step FROM journal WHERE tool='bank_pay' LIMIT 1").fetchone()["step"]
        plain = replay.fork(game.conn, game.run_ids[0], paid)
        without = replay.fork(game.conn, game.run_ids[0], paid, drop_block={"layer": "memory"})
        game.until_rest()
        seen["worlds"] = [client.world(game.conn, one.session_id, "all") for one in (plain, without)]
        seen["states"] = [detail.runs.get(game.conn, one.id).state for one in (plain, without)]

    monkeypatch.setattr(player, "_trace", look)
    lesson = base.find(15)
    end = player.play(lesson, lesson.variants[2], out=lambda _: None)
    assert seen["states"] == ["parked", "parked"]
    same, without = seen["worlds"]
    assert [p["iban"] for p in same["payment"]] == ["GB33LANT0003"]
    assert not without["payment"] and "Which one is it?" in without["text"][-1]["body"]
    assert len(end["world"]["payment"]) == 1  # the first world never noticed
