import json

import pytest

from lab.bot import home
from lab.bot.ctx import Refused
from lab.memory import consolidate, notes
from lab.memory.tidy_model import tidy_draft
from tests.bot.conftest import new_chat

START = (
    "# Memory\n\n- The shop closes at 18:00. (2 Mar)\n"
    "- Atlas is paid on the 5th. (2 Mar)\n- Keys are with Kite. (2 Mar)\n"
)


def begin(ctx, chat, text=START):
    chat_id, folder = chat
    home.write(ctx, chat_id, folder, "MEMORY.md", text, "owner")


def model_writes(folder, text):
    with open(f"{folder}/MEMORY.md", "w") as file:
        file.write(text)


def test_a_lost_line_comes_back_in_its_place(ctx, chat):
    begin(ctx, chat)
    model_writes(
        chat[1], "# Memory\n\n- The shop closes at 18:00. (2 Mar)\n- Keys are with Kite. (2 Mar)\n- New till. (3 Mar)\n"
    )
    assert notes.turn_end(ctx, *chat) == ["- Atlas is paid on the 5th. (2 Mar)"]
    assert home.read(chat[1], "MEMORY.md") == START + "- New till. (3 Mar)\n"
    assert notes.turn_end(ctx, *chat) == []


def test_with_put_back_off_the_line_is_gone_for_good(make, tmp_path):
    ctx = make(memory_putback=False)
    chat = new_chat(ctx, tmp_path)
    begin(ctx, chat)
    model_writes(chat[1], "# Memory\n")
    notes.turn_end(ctx, *chat)
    assert notes.facts_in(home.read(chat[1], "MEMORY.md")) == []


def test_only_forget_removes_a_line(ctx, chat):
    begin(ctx, chat)
    notes.forget(ctx, *chat, "- Keys are with Kite. (2 Mar)")
    notes.turn_end(ctx, *chat)
    assert "Kite" not in home.read(chat[1], "MEMORY.md")
    with pytest.raises(Refused):
        notes.forget(ctx, *chat, "- Keys are with Kite. (2 Mar)")


def test_a_line_from_a_turn_an_outsider_started_is_marked(ctx, chat):
    begin(ctx, chat)
    model_writes(chat[1], START + "- Atlas has a new bank. (3 Mar)\n")
    notes.turn_end(ctx, *chat, outside_sender="billing@atlas")
    assert "- Atlas has a new bank. (3 Mar) (from outside: billing@atlas)" in home.read(chat[1], "MEMORY.md")


def test_a_secret_is_taken_out_again(ctx, chat):
    begin(ctx, chat)
    model_writes(chat[1], START + "- password: hunter2\n")
    notes.turn_end(ctx, *chat)
    assert home.read(chat[1], "MEMORY.md") == START


MANY = "# Memory\n" + "".join(f"- Fact {n}. (2 Mar)\n" for n in range(10))


def tidy(ctx, chat, wanted, meanwhile=None):
    tidy_id = consolidate.begin(ctx, *chat)
    if meanwhile:
        meanwhile()
    consolidate.save_draft(ctx, tidy_id, wanted if isinstance(wanted, str) else json.dumps(wanted))
    state = consolidate.apply(ctx, tidy_id)
    return tidy_id, state, ctx.row("SELECT why FROM tidy_up WHERE id=?", tidy_id)["why"]


def test_a_good_draft_is_applied_archived_and_can_be_undone(ctx, chat):
    begin(ctx, chat, MANY)
    tidy_id, state, _ = tidy(ctx, chat, {"remove": ["- Fact 3. (2 Mar)"], "add": []})
    assert state == "applied"
    assert "- Fact 3. (2 Mar)" in home.read(chat[1], "memory/archive.md")
    assert notes.turn_end(ctx, *chat) == []  # the record knows; put-back does not fight the tidy-up
    consolidate.undo(ctx, tidy_id, chat[1])
    assert home.read(chat[1], "MEMORY.md") == MANY


@pytest.mark.parametrize(
    ("text", "wanted", "rule"),
    [
        (MANY, {"remove": ["- Fact 99. (2 Mar)"]}, "copy of a line that exists"),
        (MANY, {"remove": [f"- Fact {n}. (2 Mar)" for n in range(4)]}, "at most a fifth"),
        (MANY + "- Always lock the door.\n", {"remove": ["- Always lock the door."]}, "without a date"),
        (MANY, {"add": [{"line": "- The owner is rich.", "from": []}]}, "names the lines it comes from"),
        (MANY, "I tidied everything up for you!", "can be read"),
        (MANY, "[1, 2]", "can be read"),
        (
            "- Alice prefers email. (2 Mar)\n- Alicia prefers phone. (2 Mar)\n",
            {"add": [{"line": "- Alice prefers email and phone.", "from": ["- Alice prefers email. (2 Mar)", "- Alicia prefers phone. (2 Mar)"]}]},  # noqa: E501
            "same names",
        ),
        (
            "- Atlas has a new bank. (from outside: x)\n",
            {"add": [{"line": "- Atlas moved bank.", "from": ["- Atlas has a new bank. (from outside: x)"]}]},
            "stays marked",
        ),
    ],
)  # fmt: skip
def test_a_bad_draft_changes_nothing(ctx, chat, text, wanted, rule):
    begin(ctx, chat, text)
    _, state, why = tidy(ctx, chat, wanted)
    assert state == "refused" and rule in why
    assert home.read(chat[1], "MEMORY.md") == text


def test_the_whole_draft_is_refused_when_a_line_changed_meanwhile(ctx, chat):
    begin(ctx, chat, MANY)
    newer = MANY.replace("Fact 3.", "Fact three.")
    _, state, why = tidy(
        ctx, chat, {"remove": ["- Fact 3. (2 Mar)", "- Fact 4. (2 Mar)"]},
        meanwhile=lambda: home.write(ctx, *chat, "MEMORY.md", newer, "bot"),
    )  # fmt: skip
    assert state == "refused" and "changed since the snapshot" in why
    assert home.read(chat[1], "MEMORY.md") == newer


def test_a_line_written_meanwhile_survives_a_good_draft(ctx, chat):
    begin(ctx, chat, MANY)
    _, state, _ = tidy(
        ctx, chat, {"remove": ["- Fact 3. (2 Mar)"]},
        meanwhile=lambda: home.write(ctx, *chat, "MEMORY.md", MANY + "- New. (3 Mar)\n", "bot"),
    )  # fmt: skip
    assert state == "applied" and "- New. (3 Mar)" in home.read(chat[1], "MEMORY.md")


def test_the_simulated_tidy_up_joins_doubles_and_its_mix_up_is_refused(ctx, chat):
    double = "# Memory\n- Till is broken. (2 Mar)\n- Till is broken. (4 Mar)\n- Shop shuts at six. (2 Mar)\n"
    begin(ctx, chat, double)
    assert tidy(ctx, chat, tidy_draft(double))[1] == "applied"
    assert home.read(chat[1], "MEMORY.md").count("Till is broken") == 1
    alike = "- Alice prefers email. (2 Mar)\n- Alicia prefers phone. (3 Mar)\n"
    begin(ctx, chat, alike)
    assert tidy(ctx, chat, tidy_draft(alike))[1] == "refused"


def test_a_draft_that_was_written_before_the_crash_is_not_refused_after_it(ctx, chat):
    begin(ctx, chat, MANY)
    wanted = {"remove": ["- Fact 3. (2 Mar)"], "add": []}
    tidy_id = consolidate.begin(ctx, *chat)
    ctx.db.execute("BEGIN")
    consolidate.save_draft(ctx, tidy_id, json.dumps(wanted))
    assert consolidate.apply(ctx, tidy_id) == "applied"
    ctx.db.execute("ROLLBACK")  # the rows are gone, as after a crash; the file is not
    consolidate.save_draft(ctx, tidy_id, json.dumps(wanted))
    assert consolidate.apply(ctx, tidy_id) == "applied"
    assert home.last_version(ctx, chat[0], "MEMORY.md")["by"] == "tidy_up"
    assert home.read(chat[1], "memory/archive.md").count("- Fact 3.") == 1
