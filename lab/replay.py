"""Three things that people call "replay", and only the first one is.

- replay: read the journal again. No model, no service, no effect. The result must be the same state, and
  the same prompts, byte for byte.
- fork: copy everything up to a step into a new run with a world of its own, change one thing, and really
  go on from there. The model is asked again.
- running the lesson again: start over. It may differ, and with a live model it will.
"""

import json
import sqlite3
from typing import Any

from lab import blobs, clock, events, journal, runs, volume
from lab.context import compact
from lab.context.assemble import Parts, assemble
from lab.db import tx
from lab.state import State, apply
from lab.tools import client


def verify(conn: sqlite3.Connection, run_id: str) -> dict[str, Any]:
    """Fold the journal, and compare with every checkpoint and every prompt that was saved on the way."""
    run = runs.get(conn, run_id)
    session = runs.get_session(conn, run.session_id)
    saved = {row["journal_seq"]: row for row in conn.execute("SELECT * FROM checkpoint WHERE run_id = ?", (run_id,))}
    state, states_ok, prompts_ok, prompts, differs = State(), 0, 0, 0, []
    for entry in journal.read(conn, run_id):
        if entry.kind == "model" and entry.phase == "intent" and entry.run_id == run_id:
            prompts += 1
            if _prompt_again(conn, state, entry):
                prompts_ok += 1
            else:
                differs.append(f"step {entry.step}: the prompt built now is not the one that was sent")
        if entry.kind == "compact" and entry.phase == "result" and "call_id" in entry.payload:
            prompts += 1
            if _summary_prompt_again(conn, state, run, session, entry):
                prompts_ok += 1
            else:
                differs.append(f"step {entry.step}: the summary was asked for with another prompt")
        apply(state, entry)
        row = saved.get(entry.seq)
        if row:
            if state.hash() == row["state_hash"]:
                states_ok += 1
            else:
                differs.append(f"step {row['step']}: the state differs from the checkpoint")
    ok = not differs
    words = f"{states_ok} of {len(saved)} checkpoints and {prompts_ok} of {prompts} prompts are the same"
    events.emit(
        conn, run.session_id, "run.replayed", f"Replay: {words}. No model call, no service call",
        run_id=run_id, actor="you", status="ok" if ok else "fail",
    )  # fmt: skip
    return {
        "ok": ok,
        "checkpoints": {"same": states_ok, "of": len(saved)},
        "prompts": {"same": prompts_ok, "of": prompts},
        "model_calls": 0,
        "service_calls": 0,
        "differences": differs,
        "state_hash": state.hash(),
    }


def _prompt_again(conn: sqlite3.Connection, state: State, entry: journal.Entry) -> bool:
    given, refs = entry.payload["parts"], entry.payload["refs"]
    parts = Parts(
        **{**given, "rules": blobs.get_text(conn, refs["rules"]), "tools": blobs.get_json(conn, refs["tools"])}
    )
    call = conn.execute("SELECT request_ref FROM model_call WHERE call_id = ?", (entry.payload["call_id"],)).fetchone()
    return blobs.get_text(conn, call["request_ref"]) == assemble(state, parts).request


def _summary_prompt_again(
    conn: sqlite3.Connection, state: State, run: runs.Run, session: runs.Session, entry: journal.Entry
) -> bool:
    given = entry.payload
    again = compact.request(state, given["up_to_step"], run.goal, session.model, given["seed"])
    call = conn.execute("SELECT request_ref FROM model_call WHERE call_id = ?", (given["call_id"],)).fetchone()
    return blobs.get_text(conn, call["request_ref"]) == again


def fork(
    conn: sqlite3.Connection,
    run_id: str,
    step: int,
    guards: dict[str, bool] | None = None,
    drop_block: dict[str, str] | None = None,
    edit: dict[str, str] | None = None,
    changes: list[dict[str, str]] | None = None,
) -> runs.Run:
    """A new run that shares the past up to `step` and then goes its own way.

    drop_block and edit name a block by its layer (and title, if there are several); edit also has `text`.
    `changes` is a list of the same, for more than one block.
    They hold from `step` on. A fact taken out for one call only would be back a moment later.
    """
    old = runs.get(conn, run_id)
    if old.parent_run_id and old.forked_at_step and step < old.forked_at_step:
        return fork(conn, old.parent_run_id, step, guards, drop_block, edit, changes)  # that past belongs to the parent
    session = runs.get_session(conn, old.session_id)
    if not 1 <= step <= old.step:
        raise ValueError(f"{run_id} has no step {step} to fork from")
    changed = {**{name: on for name, on in session.guards.items() if not on}, **(guards or {})}
    overrides = [{**change, "from_step": step} for change in (drop_block, edit, *(changes or [])) if change]
    for change in overrides:
        if "layer" not in change:
            raise ValueError("name the block by its layer")
        if change["layer"] == "tools" and "text" in change:
            change["text"] = _tool_list(str(change["text"]))
    began = _began(conn, old, step)
    with tx(conn):
        new_session = runs.create_session(
            conn,
            session.lesson,
            changed,
            session.model,
            {**session.settings, "forked_from": run_id, "clock_behind": clock.now(conn) - began, "without": drop_block},
            session.budget_limit,
        )
        new = runs.create(
            conn, new_session.id, old.goal, agent=old.agent, acceptance=old.acceptance, budget_limit=old.budget_limit,
            config_version=old.config_version, pause_mode="paused", parent_run_id=run_id, forked_at_step=step,
            settings={**old.settings, "overrides": old.settings.get("overrides", []) + overrides},
        )  # fmt: skip
        _copy_past(conn, run_id, new.id, step)
        _deliver_again(conn, run_id, new.id, step)
        spent = conn.execute(
            "SELECT coalesce(sum(cost), 0) AS cost FROM model_call WHERE run_id = ? AND step < ?", (run_id, step)
        ).fetchone()["cost"]
        conn.execute("UPDATE run SET step = ?, budget_used = ? WHERE id = ?", (step, spent, new.id))
    # Its own bank and its own disk: a fork may do anything, and the first run never notices.
    client.world(conn, new_session.id, "restore", {"from": old.session_id, "label": f"{run_id}:{step - 1}"})
    client.world(conn, new_session.id, "snapshot", {"label": f"{new.id}:{step - 1}"})
    volume.clone(conn, run_id, new.id, step)
    words = f"{new.id} is a fork of {run_id} at step {step}: {_what(guards, overrides)}"
    events.emit(
        conn, new_session.id, "run.forked", words, run_id=new.id, actor="you",
    )  # fmt: skip
    conn.execute("UPDATE run SET pause_mode = 'play' WHERE id = ?", (new.id,))
    return runs.get(conn, new.id)


# Which rows belong to the past of a run. Approvals are missing on purpose: a yes given to one run is not
# a yes to another.
PAST = {
    "journal": "step < :step",
    "checkpoint": "step < :step",
    "inbound": "delivered_step < :step",
    "compaction": "id IN (SELECT json_extract(CAST(bytes AS TEXT), '$.id') FROM journal JOIN blob ON sha = payload_ref"
    " WHERE run_id = :old AND kind = 'compact' AND step < :step)",
    "evidence": "origin_event <= (SELECT max(event_seq) FROM journal WHERE run_id = :old AND step < :step)",
}


def _tool_list(text: str) -> str:
    """The tools block is JSON on its way to the model. Refuse a broken one here, where a person can mend it."""
    try:
        tools = json.loads(text)
        [tool["function"]["name"] for tool in tools]
    except (ValueError, TypeError, KeyError):
        raise ValueError("the tool list must stay a JSON list of tools") from None
    return blobs.canonical(tools)


def _began(conn: sqlite3.Connection, run: runs.Run, step: int) -> float:
    """When this step looked at the world for the first time, in the time of its own session."""
    delivered = journal.of(conn, run.id, f"{run.id}:{step}:deliver")
    return delivered[0].at if delivered else clock.now(conn, run.session_id)


def _deliver_again(conn: sqlite3.Connection, run_id: str, to_run: str, step: int) -> None:
    """What the first run was told in the forked step, the fork must be told too: the owner's words, why it woke, what
    the evaluator found. Words that came later are not known yet. If the step has not begun, all that waits comes
    along."""
    begun = journal.of(conn, run_id, f"{run_id}:{step}:deliver")
    which = "delivered_step = :step" if begun else "delivered_step IS NULL"
    conn.execute(
        "INSERT INTO inbound(id, run_id, kind, text, trust, at, delivered_step)"
        f" SELECT :new || '/' || id, :new, kind, text, trust, at, NULL FROM inbound WHERE run_id = :old AND {which}"
        " ORDER BY rowid",
        {"old": run_id, "new": to_run, "step": step},
    )


def _copy_past(conn: sqlite3.Connection, run_id: str, to_run: str, step: int) -> None:
    """The past keeps its operation ids, so it stays clear who did what. New operations get new ones."""
    for table, condition in PAST.items():
        columns = [row["name"] for row in conn.execute(f"PRAGMA table_info({table})")]
        instead = {"run_id": ":new", "id": ":new || '/' || id"}  # ids are unique in the whole file
        picked = ", ".join(instead.get(column, column) for column in columns)
        source = f"SELECT {picked} FROM {table} WHERE run_id = :old AND {condition}"
        conn.execute(
            f"INSERT INTO {table}({', '.join(columns)}) {source}",
            {"old": run_id, "new": to_run, "step": step},
        )


def _what(guards: dict[str, bool] | None, overrides: list[dict[str, Any]]) -> str:
    said = [f"{name} {'on' if on else 'off'}" for name, on in (guards or {}).items()]
    said += [("edited " if "text" in o else "without ") + o.get("title", o["layer"]) for o in overrides]
    return ", ".join(said) or "nothing changed"
