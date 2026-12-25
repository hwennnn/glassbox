"""What the screen shows about a run and about one step. Read only: it explains rows, it never adds one."""

import sqlite3
from typing import Any

from lab import blobs, journal, runs
from lab.concepts import CONCEPTS, OF_EVENT
from lab.policy import approvals
from lab.state import fold

Row = dict[str, Any]
STATUS = {"info": "ok"}  # the log knows one more word than the screen needs


def run_page(conn: sqlite3.Connection, run_id: str) -> Row:
    run = runs.get(conn, run_id)
    steps = steps_of(conn, run_id)
    if run.parent_run_id and run.forked_at_step:
        # A fork begins in the middle. The steps before it belong to its parent, and say so.
        before = [s for s in run_page(conn, run.parent_run_id)["steps"] if s["step"] < run.forked_at_step]
        steps = [{"inherited_from": run.parent_run_id, **s} for s in before] + steps
    worker = conn.execute("SELECT * FROM worker WHERE run_id = ? ORDER BY rowid DESC LIMIT 1", (run_id,)).fetchone()
    return {
        **{k: v for k, v in vars(run).items() if not k.endswith("_json")},
        "acceptance": run.acceptance,
        "settings": run.settings,
        "worker": dict(worker) if worker else None,
        "approvals": approvals.for_run(conn, run_id),
        "waits": _rows(conn, "SELECT * FROM wait WHERE run_id = ? ORDER BY rowid", run_id),
        "steps": steps,
    }


def steps_of(conn: sqlite3.Connection, run_id: str) -> list[Row]:
    grouped: dict[int, list[sqlite3.Row]] = {}
    for event in conn.execute("SELECT * FROM event WHERE run_id = ? AND step IS NOT NULL ORDER BY seq", (run_id,)):
        grouped.setdefault(event["step"], []).append(event)
    costs = {
        row["step"]: row["cost"] or 0
        for row in conn.execute(
            "SELECT step, sum(cost) AS cost FROM model_call WHERE run_id = ? GROUP BY step", (run_id,)
        )
    }
    return [
        {
            "step": step,
            "title": _title(conn, events),
            "at_sim": events[0]["at_sim"],
            "phases": [{"name": _phase(e), "status": _status(e), "event_seq": e["seq"]} for e in events if _phase(e)],
            "badges": badges(conn, run_id, step, events),
            "cost": round(costs.get(step, 0), 9),  # fine enough that the sum of the steps is the money of the run
        }
        for step, events in grouped.items()
        if any(_phase(e) for e in events)
    ]


def step_detail(conn: sqlite3.Connection, run_id: str, step: int) -> Row:
    run = runs.get(conn, run_id)
    if run.parent_run_id and run.forked_at_step and step < run.forked_at_step:
        return step_detail(conn, run.parent_run_id, step)
    events = conn.execute("SELECT * FROM event WHERE run_id = ? AND step = ? ORDER BY seq", (run_id, step)).fetchall()
    if not any(_phase(e) for e in events):
        raise KeyError(f"{run_id} has no step {step}")
    call = conn.execute(
        "SELECT * FROM model_call WHERE run_id = ? AND step = ? AND purpose = 'step' ORDER BY rowid DESC LIMIT 1",
        (run_id, step),
    ).fetchone()
    marks = badges(conn, run_id, step, events)
    return {
        "run_id": run_id,
        "step": step,
        "title": _title(conn, events),
        "at_sim": events[0]["at_sim"],
        "config_version": run.config_version,
        "badges": marks,
        "phases": _phases(events),
        "context": _context(conn, call) if call else None,
        "call": _call(call) if call and call["reply_ref"] else None,
        "other_calls": _other_calls(conn, run_id, step, call["call_id"] if call else ""),
        "why": _why(conn, run_id, step, events),
        "ops": _ops(conn, run_id, step, events),
        "saved": _saved(conn, run_id, step, events),
        "concepts": [CONCEPTS[c].as_json() for c in _concepts(marks, events)],
    }


def state_at(conn: sqlite3.Connection, run_id: str, at: int | None) -> Row:
    """The run as it was at an event, folded again from the journal."""
    run = runs.get(conn, run_id)
    entries = journal.read(conn, run_id, at)
    state = fold(entries)
    return {
        "at": at,
        "journal": [
            {
                "seq": e.seq, "op_id": e.op_id, "step": e.step, "kind": e.kind, "tool": e.tool, "phase": e.phase,
                "lease_gen": e.lease_gen, "event_seq": e.event_seq, "at": e.at,
            }
            for e in entries
        ],
        "plan": state.plan,
        "pinned": [{"key": key, **pin} for key, pin in state.pinned.items()],
        "budget": {"limit": run.budget_limit, "used": round(state.cost, 6)},
        "summaries": [vars(s) for s in state.summaries],
        "unknown": [op_id for op_id, op in state.ops.items() if op["phase"] in ("intent", "unknown")],
        "idle_steps": state.idle_steps,
        "hash": state.hash(),
    }  # fmt: skip


def badges(conn: sqlite3.Connection, run_id: str, step: int, events: list[sqlite3.Row]) -> list[str]:
    """Short words for what was special about a step."""
    types = {e["type"] for e in events}
    found = {
        "crash": bool(types & {"fault.kill", "worker.kill", "worker.crashed"}),
        "frozen": bool(types & {"fault.freeze", "worker.freeze"}),
        "service fault": any(t.startswith("fault.") and t not in ("fault.kill", "fault.freeze") for t in types),
        "replayed": any(e["status"] == "skipped" and e["type"].startswith("phase.") for e in events),
        "unknown": any(e["status"] == "unknown" for e in events),
        "compacted": "phase.compact" in types,
        "approval": "approval.asked" in types,
        "denied": any(e["type"] == "phase.gate" and e["status"] == "fail" for e in events),
        "retried": "attempt" in types,
        "circuit": "breaker" in types,
        "parked": "run.parked" in types,
        "needs you": "run.needs_you" in types,
        "check failed": any(e["type"] == "phase.check" and e["status"] == "fail" for e in events),
        "late worker": "lease.refused" in types,
        "out of money": "budget.refused" in types,
    }
    settled = "SELECT 1 FROM journal WHERE run_id = ? AND step = ? AND phase = 'reconciled'"
    found["reconciled"] = conn.execute(settled, (run_id, step)).fetchone() is not None
    broke = "SELECT 1 FROM model_call WHERE run_id = ? AND step = ? AND broke_at_block IS NOT NULL"
    found["cache broke"] = conn.execute(broke, (run_id, step)).fetchone() is not None
    return [name for name, true in found.items() if true]


# --- parts of the step ---


def _phases(events: list[sqlite3.Row]) -> list[Row]:
    out = []
    for i, event in enumerate(events):
        if _phase(event):
            later = events[i + 1]["at_sim"] if i + 1 < len(events) else event["at_sim"]
            out.append(
                {
                    "name": _phase(event),
                    "event_seq": event["seq"],
                    "ms_sim": round((later - event["at_sim"]) * 1000),
                    "status": _status(event),
                    "summary": event["summary"],
                }
            )
    return out


def _context(conn: sqlite3.Connection, call: sqlite3.Row) -> Row:
    blocks = conn.execute("SELECT * FROM manifest WHERE call_id = ? ORDER BY block_no", (call["call_id"],))
    return {
        "call_id": call["call_id"],
        "request_ref": call["request_ref"],
        "window": call["window"],
        "reserved_output": call["reserved_output"],
        "ceiling": _ceiling(conn, call),
        "estimate": call["estimate"],
        "blocks": [
            {
                "no": b["block_no"], "layer": b["layer"], "title": b["title"], "reason": b["reason"],
                "origin_event": b["origin_event"], "tokens": b["tokens"], "cache": b["cache"],
                "changed": b["changed"], "text_ref": b["sha"],
            }
            for b in blocks
        ],
        "dropped": _rows(
            conn, "SELECT layer, title, reason, origin_event, tokens FROM dropped WHERE call_id = ?", call["call_id"]
        ),
        "broke_at_block": call["broke_at_block"],
        "broke_why": call["broke_why"],
    }  # fmt: skip


def _ceiling(conn: sqlite3.Connection, call: sqlite3.Row) -> float | None:
    """How full the prompt may get before older steps become a summary. The engine wrote it down when it measured."""
    row = conn.execute(
        "SELECT payload_ref FROM event WHERE run_id = ? AND step = ? AND type = 'phase.fit' ORDER BY seq DESC LIMIT 1",
        (call["run_id"], call["step"]),
    ).fetchone()
    return blobs.get_json(conn, row["payload_ref"]).get("ceiling") if row and row["payload_ref"] else None


def _call(call: sqlite3.Row) -> Row:
    return {
        "model": call["model"],
        "mode": call["mode"],
        "reply_ref": call["reply_ref"],
        "tokens": {
            "input": call["tok_input"],
            "cached": call["tok_cached"],
            "written": call["tok_written"],
            "output": call["tok_output"],
        },
        "cost": call["cost"],
    }


def _other_calls(conn: sqlite3.Connection, run_id: str, step: int, shown: str) -> list[Row]:
    """Calls of this step besides the one that decided: a summary, or a call whose worker died before the answer."""
    rows = conn.execute(
        "SELECT * FROM model_call WHERE run_id = ? AND step = ? AND call_id != ? ORDER BY rowid", (run_id, step, shown)
    )
    return [
        {"call_id": row["call_id"], "purpose": row["purpose"], "request_ref": row["request_ref"], **_call(row)}
        for row in rows
    ]


def _why(conn: sqlite3.Connection, run_id: str, step: int, events: list[sqlite3.Row]) -> Row:
    """Inputs, rules and evidence. For a live model there are no rules to show, and we do not invent any."""
    rules, alternatives, policy = [], [], []
    for entry in journal.of(conn, run_id, f"{run_id}:{step}:model"):
        if entry.phase == "result":
            rules, alternatives = entry.payload["rules"], entry.payload["alternatives"]
    for event in events:
        if event["type"] == "phase.gate":
            payload = blobs.get_json(conn, event["payload_ref"])
            policy += [{**rule, "op_id": payload["op_id"]} for rule in payload["policy"]]
            alternatives += [
                {"action": f"{payload['tool']} now", "rejected_because": rule["because"]}
                for rule in payload["policy"]
                if rule["verdict"] != "allow"
            ]
    return {"rules_matched": rules, "policy": policy, "alternatives": alternatives}


def _ops(conn: sqlite3.Connection, run_id: str, step: int, events: list[sqlite3.Row]) -> list[Row]:
    replayed = set()
    for event in events:
        if event["status"] == "skipped" and event["type"] == "phase.result":
            replayed.add(blobs.get_json(conn, event["payload_ref"])["op_id"])
    ops: dict[str, Row] = {}
    rows = conn.execute(
        "SELECT * FROM journal WHERE run_id = ? AND step = ? AND kind = 'tool' ORDER BY seq", (run_id, step)
    )
    for row in rows:
        payload = blobs.get_json(conn, row["payload_ref"])
        closed = "result" in payload
        ops[row["op_id"]] = {
            "op_id": row["op_id"],
            "tool": row["tool"],
            "args": payload["args"],
            "phase": row["phase"],
            "replayed": row["op_id"] in replayed,
            "how": payload.get("how"),
            "result_ref": row["payload_ref"] if closed else None,
            "result_text": payload["result"]["text"] if closed else None,
            "world_rows": payload["result"]["data"].get("world", []) if closed else [],
        }
    return list(ops.values())


def _saved(conn: sqlite3.Connection, run_id: str, step: int, events: list[sqlite3.Row]) -> list[Row]:
    """What was on record before the step and after it, from two folds of the same journal."""
    entries = journal.read(conn, run_id)
    before = fold(e for e in entries if e.step < step)
    after = fold(e for e in entries if e.step <= step)
    out = [
        _change("pinned", key, before.pinned.get(key, {}).get("text"), pin["text"])
        for key, pin in after.pinned.items()
        if before.pinned.get(key, {}).get("text") != pin["text"]
    ]
    for name in ("plan", "idle_steps", "nudges", "repairs"):
        old, new = getattr(before, name), getattr(after, name)
        if old != new:
            out.append(_change("state", name, old, new))
    out.append(_change("run", "budget_used", round(before.cost, 6), round(after.cost, 6)))
    out += [_change("summary", s.id, None, s.text) for s in after.summaries[len(before.summaries) :]]
    count = [sum(e.step < step for e in entries), sum(e.step <= step for e in entries)]
    out.append(_change("journal", "entries", *count))
    first, last = events[0]["seq"], events[-1]["seq"]
    for row in conn.execute(
        "SELECT id, source FROM evidence WHERE run_id = ? AND origin_event BETWEEN ? AND ?", (run_id, first, last)
    ):
        out.append(_change("evidence", row["id"], None, row["source"]))
    for row in conn.execute("SELECT * FROM approval WHERE run_id = ? AND op_id LIKE ?", (run_id, f"{run_id}:{step}:%")):
        out.append(_change("approval", row["id"], None, {"shown": row["shown"], "state": row["state"]}))
    row = conn.execute("SELECT * FROM checkpoint WHERE run_id = ? AND step = ?", (run_id, step)).fetchone()
    if row:
        out.append(
            _change("checkpoint", str(step), None, {"journal_seq": row["journal_seq"], "hash": row["state_hash"]})
        )
    return out


def _change(table: str, key: str, before: Any, after: Any) -> Row:
    return {"table": table, "key": key, "before": before, "after": after}


CONCEPT_OF_BADGE = {
    "crash": "crash", "frozen": "lease", "replayed": "replayed", "unknown": "unknown", "reconciled": "reconcile",
    "compacted": "compaction", "approval": "approval", "denied": "permission", "retried": "retry",
    "circuit": "breaker", "parked": "park", "check failed": "evaluator", "late worker": "fencing",
    "cache broke": "cache", "out of money": "budget", "service fault": "unknown",
}  # fmt: skip


def _concepts(marks: list[str], events: list[sqlite3.Row]) -> list[str]:
    """Only what this step can show. The first two are true of every step."""
    out = [CONCEPT_OF_BADGE[m] for m in marks if m in CONCEPT_OF_BADGE]
    types = {e["type"] for e in events}
    if any(e["type"] == "phase.check" and "STUCK" in e["summary"] for e in events):
        out.append("stuck")
    if any(t.startswith("volume.") for t in types):
        out.append("volume")
    out += [OF_EVENT[e["type"]] for e in events if e["type"] in OF_EVENT]
    out += ["step", "context"]
    return list(dict.fromkeys(out))


def _title(conn: sqlite3.Connection, events: list[sqlite3.Row]) -> str:
    for event in reversed(events):
        if event["type"] == "phase.decide":
            words = event["summary"].removeprefix("Read back, no tokens spent: ")
            return words.split(" It asks for:")[0]
    return events[-1]["summary"]


def _phase(event: sqlite3.Row) -> str | None:
    kind, _, name = event["type"].partition(".")
    return name if kind == "phase" else None


def _status(event: sqlite3.Row) -> str:
    return STATUS.get(event["status"], event["status"])


def _rows(conn: sqlite3.Connection, sql: str, *args: Any) -> list[Row]:
    return [dict(row) for row in conn.execute(sql, args)]
