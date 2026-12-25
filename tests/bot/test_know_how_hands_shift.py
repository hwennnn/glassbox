"""Lessons 17 to 19 as a person would run them: real processes, real services. Claims are read from the world."""

import json
from dataclasses import replace
from functools import cache
from typing import Any

import pytest

from lab import blobs, detail, events
from lab.lessons import base, lesson_18, lesson_19
from lab.lessons import play as player


def play(number: int, variant: int, **changes: Any) -> dict[str, Any]:
    """The end of the lesson, plus what is only readable while its data still exists."""
    kept: dict[str, Any] = {}

    def look(game: player.Play, out: Any, full: bool) -> None:
        def rows(table: str) -> list[dict[str, Any]]:
            return [dict(row) for row in game.conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]

        kept["events"] = events.after(game.conn, game.session_id, 0, 10_000)
        kept.update({name: rows(name) for name in ("skill", "digest", "job", "job_item", "job_note", "dispatch")})
        kept["steps"], kept["run_ids"] = {}, [row["id"] for row in rows("run")]
        for run_id in kept["run_ids"]:
            kept["steps"][run_id] = [
                detail.step_detail(game.conn, run_id, step["step"]) for step in detail.steps_of(game.conn, run_id)
            ]
            for step in kept["steps"][run_id]:
                for block in (step["context"] or {"blocks": []})["blocks"]:
                    block["text"] = blobs.get_text(game.conn, block["text_ref"])
        kept["calls"] = rows("model_call")

    lesson = base.find(number)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(player, "_trace", look)
        end = player.play(lesson, replace(lesson.variants[variant - 1], **changes), out=lambda _: None)
    json.dumps(kept)  # what the screen gets must be plain JSON
    return {**end, **kept, "orders": {row["id"]: row for row in end["world"]["orders"]}}


@cache
def run(number: int, variant: int) -> dict[str, Any]:
    return play(number, variant)


def said(end: dict[str, Any], type: str) -> list[str]:
    return [e["summary"] for e in end["events"] if e["type"] == type]


def status(end: dict[str, Any], order: str) -> str:
    return end["orders"][order]["status"]


def texts(step: dict[str, Any]) -> list[str]:
    return [block["text"] for block in step["context"]["blocks"]]


@pytest.mark.parametrize(("number", "variant"), [(17, 1), (17, 3), (18, 2), (18, 4), (19, 1), (19, 3)])
def test_every_model_call_can_be_opened(number, variant):
    end = run(number, variant)
    pages = {(id, step["step"]): step for id, steps in end["steps"].items() for step in steps}
    for call in end["calls"]:
        page = pages[call["run_id"], call["step"]]
        shown = [page["context"]["call_id"], *[other["call_id"] for other in page["other_calls"]]]
        assert call["call_id"] in shown
    for page in pages.values():
        if page["call"] and page["call"]["cost"] is not None:
            assert page["why"]["rules_matched"] and page["saved"], f"{page['run_id']} step {page['step']} is not told"


# --- 17: know-how on demand ---


def test_17_all_texts_in_the_prompt_the_exception_is_there_and_overlooked():
    end = run(17, 1)
    book = next(text for text in texts(end["steps"]["r1"][0]) if text.startswith("SKILLS, all of them"))
    assert 'If the title says "signed"' in book  # it could have known
    assert status(end, "ORD-41") == "refunded"


def test_17_a_greedy_line_wins_and_the_test_requests_said_so_before():
    end = run(17, 2)
    assert "1 of 6 test requests" in said(end, "skill.tested")[0]
    assert status(end, "ORD-41") == "going back to the supplier"
    assert [mail["recipient"] for mail in end["world"]["outbox"]] == ["invoices@lanternpress.example"]


def test_17_on_demand_is_right_and_cheaper_and_the_cache_stays_whole():
    end, full = run(17, 3), run(17, 1)
    assert "6 of 6 test requests" in said(end, "skill.tested")[0]
    assert status(end, "ORD-41") == "credit note" and not end["world"]["outbox"]
    first = end["runs"][0]
    assert first.budget_used < 0.7 * full["runs"][0].budget_used
    opened = [step for step in end["steps"]["r1"] if step["context"]]
    assert all(step["context"]["broke_at_block"] is None for step in opened)
    # The text of the one skill came late, and stands behind everything that was sent before.
    before, after = texts(opened[0]), texts(opened[1])
    assert not any("SKILL customer-returns" in text for text in before)
    assert any("SKILL customer-returns" in text for text in after)


def test_17_a_learned_skill_passes_the_gate_or_stays_out():
    end = run(17, 3)
    assert [row["state"] for row in end["skill"]] == ["refused", "on_shelf"]
    assert "breaks a case that worked" in said(end, "skill.judged")[0]
    assert status(end, "ORD-43") == "refunded"
    shelf = texts(end["steps"][end["run_ids"][2]][0])
    assert any(end["skill"][1]["line"] in text for text in shelf)
    assert not any(end["skill"][0]["line"] in text for text in shelf)


def test_17_without_the_gate_the_first_draft_grabs_the_next_request():
    end = run(17, 4)
    assert [row["state"] for row in end["skill"]] == ["on_shelf"]
    assert status(end, "ORD-43") == "sent again"  # a book that had come back


# --- 18: many hands ---


def on_the_list(end: dict[str, Any]) -> set[str]:
    return set(status(end, "ORD-90").removeprefix("write in April: ").split(", "))


ALL_SIX = set(lesson_18.RIGHT.removeprefix("write in April: ").split(", "))


def test_18_one_small_head_forgets_and_does_not_know_it():
    end = run(18, 1)
    assert on_the_list(end) < ALL_SIX
    assert "phase.compact" in {e["type"] for e in end["events"]}
    read = {op["args"]["document_id"] for step in end["steps"]["r1"] for op in step["ops"] if op["tool"] == "doc_read"}
    assert len(read) == 24  # it did read every one


def test_18_believed_digests_leave_holes_for_three_reasons():
    end = run(18, 2)
    assert ALL_SIX - on_the_list(end) == {"D-06", "D-15", "D-22"}  # changed by a letter, never read, slice lost
    note = next(text for step in end["steps"]["r1"] for text in texts(step) if "HELPERS HAVE ENDED" in text)
    assert "D-15 | " in note and "D-22" not in note


def test_18_when_all_write_the_last_one_wins():
    end = run(18, 3)
    assert on_the_list(end) < ALL_SIX and len(on_the_list(end)) <= 2
    assert end["orders"]["ORD-90"]["version"] >= 4  # each writer did write


def test_18_checked_digests_find_all_six_and_only_the_lead_wrote():
    end = run(18, 4)
    assert on_the_list(end) == ALL_SIX and end["orders"]["ORD-90"]["version"] == 2
    assert any("D-15: the helper never read D-15" in line for line in said(end, "digest.refused"))
    # One helper was killed for real, and its run went on. Another one ran out of money, and its slice was tried again.
    assert any("killed by signal 9" in e["summary"] for e in end["events"])
    assert max(row["attempt"] for row in end["dispatch"]) == 2 and len(end["dispatch"]) == 7
    writers = {id for id, steps in end["steps"].items() for s in steps for op in s["ops"] if op["tool"] == "order_set"}
    assert writers == {"r1"}


def test_18_a_helper_knows_only_its_brief_and_the_lead_sees_no_contract_it_did_not_open():
    end = run(18, 4)
    helper = texts(end["steps"]["r2"][0])
    assert any("TASK: Read these contracts: D-01, D-02, D-03, D-04." in text for text in helper)
    assert not any("ORD-90" in text for text in helper)
    lead = "\n".join(texts(end["steps"]["r1"][-1]))
    assert "DOCUMENT D-15" in lead and "DOCUMENT D-01" not in lead


def test_18_a_lead_that_dies_after_the_start_does_not_start_twice():
    end = play(18, 4, faults=(("after_result", {"tool": "helpers_start"}, 1),), settings={"helper_budget": 0.1})
    assert any("killed by signal 9" in e["summary"] for e in end["events"])
    assert len(end["dispatch"]) == 6 and on_the_list(end) == ALL_SIX


def test_18_if_it_fits_one_head_is_right_and_cheaper():
    end, hands = run(18, 5), run(18, 4)
    assert on_the_list(end) == ALL_SIX
    assert sum(c["cost"] or 0 for c in end["calls"]) < sum(c["cost"] or 0 for c in hands["calls"])
    fullest = [max(c["estimate"] for c in one["calls"]) for one in (end, hands)]
    assert fullest[0] > 2 * fullest[1]


# --- 19: hand over the shift ---


def mails(end: dict[str, Any]) -> list[str]:
    return [mail["subject"].split()[-1] for mail in end["world"]["outbox"]]


def moved(end: dict[str, Any]) -> list[str]:
    return [id for id, row in end["orders"].items() if row["status"] == "moved"]


EVERY = [order["id"] for order in lesson_19.ORDERS]


def test_19_from_the_old_chat_work_that_was_cut_is_done_again():
    end = run(19, 1)
    twice = {one for one in EVERY if mails(end).count(one) == 2}
    assert len(mails(end)) == 8 and set(mails(end)) == set(EVERY) and moved(end) == EVERY
    assert twice == {EVERY[2], EVERY[4]}  # the mail was the last thing that a session did
    first = [step["ops"][0]["tool"] for step in end["steps"]["r2"][:2]]
    assert first == ["doc_read", "order_get"]  # it looks before it writes, so this is no carelessness


def test_19_a_note_that_is_true_and_ends_the_job_too_early():
    end = run(19, 2)
    assert moved(end) == mails(end) == EVERY[:2]
    assert [job["state"] for job in end["job"]] == ["done"]  # says the job
    assert "ORD-61, ORD-62 are moved" in end["job_note"][0]["text"]


def test_19_contract_plan_and_checker_end_it_right():
    end = run(19, 3)
    assert sorted(mails(end)) == EVERY and moved(end) == EVERY  # one mail each, and the world says moved
    assert 'FAIL ORD-64 | it is "old courier"' in said(end, "job.checked")[0]
    assert end["job"][0]["state"] == "done" and end["job"][0]["rounds"] == 1
    assert "NEXT: ORD-63. Write to invoices@lanternpress.example" in end["job_note"][0]["text"]


def test_19_a_new_session_starts_from_the_record_and_the_checker_gets_no_note():
    end = run(19, 3)
    agents = {run.id: run.agent for run in end["runs"]}
    assert list(agents.values()) == ["planner", "worker", "worker", "worker", "checker", "worker", "checker"]
    second, checker = ("\n".join(texts(end["steps"][id][0])) for id in ("r3", "r5"))
    assert (
        "THE PLAN, as it stands now" in second and "NEXT: ORD-63" in second and "New courier for ORD-61" not in second
    )
    assert "CONTRACT, what done means" in checker and "NOTE\n" not in checker and "[done]" not in checker


KILLED_AT = [
    ("after_intent", {"tool": "mail_send"}),
    ("service_committed_no_reply", {"service": "mail"}),
    ("after_result", {"tool": "order_set"}),
    ("after_result", {"tool": "item_done"}),
    ("before_checkpoint", {}),
]


@pytest.mark.parametrize(("point", "where"), KILLED_AT, ids=lambda value: str(value))
def test_19_a_killed_session_leaves_a_true_plan(point, where):
    """A real SIGKILL in the middle of a shift, around the calls that change the plan or the world."""
    end = play(19, 3, faults=((point, {"run": "r2", **where}, 1),))
    assert any("killed by signal 9" in e["summary"] for e in end["events"])
    assert sorted(mails(end)) == EVERY and moved(end) == EVERY
    assert end["job"][0]["state"] == "done"


def test_19_an_order_that_never_moves_ends_with_a_person():
    lie = ("says_ok_does_nothing", {"service": "orders", "action": "set", "order_id": "ORD-64"}, 99)
    end = play(19, 3, faults=(lie,))
    assert end["job"][0]["state"] == "needs_you" and "Sent back 2 times" in said(end, "job.needs_you")[0]
    assert sorted(mails(end)) == EVERY and moved(end) == [one for one in EVERY if one != "ORD-64"]
