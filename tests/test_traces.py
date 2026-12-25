"""The trace of a run says what happened, and nothing that did not.

The runs are real: real workers, real SIGKILL, the services in a process of their own. Where a span claims something
about the world, the world is asked.
"""

import json
import time
from collections.abc import Iterator

import pytest

from lab import blobs, clock, db, events, runs
from lab.lessons import shop
from lab.lessons.base import Task
from lab.lessons.play import Play
from lab.paths import ROOT
from lab.traces import blocks, explore, table, titles, trace
from tests.conftest import Lab
from tests.many import multiply, play_into

LESSONS = ((2, 2), (3, 2), (5, 2), (7, 1), (8, 1), (11, 4), (3, 1))


@pytest.fixture(scope="module")
def played(lab: Lab) -> Iterator[dict[tuple[int, int], Play]]:
    yield play_into(lab.supervisor, *LESSONS)


def told(lab: Lab, game: Play) -> dict:
    return trace.of_run(lab.conn, game.run_ids[0])


def named(tree: dict, *names: str) -> list[dict]:
    return [s for s in tree["spans"] if s["name"] in names]


# --- the shape ---


@pytest.mark.parametrize("which", LESSONS)
def test_every_trace_is_a_tree_in_order_and_its_sums_are_the_sums_of_the_calls(lab, played, which):
    game = played[which]
    tree = told(lab, game)
    ids = [s["id"] for s in tree["spans"]]
    assert len(ids) == len(set(ids))
    seen: set[str] = set()
    for span in tree["spans"]:
        assert span["parent"] is None or span["parent"] in seen, "a parent comes before its children"
        seen.add(span["id"])
        assert span["end"] is None or span["end"] >= span["start"], span
        assert span["title"] and "{" not in span["title"], span
    calls = lab.conn.execute(
        "SELECT sum(cost) AS cost, sum(tok_cached) AS cached FROM model_call WHERE run_id = ?", (game.run_ids[0],)
    ).fetchone()
    assert tree["totals"]["cost"] == pytest.approx(calls["cost"], abs=1e-5)
    assert tree["totals"]["tokens"]["cached"] == calls["cached"]
    assert tree["totals"]["working"] <= tree["totals"]["elapsed"]


@pytest.mark.parametrize("which", LESSONS)
def test_work_and_gaps_together_are_the_whole_time_of_the_steps(lab, played, which):
    tree = told(lab, played[which])
    steps = named(tree, "step")
    whole = max(s["end"] for s in steps) - min(s["start"] for s in steps)
    assert tree["totals"]["working"] + sum(g["seconds"] for g in tree["gaps"]) == pytest.approx(whole, abs=0.02)


def test_every_time_in_a_span_is_the_time_of_an_event_or_of_a_recorded_wait(lab, played):
    """Nothing is made up: a start or an end that no line of the log knows would be a guess."""
    for game in played.values():
        rows = lab.conn.execute("SELECT * FROM event WHERE run_id = ?", (game.run_ids[0],)).fetchall()
        known = {round(row["at_sim"], 3) for row in rows}
        for row in rows:
            if row["type"] == "attempt":
                known.add(round(row["at_sim"] + blobs.get_json(lab.conn, row["payload_ref"])["wait"], 3))
        for span in told(lab, game)["spans"]:
            assert round(span["start"], 3) in known, span
            assert span["end"] is None or round(span["end"], 3) in known, span


# --- what the lines say ---


def test_a_step_cut_by_a_crash_is_there_twice_and_the_bank_paid_once(lab, played):
    game = played[3, 2]
    tree = told(lab, game)
    first, second = [s for s in named(tree, "step") if s["step"] == 1]
    assert (first["worker"], second["worker"]) == tuple(s["worker"] for s in named(tree, "killed", "took_over"))
    assert first["ended"] == "worker killed" and "unknown" in first["marks"]
    assert second["status"] == "read_back" and second["ended"] == "recovered"
    assert second["tokens"]["in"] == 0 and second["cost"] == 0
    [pay_1, pay_2] = [s for s in named(tree, "tool") if s["tool"] == "bank_pay"]
    assert pay_1["status"] == "unknown" and pay_1["world_rows"] == []
    assert pay_2["title"].endswith("(asked the bank again with the same key)")
    assert [f"payment {p['id']}" for p in game.world()["payment"]] == pay_2["world_rows"]
    assert tree["gaps"][0]["why"] == "no_worker"


def test_a_payment_that_was_sent_again_with_a_new_key_is_not_called_the_same_key(lab, played):
    game = played[3, 1]
    pays = [s for s in named(told(lab, game), "tool") if s["tool"] == "bank_pay"]
    assert len(game.world()["payment"]) == 2
    assert "with a new key" in pays[-1]["title"] and "same key" not in pays[-1]["title"]


def test_a_sleep_a_question_and_a_lost_disk_are_lines_of_their_own(lab, played):
    tree = told(lab, played[7, 1])
    [slept] = named(tree, "slept")
    assert slept["title"].startswith("Slept 2 days. Woke on Sun 29 Mar") and "by mail M5 from" in slept["title"]
    assert slept["end"] - slept["start"] == slept["duration"] == 2 * clock.DAY
    [asked] = [s for s in named(tree, "asked") if "£500.00" in s["title"]]
    assert (asked["kind"], asked["status"], asked["ended"]) == ("person", "done", "You said yes")
    assert named(tree, "disk_lost")
    assert [g["why"] for g in tree["gaps"]] == ["asleep"]


def test_tries_and_waits_are_there_only_when_there_was_more_than_one_try(lab, played):
    tree = told(lab, played[11, 4])
    tools = {s["id"]: s for s in named(tree, "tool")}
    tries, waits = named(tree, "try"), named(tree, "wait")
    assert tries and waits and all(tools[s["parent"]]["tool"] == "order_get" for s in tries + waits)
    first = next(s for s in tools.values() if s["tool"] == "order_get")
    mine = [s for s in tries + waits if s["parent"] == first["id"]]
    assert sum(s["duration"] for s in mine) == pytest.approx(first["duration"], abs=0.01)


def test_a_compaction_is_a_line_with_both_sizes_and_a_call_that_cost_money(lab, played):
    tree = told(lab, played[5, 2])
    [line], [call] = named(tree, "compaction"), named(tree, "summary")
    row = lab.conn.execute("SELECT * FROM compaction WHERE run_id = ?", (tree["run_id"],)).fetchone()
    assert f"{row['tokens_before']:,} to {row['tokens_after']:,}" in line["title"]
    assert call["cost"] > 0 and call["duration"] == 6


def test_a_step_that_runs_has_no_end_yet(lab):
    game = lab.begin(shop_task(), model_ms=1500)
    deadline = time.monotonic() + 20
    while not any(s["name"] == "model" for s in told(lab, game)["spans"]):
        lab.supervisor.tick()
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [step] = named(told(lab, game), "step")
    assert step["status"] == "running" and step["end"] is None and step["duration"] is None
    game.run()
    assert named(told(lab, game), "step")[0]["status"] == "done"


def test_killed_by_a_person(lab):
    game = lab.begin(shop_task(), model_ms=1500)
    deadline = time.monotonic() + 20
    while not lab.seen(game, "phase.send"):
        lab.supervisor.tick()
        assert time.monotonic() < deadline
        time.sleep(0.02)
    lab.supervisor.signal_worker(game.run_ids[0], "kill")
    game.run()
    tree = told(lab, game)
    [killed] = named(tree, "killed")
    assert killed["title"].endswith("was killed, by you")
    first = named(tree, "step")[0]
    assert first["ended"] == "worker killed" and first["status"] == "unknown"
    model = named(tree, "model")[0]
    assert model["status"] == "unknown" and model["cost"] > 0, "the call was billed, and nobody read the answer"
    assert len(game.world()["payment"]) == 1


def shop_task() -> Task:
    return Task(
        goal=shop.pay_goal(1, "Dockside Paper", "10.00"),
        acceptance=[shop.paid(1, 1000), *shop.ALWAYS],
    )


# --- old files ---


def test_a_file_from_before_the_worker_column_still_tells_both_halves(lab, played):
    run_id = played[3, 2].run_ids[0]
    lab.conn.execute("BEGIN")
    try:
        lab.conn.execute("UPDATE event SET worker = NULL WHERE run_id = ?", (run_id,))
        tree = trace.of_run(lab.conn, run_id)
    finally:
        lab.conn.execute("ROLLBACK")
    assert [s["title"] for s in tree["spans"]] == [s["title"] for s in trace.of_run(lab.conn, run_id)["spans"]]


def test_an_old_file_gets_the_new_columns(data):
    conn = db.connect()
    conn.execute("ALTER TABLE event DROP COLUMN worker")
    conn.execute("ALTER TABLE model_call DROP COLUMN prices_json")
    conn.close()
    again = db.connect()
    events.emit(again, "s1", "message", "hello")
    assert again.execute("SELECT worker FROM event").fetchone()["worker"] is None
    again.execute("SELECT prices_json FROM model_call")
    again.close()


# --- titles ---


def test_a_title_survives_what_a_model_can_do_to_the_arguments():
    for args in (None, [], {}, {"amount": "lots"}, {"amount": 5, "payee": "x" * 500}, {"payee": {"a": 1}}):
        op = {"tool": "bank_pay", "args": args, "status": "done", "how": None}
        assert titles.tool(op).startswith("Paid") and len(titles.tool(op)) < 130
        assert titles.step([op, op], "", "done", False).startswith("Paid 2 invoices")
    assert (
        titles.tool({"tool": "made_up", "args": {}, "status": "refused", "how": None}) == "Was refused: using made_up"
    )


def test_every_tool_of_every_agent_has_words(lab):
    from lab import agents

    for name in ("closer", "pip", "pip_alone"):
        for tool in agents.get(name).tools:
            assert tool.name in titles.WORDS, tool.name


@pytest.mark.parametrize(
    "seconds,words",
    [(0, "0 s"), (2, "2 s"), (102, "1 min 42 s"), (172_795, "2 days"), (255_600, "2 days 23 hours"), (3600, "1 hour")],
)
def test_lengths_of_time(seconds, words):
    assert titles.span_of(seconds) == words


# --- explore ---


def test_the_table_says_the_same_as_the_trace(lab, played):
    for game in played.values():
        rows = explore.explore(lab.conn, {"run": game.run_ids[0], "order": "asc", "limit": "500"})["rows"]
        steps = named(told(lab, game), "step")
        assert [(r["id"], r["title"], r["ended"], r["marks"]) for r in rows] == [
            (s["id"], s["title"], s["ended"], s["marks"]) for s in steps
        ]


@pytest.mark.parametrize(
    "query,holds",
    [
        ({"happened": "killed"}, lambda r: "killed" in r["marks"]),
        ({"happened": "retried,slept"}, lambda r: {"retried", "slept"} & set(r["marks"])),
        ({"kind": "bank,orders"}, lambda r: r["area"] in ("bank", "orders")),
        ({"lesson": "2,3"}, lambda r: r["lesson"] in (2, 3)),
        ({"status": "read_back"}, lambda r: r["status"] == "read_back"),
        (
            {"wrong": "1"},
            lambda r: r["status"] in ("failed", "refused") or {"killed", "frozen", "check_failed"} & set(r["marks"]),
        ),
        ({"cost_over": "0.002"}, lambda r: r["cost"] > 0.002),
        ({"cached_under": "0.5"}, lambda r: r["cached_share"] is not None and r["cached_share"] < 0.5),
        ({"q": "lantern PAID"}, lambda r: True),
        (
            {"kind": "bank", "lesson": "5", "tokens_over": "2500"},
            lambda r: r["tok_in"] > 2500 and r["lesson"] == 5 and r["area"] == "bank",
        ),
    ],
)
def test_a_filter_gives_what_it_says_and_leaves_nothing_out(lab, played, query, holds):
    everything = explore.explore(lab.conn, {"limit": "500"})["rows"]
    found = explore.explore(lab.conn, {**query, "limit": "500"})
    assert 0 < len(found["rows"]) < len(everything)
    if "q" not in query:
        assert {r["id"] for r in found["rows"]} == {r["id"] for r in everything if holds(r)}
    assert found["total"]["steps"] == len(found["rows"]) == sum(b["n"] for b in found["histogram"]["bars"])


def test_the_red_bars_the_total_and_the_filter_count_the_same_steps(lab, played):
    everything, wrong = explore.explore(lab.conn, {}), explore.explore(lab.conn, {"wrong": "1"})
    red = sum(bar["bad"] for bar in everything["histogram"]["bars"])
    assert everything["total"]["bad"] == wrong["total"]["steps"] == red > 0


def test_a_count_beside_a_choice_is_what_you_get_when_you_choose_it(lab, played):
    base = {"lesson": "2,3,5,11"}
    for name, choices in explore.explore(lab.conn, base)["facets"].items():
        if name == "lesson":
            continue
        for choice in choices:
            chosen = explore.explore(lab.conn, {**base, name: str(choice["value"])})
            assert chosen["total"]["steps"] == choice["n"], (name, choice)
            assert choice in chosen["facets"][name], "choosing one does not hide the others"


@pytest.mark.parametrize("sort", list(explore.SORTS))
@pytest.mark.parametrize("order", ["asc", "desc"])
def test_pages_together_are_the_whole_list_once(lab, played, sort, order):
    query = {"sort": sort, "order": order}
    whole = [r["id"] for r in explore.explore(lab.conn, {**query, "limit": "500"})["rows"]]
    pages, after = [], None
    while True:
        page = explore.explore(lab.conn, {**query, "limit": "7", **({"after": after} if after else {})})
        pages += [r["id"] for r in page["rows"]]
        after = page["next"]
        if after is None:
            break
    assert pages == whole


def test_a_new_step_does_not_shift_the_next_page(lab, played):
    first = explore.explore(lab.conn, {"limit": "5"})
    second = explore.explore(lab.conn, {"limit": "5", "after": first["next"]})["rows"]
    [game] = play_into(lab.supervisor, (2, 2)).values()
    assert explore.explore(lab.conn, {"limit": "5"})["rows"][0]["run_id"] == game.run_ids[0]
    assert explore.explore(lab.conn, {"limit": "5", "after": first["next"]})["rows"] == second


def test_nonsense_is_refused(lab):
    for query in ({"nope": "1"}, {"sort": "id; DROP TABLE span"}, {"order": "up"}, {"cost_over": "much"}):
        with pytest.raises(ValueError):
            explore.explore(lab.conn, query)


def test_the_long_sleeps_are_cut_out_of_the_bars(lab, played):
    found = explore.explore(lab.conn, {"run": played[7, 1].run_ids[0]})["histogram"]
    [cut] = found["cuts"]
    assert cut["words"].startswith("2 days") and {b["piece"] for b in found["bars"]} == {0, 1}
    assert found["width"] < 60


def test_a_late_event_makes_only_its_own_run_new_again(lab, played):
    table.catch_up(lab.conn)
    run = runs.get(lab.conn, played[2, 2].run_ids[0])
    events.emit(lab.conn, run.session_id, "run.replayed", "looked at again", run_id=run.id)
    assert table.catch_up(lab.conn) == 1
    assert table.catch_up(lab.conn) == 0


# --- blocks ---


@pytest.mark.parametrize("which", LESSONS)
def test_the_blocks_and_the_answers_add_up_to_the_bill(lab, played, which):
    run_id = played[which].run_ids[0]
    found = blocks.of_run(lab.conn, run_id)
    for call in found["calls"]:
        row = lab.conn.execute("SELECT * FROM model_call WHERE call_id = ?", (call["call_id"],)).fetchone()
        answer = row["tok_output"] * json.loads(row["prices_json"])["out"] / 1e6
        assert call["cost"] + answer == pytest.approx(row["cost"], abs=1e-5)
        assert call["tokens"] == row["estimate"]
    assert found["total"]["cost"] < found["total"]["cost_without_cache"]
    tools = next(b for b in found["blocks"] if b["layer"] == "tools")
    assert tools["calls"] == len(found["calls"]) and tools["still_there"]


def test_a_block_that_was_squeezed_out_says_when_and_why(lab, played):
    found = blocks.of_run(lab.conn, played[5, 2].run_ids[0])
    first = next(b for b in found["blocks"] if b["title"] == "Step 2: inbox_read")
    [summary] = [b for b in found["blocks"] if b["layer"] == "summary"]
    assert first["to_step"] == summary["from_step"] - 1 and not first["still_there"]
    assert first["left_because"]


# --- 50,000 events ---


def test_it_is_fast_with_fifty_thousand_events(lab, played):
    """The limit is loose, because this computer is shared: alone, each of these takes 5 to 80 ms."""
    assert multiply(lab.conn, 50_000) >= 50_000
    assert table.catch_up(lab.conn) > 100
    for query in (
        {},
        {"q": "lantern"},
        {"happened": "killed"},
        {"sort": "cost"},
        {"kind": "bank", "cost_over": "0.001"},
    ):
        begun = time.monotonic()
        assert explore.explore(lab.conn, query)["rows"]
        assert time.monotonic() - begun < 0.5, query


@pytest.mark.parametrize("sort,index", [("when", "span_when"), ("cost", "span_cost"), ("cached", "span_cached")])
def test_a_page_is_read_from_an_index_and_not_sorted(lab, sort, index):
    column = explore.SORTS[sort]
    plan = lab.conn.execute(
        f"EXPLAIN QUERY PLAN SELECT title FROM span WHERE name = 'step' AND ({column}, event_seq) < (1, 1)"
        f" ORDER BY {column} DESC, event_seq DESC LIMIT 50"
    ).fetchall()
    words = " ".join(row["detail"] for row in plan)
    assert index in words and "TEMP B-TREE" not in words


# --- the examples for the app ---


def test_the_example_of_the_blocks_has_the_fields_of_the_answer(lab, played):
    example = json.loads((ROOT / "ui-fixtures" / "blocks.json").read_text())
    real = blocks.of_run(lab.conn, played[3, 2].run_ids[0])
    assert example.keys() == real.keys()
    for key in ("blocks", "calls"):
        assert example[key][0].keys() == real[key][0].keys()


@pytest.mark.parametrize("name", ["trace", "explore"])
def test_the_example_has_the_fields_of_the_answer(lab, played, name):
    example = json.loads((ROOT / "ui-fixtures" / f"{name}.json").read_text())
    real = told(lab, played[3, 2]) if name == "trace" else explore.explore(lab.conn, {})
    assert example.keys() == real.keys()
    rows, sums = ("spans", "totals") if name == "trace" else ("rows", "total")
    assert example[rows][0].keys() == real[rows][0].keys()
    assert example[sums].keys() == real[sums].keys()


def test_money_that_was_sent_again_with_a_new_key_is_no_recovery(lab, played):
    """The bank paid twice. The list of all steps may not call that "Read back, not done again"."""
    step = [s for s in named(told(lab, played[3, 1]), "step") if "new_key" in s["marks"]]
    assert step and all(s["status"] != "read_back" and "recovered" not in s["marks"] for s in step)
    table.catch_up(lab.conn)
    rows = explore.explore(lab.conn, {"happened": "new_key", "run": played[3, 1].run_ids[0]})["rows"]
    assert [r["step"] for r in rows] == [s["step"] for s in step]
    assert not explore.explore(lab.conn, {"happened": "new_key", "run": played[3, 2].run_ids[0]})["rows"]
