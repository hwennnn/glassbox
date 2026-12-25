"""Ask the model again with a changed prompt, for one step of a run, and do nothing with the answer.

The blocks come from the bytes that were sent. A block that was left out is built again from the journal. The answer is
read and kept in a list of tries, and that is all: no tool is called, the run, its bill and its cache stay as they were.
To see what would really happen, fork the run (lab/replay.py).
"""

import json
import sqlite3
import time
from dataclasses import dataclass, replace
from typing import Any

from lab import blobs, config, journal, model, replay, runs
from lab.context import assemble, cache
from lab.context.assemble import Block, Parts
from lab.context.tokens import count
from lab.db import tx
from lab.state import State, apply
from lab.web import Request, Router

router = Router()


class NoAnswer(KeyError):
    """The step has no answer of the model that another one could stand beside."""


Row = dict[str, Any]
# The order in which a prompt is built. A block that is put back goes to its own place.
ORDER = ("tools", "rules", "home", "summary", "turn", *assemble.TAIL)


@router.get("/api/playground/:id/:step")
def page(r: Request) -> Row:
    try:
        step = _find(r.conn, r.params["id"], int(r.params["step"]))
    except NoAnswer as why:  # nothing is wrong: the page says it in words
        return {"run_id": r.params["id"], "step": int(r.params["step"]), "nothing": why.args[0]}
    tries = r.conn.execute(
        "SELECT * FROM playground_try WHERE run_id = ? AND step = ? AND answer IS NOT NULL ORDER BY id",
        (step.run.id, step.call["step"]),
    )
    return {
        "run_id": step.run.id,
        "step": step.call["step"],
        "room": step.room,
        "blocks": [
            {"no": no, "layer": b.layer, "title": b.title, "tokens": b.tokens, "text": b.text}
            for no, b in enumerate(step.blocks)
        ],
        "dropped": [
            {
                "no": no, "layer": row["layer"], "title": row["title"], "reason": row["reason"],
                "tokens": back.tokens if back else row["tokens"], "text": back.text if back else None,
            }
            for no, (row, back) in enumerate(step.dropped)
        ],
        "then": _then(r.conn, step.call),
        "tries": [_try(row) for row in tries],
        "live": model.live_model(),
    }  # fmt: skip


@router.post("/api/playground")
def ask(r: Request) -> Row:
    step = _find(r.conn, str(r.body["run_id"]), int(r.body["step"]))
    off = sorted({int(no) for no in r.body.get("off") or []})
    back = sorted({int(no) for no in r.body.get("back") or []})
    edits = {int(no): str(text) for no, text in (r.body.get("edits") or {}).items()}
    live = r.body.get("mode") == "live"
    if live and not model.live_model():
        raise ValueError("no live model is set up")
    name = str(model.live_model()) if live else "sim"
    cfg = config.load(r.conn, replace(step.session, model=name), step.run)
    blocks = _changed(step, off, edits, back)
    tokens = sum(block.tokens for block in blocks)
    if tokens > step.room:
        raise ValueError(f"this prompt has {tokens} tokens and there is room for {step.room}: take something out")
    request = assemble._render(blocks, replace(step.parts, model=name))
    plan = _cache(r.conn, step, blocks, cfg)
    changes = blobs.canonical({"off": off, "edits": edits, "back": back})
    worst = cache.price(cfg, plain=0, written=tokens, cached=0, output=cfg["reserved_output"]) if live else 0.0
    with tx(r.conn):  # set aside first, so two questions at once cannot both fit under the cap
        if live:
            spent = r.conn.execute("SELECT coalesce(sum(cost), 0) AS c FROM playground_try WHERE mode = 'live'")
            left = model.spend_cap() - spent.fetchone()["c"]
            if worst > left:
                raise ValueError(f"this could cost ${worst:.4f}, and ${max(left, 0):.4f} is left for the live model")
        number = r.conn.execute(
            "INSERT INTO playground_try(run_id, step, changes, mode, cost, at_real) VALUES (?, ?, ?, ?, ?, ?)",
            (step.run.id, step.call["step"], changes, "live" if live else "sim", worst, time.time()),
        ).lastrowid
    reply = model.complete(name, request)
    output = reply.tokens_output or count(reply.text + blobs.canonical(reply.calls))
    cached, written, plain = plan.cached, plan.written, plan.plain
    if reply.tokens_input is not None:  # a live model says what it really read
        cached, written = reply.tokens_cached or 0, 0
        plain = reply.tokens_input - cached
    cost = cache.price(cfg, plain=plain, written=written, cached=cached, output=output)
    answer = _answer(reply, name, plain, cached, written, output, cost)
    r.conn.execute("UPDATE playground_try SET answer = ?, cost = ? WHERE id = ?", (json.dumps(answer), cost, number))
    return _try(r.conn.execute("SELECT * FROM playground_try WHERE id = ?", (number,)).fetchone())


# --- the step as it was ---


@dataclass
class Step:
    run: runs.Run
    session: runs.Session
    call: sqlite3.Row
    parts: Parts
    blocks: list[Block]
    marks: list[str]
    dropped: list[tuple[sqlite3.Row, Block | None]]  # None: its text cannot be found any more
    room: int


def _find(conn: sqlite3.Connection, run_id: str, number: int) -> Step:
    run = runs.get(conn, run_id)
    if run.parent_run_id and run.forked_at_step and number < run.forked_at_step:
        return _find(conn, run.parent_run_id, number)  # that step belongs to the run it came from
    call = conn.execute(
        "SELECT * FROM model_call WHERE run_id = ? AND step = ? AND purpose = 'step' AND reply_ref IS NOT NULL"
        " ORDER BY rowid DESC LIMIT 1",
        (run_id, number),
    ).fetchone()
    if call is None:
        asked = conn.execute(
            "SELECT 1 FROM model_call WHERE run_id = ? AND step = ? AND purpose = 'step'", (run_id, number)
        ).fetchone()
        if not 1 <= number <= run.step:
            raise NoAnswer(f"Run {run_id} has no step {number}")
        raise NoAnswer(f"The model {'has not answered' if asked else 'was not asked'} in step {number} of run {run_id}")
    session = runs.get_session(conn, run.session_id)
    state, parts, full_texts = _before(conn, run_id, call["call_id"])
    blocks, marks = _sent(conn, call)
    rows = conn.execute("SELECT * FROM dropped WHERE call_id = ? ORDER BY rowid", (call["call_id"],)).fetchall()
    cfg = config.load(conn, session, run)
    room = call["window"] - call["reserved_output"] - cfg["safety_margin"]
    dropped = [(row, _left_out(row, state, parts, full_texts)) for row in rows]
    return Step(run, session, call, parts, blocks, marks, dropped, room)


def _sent(conn: sqlite3.Connection, call: sqlite3.Row) -> tuple[list[Block], list[str]]:
    """The blocks of a call, with the very messages that were sent."""
    messages = iter(json.loads(blobs.get_text(conn, call["request_ref"]))["messages"])
    blocks, marks = [], []
    for row in conn.execute("SELECT * FROM manifest WHERE call_id = ? ORDER BY block_no", (call["call_id"],)):
        message = None if row["layer"] == "tools" else next(messages)
        text = blobs.get_text(conn, row["sha"])
        blocks.append(Block(row["layer"], row["title"], text, message, row["reason"], row["origin_event"]))
        marks.append(row["cache"])
    return blocks, marks


def _before(conn: sqlite3.Connection, run_id: str, call_id: str) -> tuple[State, Parts, dict[int, str]]:
    """The state in front of this call, folded from the journal, and the full text of results that were cut."""
    state = State()
    full_texts: dict[int, str] = {}
    for entry in journal.read(conn, run_id):
        if entry.kind == "model" and entry.phase == "intent" and entry.payload["call_id"] == call_id:
            given, refs = entry.payload["parts"], entry.payload["refs"]
            texts = {"rules": blobs.get_text(conn, refs["rules"]), "tools": blobs.get_json(conn, refs["tools"])}
            return state, Parts(**{**given, **texts}), full_texts
        if entry.kind == "tool" and entry.payload.get("full_text"):
            full_texts[entry.event_seq] = entry.payload["full_text"]
        apply(state, entry)
    raise KeyError(f"the journal of {run_id} does not know this call")


def _left_out(row: sqlite3.Row, state: State, parts: Parts, full_texts: dict[int, str]) -> Block | None:
    """A block that the model did not see, as it would have looked."""
    event = row["origin_event"]
    if row["layer"] in ("turn", "spill"):
        turn = next((t for t in state.turns if t.event == event), None)
        if turn and row["layer"] == "spill":
            turn = replace(turn, text=full_texts[event]) if event in full_texts else None
        if turn:
            return assemble._turn(turn, parts)
    if row["layer"] == "pinned" and not parts.pins_on:
        pin = next((p for p in state.pinned.values() if p["text"] == row["title"] and p["event"] == event), None)
        only = replace(state, pinned={"it": pin}) if pin else state
        return next(
            (b for b in assemble._tail(only, replace(parts, pins_on=True)) if pin and b.layer == "pinned"), None
        )
    # What did not fit, what recall passed over, and what an earlier fork took out: build the prompt with all of it.
    everything = replace(parts, recalled=parts.recalled + parts.recall_left_out, skip_layers=[], overrides=[])
    found = assemble.assemble(state, everything).blocks
    if row["title"] == row["layer"]:  # a whole layer that did not fit; it can be several blocks, and one is shown
        alike = [b for b in found if b.layer == row["layer"]]
        return alike[0] if len(alike) == 1 else None
    return next((b for b in found if (b.layer, b.title) == (row["layer"], row["title"])), None)


# --- the prompt as it is now ---


def _changed(step: Step, off: list[int], edits: dict[int, str], back: list[int]) -> list[Block]:
    if any(not 0 <= no < len(step.blocks) for no in (*off, *edits)):
        raise ValueError("this step has no such block")
    blocks = []
    for no, block in enumerate(step.blocks):
        if no in off:
            continue
        if no in edits:
            text = replay._tool_list(edits[no]) if block.layer == "tools" else edits[no]
            block = assemble._edited(block, text)
        blocks.append(block)
    for no in back:
        if not 0 <= no < len(step.dropped) or step.dropped[no][1] is None:
            raise ValueError("this block cannot be put back")
        row, found = step.dropped[no]
        assert found is not None
        if row["layer"] == "spill":  # the short text makes room for the whole one
            blocks = [b for b in blocks if b.origin_event != row["origin_event"] or b.layer != "turn"]
        place = sum(1 for b in blocks if _rank(b) <= _rank(found))
        blocks.insert(place, found)
    if not any(block.message for block in blocks):
        raise ValueError("the model needs at least one message")
    return blocks


def _rank(block: Block) -> tuple[int, int]:
    return ORDER.index(block.layer), (block.origin_event or 0) if block.layer == "turn" else 0


def _cache(conn: sqlite3.Connection, step: Step, blocks: list[Block], cfg: Row) -> cache.CachePlan:
    """What the cache would have given this prompt in the place of the one that was sent. It is worked out in a small
    cache of its own, so the real one never hears of it."""
    own = sqlite3.connect(":memory:")
    own.row_factory = sqlite3.Row
    own.execute("CREATE TABLE cache_entry(model TEXT, prefix_hash TEXT PRIMARY KEY, expires_at REAL)")
    space, now = step.session.id, step.parts.now

    def hold(sent: list[Block], held: list[bool]) -> None:
        plan = cache.plan(own, space, sent, [], cfg, now)
        for prefix, is_held in zip(plan.prefixes, held, strict=True):
            if is_held:
                own.execute("INSERT OR REPLACE INTO cache_entry VALUES (?, ?, ?)", (space, prefix, now + 1))

    hold(step.blocks, [mark == "read" for mark in step.marks])
    # The call before may have left more: the turns that a summary has just replaced, for example.
    last = conn.execute(
        "SELECT * FROM model_call WHERE run_id = ? AND purpose = 'step' AND reply_ref IS NOT NULL AND at + ? > ?"
        " AND rowid < (SELECT rowid FROM model_call WHERE call_id = ?) ORDER BY rowid DESC LIMIT 1",
        (step.run.id, cfg["cache_seconds"], now, step.call["call_id"]),
    ).fetchone()
    if last:
        sent, marks = _sent(conn, last)
        hold(sent, [mark != "none" for mark in marks])
    plan = cache.plan(own, space, blocks, [], cfg, now)
    own.close()
    return plan


# --- the answers ---


def _then(conn: sqlite3.Connection, call: sqlite3.Row) -> Row:
    reply = model.parse(blobs.get_text(conn, call["reply_ref"]))
    plain, cached, written, output = (call[f"tok_{name}"] for name in ("input", "cached", "written", "output"))
    return _answer(reply, call["model"], plain, cached, written, output, call["cost"])


def _answer(reply: model.Reply, name: str, plain: int, cached: int, written: int, output: int, cost: float) -> Row:
    return {
        "model": name,
        "text": reply.text,
        "calls": reply.calls,
        "rules": reply.rules,
        "tokens": {"prompt": plain + cached + written, "cached": cached, "output": output},
        "cost": cost,
    }


def _try(row: sqlite3.Row) -> Row:
    changes = json.loads(row["changes"])
    return {
        "id": row["id"],
        "at_real": row["at_real"],
        "mode": row["mode"],
        **changes,
        "answer": json.loads(row["answer"]),
    }
