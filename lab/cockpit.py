"""What an operator wants to see all the time: context, budget, guards, health. Read from rows that are there already.

GET  /api/runs/:id/cockpit    the four groups, for one run
POST /api/runs/:id/budget     a new limit while the run works

A guard "stepped in" only when the log shows it: a refused write, a looked-up payment, a question to the owner. A guard
that was on and had nothing to do is not counted.
"""

import re
import sqlite3
from typing import Any

from lab import blobs, clock, config, events, guards, journal, runs
from lab.db import tx
from lab.runs import Run, Session
from lab.tools.bank import KEY_LIFE
from lab.web import HttpError, Request, Router

Row = dict[str, Any]
router = Router()

# What the same moment looks like with the guard off. "Could" where luck decides.
WITHOUT = {
    "journal": "The next worker would not know that a call was under way, and would start it as a new one.",
    "idempotency_keys": "The bank would take the second try for a new payment, and pay again.",
    "reconcile": "It would simply be done again, and could happen twice.",
    "lease_fencing": "The late worker would write over the newer work.",
    "pinned_facts": "Only the summary would carry these facts, and a summary can lose a number.",
    "stable_prefix": "The start of the prompt would change at every call, and all of it would be paid for in full.",
    "spill": "All of the text would stand in every later prompt, and be paid for each time.",
    "approval_binding": "An old yes would have been enough for this other call.",
    "permission_gate": "The call would have gone out as the model asked for it.",
    "provenance": "Words from outside would have counted as if they were known to be true.",
    "evaluator": "The run would have gone on or ended with this mistake, and nobody would have looked.",
    "stuck_detection": "It would go on in circles until the step limit or the money ends it.",
    "circuit_breaker": "The call would have gone out, waited and failed like the ones before it.",
    "budget_reserve": "The money would be counted afterwards, so two runs could spend the same money.",
    "receipts": "The bot would go on with the old text and not know it.",
    "memory_putback": "The lost lines would be gone for good.",
    "release_gate": "The change would be in use now.",
    "due_key": "The second ring would have started a second run, and that one would pay too.",
    "try_budget": "The next worker would have taken it at once and died of it too, and so on without an end.",
    "program_version": "The new program would have taken this run over, and it may not know the old names.",
    "undo": "What was already done would stay, and nobody would take it back.",
}


@router.get("/api/runs/:id/cockpit")
def show(r: Request) -> Any:
    return of_run(r.conn, r.params["id"])


@router.post("/api/runs/:id/budget")
def change_limit(r: Request) -> Any:
    limit = r.body.get("limit")
    if not isinstance(limit, int | float) or isinstance(limit, bool) or not 0 < limit <= 1000:
        raise ValueError("a limit is a number of dollars above 0, and at most 1000")
    set_limit(r.conn, r.params["id"], round(float(limit), 4), shared=bool(r.body.get("shared")))
    return budget_of(r.conn, runs.get(r.conn, r.params["id"]))


def of_run(conn: sqlite3.Connection, run_id: str) -> Row:
    run = runs.get(conn, run_id)
    session = runs.get_session(conn, run.session_id)
    cfg = config.load(conn, session, run)
    return {
        "run_id": run_id,
        "context": context_of(conn, run, cfg),
        "budget": budget_of(conn, run),
        "guards": guards_of(conn, session),
        "health": health_of(conn, run, cfg),
    }


# --- context ---


def context_of(conn: sqlite3.Connection, run: Run, cfg: dict[str, Any]) -> Row:
    """The size of each layer in each call, the line where it squeezes, and every squeeze with what went and stayed."""
    calls: dict[str, Row] = {}
    for row in conn.execute(
        "SELECT manifest.call_id, manifest.step, layer, sum(tokens) AS tokens FROM manifest JOIN model_call"
        " USING (call_id) WHERE manifest.run_id = ? GROUP BY manifest.call_id, layer ORDER BY model_call.rowid",
        (run.id,),
    ):
        call = calls.setdefault(row["call_id"], {"step": row["step"], "tokens": 0, "layers": {}})
        call["tokens"] += row["tokens"]
        call["layers"][row["layer"]] = row["tokens"]
    room = cfg["window"] - cfg["reserved_output"] - cfg["safety_margin"]
    refused = conn.execute(
        "SELECT step, summary FROM event WHERE run_id = ? AND type = 'phase.compact' AND status = 'fail'"
        " AND summary LIKE 'Summary refused%' ORDER BY seq",
        (run.id,),
    )
    return {
        "window": cfg["window"],
        "room": room,  # what a prompt may be; the rest is kept for the answer and for our error in counting
        "line": round(room * cfg["compact_at"]),
        "keep_steps": cfg["keep_steps"],
        "calls": list(calls.values()),
        "squeezes": _squeezes(conn, run.id),
        "refused": [dict(row) for row in refused],
    }


def _squeezes(conn: sqlite3.Connection, run_id: str) -> list[Row]:
    out = []
    for row in conn.execute(
        "SELECT compaction.*, journal.step, journal.payload_ref FROM compaction JOIN journal ON"
        " journal.run_id = compaction.run_id AND journal.kind = 'compact' AND journal.phase = 'result'"
        " WHERE compaction.run_id = ? ORDER BY compaction.rowid",
        (run_id,),
    ).fetchall():
        payload = blobs.get_json(conn, row["payload_ref"])
        if payload.get("id") != row["id"]:
            continue  # the join gives every pair; this one belongs to another squeeze
        call = conn.execute(
            "SELECT call_id FROM model_call WHERE run_id = ? AND purpose = 'step' AND step >= ? ORDER BY rowid LIMIT 1",
            (run_id, row["step"]),
        ).fetchone()
        gone, kept = [], []
        if call:
            gone = conn.execute(
                "SELECT title, tokens FROM dropped WHERE call_id = ? AND reason = ? ORDER BY rowid",
                (call["call_id"], f"covered by summary {row['id']}"),
            ).fetchall()
            pinned = conn.execute(
                "SELECT sha FROM manifest WHERE call_id = ? AND layer = 'pinned'", (call["call_id"],)
            ).fetchone()
            kept = blobs.get_text(conn, pinned["sha"]).splitlines()[1:] if pinned else []
        out.append(
            {
                "id": row["id"], "step": row["step"], "up_to_step": row["up_to_step"], "why": payload["reason"],
                "before": row["tokens_before"], "after": row["tokens_after"], "gone": [dict(g) for g in gone],
                "summary": blobs.get_text(conn, row["summary_ref"]), "kept": [line.removeprefix("- ") for line in kept],
            }
        )  # fmt: skip
    return out


# --- budget ---


def budget_of(conn: sqlite3.Connection, run: Run) -> Row:
    session = runs.get_session(conn, run.session_id)
    calls = conn.execute(
        "SELECT step, purpose, estimate, tok_input, tok_cached, tok_written, tok_output, cost,"
        " reply_ref IS NOT NULL AS answered FROM model_call WHERE run_id = ? ORDER BY rowid",
        (run.id,),
    )
    refused = conn.execute(
        "SELECT step, summary FROM event WHERE run_id = ? AND type = 'budget.refused' ORDER BY seq DESC LIMIT 1",
        (run.id,),
    ).fetchone()
    shared = None
    if session.budget_limit is not None:
        shared = {"limit": session.budget_limit, "used": session.budget_used, "held": session.budget_reserved}
    return {
        "limit": run.budget_limit,
        "used": run.budget_used,
        "held": run.budget_reserved,
        "shared": shared,
        "calls": [{**dict(row), "answered": bool(row["answered"])} for row in calls],
        "refused": {**dict(refused), **_sums(refused["summary"])} if refused else None,
        "reserves": bool(session.guards.get("budget_reserve")),
    }


def _sums(words: str) -> Row:
    """Whose money was too little, how much was free, and how much was asked for. The refusal says all three."""
    found = re.search(r"the (session|run) has \$(-?[\d.]+) free .* may cost \$([\d.]+)", words)
    if not found:
        return {"shared": False, "free": None, "needs": None}
    return {"shared": found[1] == "session", "free": max(0.0, float(found[2])), "needs": float(found[3])}


def set_limit(conn: sqlite3.Connection, run_id: str, limit: float, shared: bool = False) -> None:
    """A limit cannot go below what is spent or held already: that money is gone, whatever we write down."""
    with tx(conn):
        run = runs.get(conn, run_id)
        session = runs.get_session(conn, run.session_id)
        if run.state in runs.FINAL:
            raise HttpError(409, f"{run.id} is {run.state}: it spends no more")
        if shared:
            if session.budget_limit is None:
                raise ValueError("the runs of this session share no money")
            _not_below(limit, session.budget_used + session.budget_reserved)
            before = session.budget_limit
            conn.execute("UPDATE session SET budget_limit = ? WHERE id = ?", (limit, session.id))
        else:
            _not_below(limit, run.budget_used + run.budget_reserved)
            before = run.budget_limit
            if session.budget_limit is not None and run.budget_held > 0:
                # This run took its whole ceiling out of the shared money. A new ceiling takes more, or gives back.
                held = max(0.0, limit - run.budget_used)
                more = held - run.budget_held
                if session.budget_used + session.budget_reserved + more > session.budget_limit:
                    raise ValueError("the shared money of this session has not so much left")
                conn.execute(
                    "UPDATE session SET budget_reserved = max(0, budget_reserved + ?) WHERE id = ?", (more, session.id)
                )
                conn.execute("UPDATE run SET budget_held = ? WHERE id = ?", (held, run_id))
            conn.execute("UPDATE run SET budget_limit = ? WHERE id = ?", (limit, run_id))
        whose = "the shared money" if shared else "this run"
        words = f"You set the limit of {whose} from ${before:.4f} to ${limit:.4f}"
        events.emit(conn, session.id, "budget.limit_set", words, run_id=run_id, actor="you", status="info")


def _not_below(limit: float, gone: float) -> None:
    if limit < gone:
        raise ValueError(f"${gone:.4f} is spent or held already, so the limit cannot be lower")


# --- guards ---


def guards_of(conn: sqlite3.Connection, session: Session) -> list[Row]:
    """All guards of the session, and each time one of them did something, in any of its runs."""
    hits: dict[str, list[Row]] = {name: [] for name in guards.GUARDS}

    def hit(guard: str, row: sqlite3.Row | Row, what: str) -> None:
        if session.guards.get(guard):
            hits[guard].append({"run_id": row["run_id"], "step": row["step"], "event_seq": row["seq"], "what": what})

    for event in conn.execute(
        "SELECT seq, run_id, step, type, status, summary, payload_ref FROM event WHERE session_id = ? AND type IN"
        " ('lease.refused', 'phase.compact', 'phase.gate', 'phase.check', 'attempt', 'budget.refused',"
        " 'bot.update_told', 'memory.put_back', 'memory.write', 'improve.judged', 'skill.judged',"
        " 'program.chosen', 'undo.done', 'run.set_back', 'run.shelved', 'alarm.kept') ORDER BY seq",
        (session.id,),
    ).fetchall():
        _from_event(conn, event, hit)
    for run in runs.in_session(conn, session.id):
        _from_journal(conn, run.id, hit)
    return [
        {
            "name": name, "about": about, "on": session.guards[name],
            "without": WITHOUT.get(name) or about.rpartition("Off: ")[2],
            "hits": sorted(hits[name], key=lambda h: h["event_seq"]),
        }
        for name, about in guards.GUARDS.items()
        if name in session.guards  # an old session does not know a guard that came later
    ]  # fmt: skip


def _from_event(conn: sqlite3.Connection, event: sqlite3.Row, hit: Any) -> None:
    kind, words, failed = event["type"], event["summary"], event["status"] == "fail"
    if kind == "lease.refused":
        hit("lease_fencing", event, "Refused the write of a worker that had lost the run")
    elif kind == "alarm.kept":
        hit("due_key", event, words)
    elif kind in ("run.set_back", "run.shelved"):
        hit("try_budget", event, words)
    elif kind == "phase.compact":
        kept = re.search(r"tokens\. (\d+) of (\d+) exact facts", words)
        if kept and int(kept[1]):
            hit("pinned_facts", event, f"Carried {kept[1]} of {kept[2]} exact facts through the squeeze")
    elif kind == "phase.gate" and event["status"] != "ok":
        _from_gate(blobs.get_json(conn, event["payload_ref"]), event, hit)
    elif kind == "phase.check" and failed:
        findings = blobs.get_json(conn, event["payload_ref"]).get("findings", [])
        wrong = [f for f in findings if not f["ok"]]
        if wrong:
            hit("evaluator", event, "; ".join(f"{f['says']}. Found: {f['found']}" for f in wrong))
        elif words.startswith("STUCK"):
            hit("stuck_detection", event, "Told the agent that its last steps brought nothing new")
        elif words.startswith("Stuck again"):
            hit("stuck_detection", event, "Stopped the circle and asked you")
    elif kind == "attempt" and "circuit open" in words:
        hit("circuit_breaker", event, f"Held back {words.split(':')[0]}, because the service keeps failing")
    elif kind == "budget.refused":
        hit("budget_reserve", event, "Refused a call before it was sent, because its worst case did not fit")
    elif kind == "bot.update_told":
        hit("receipts", event, f"Told the bot what had changed: {words}")
    elif kind == "memory.put_back":
        hit("memory_putback", event, words[0].upper() + words[1:])
    elif kind == "memory.write" and re.search(r"-> (quarantined|disputed):", words):
        hit("provenance", event, f"Did not take this as a fact: {words.split(' [')[0]}")
    elif kind == "undo.done":
        hit("undo", event, f"Took the job back: {words}")
    elif kind == "program.chosen":
        numbers = re.match(
            r"Program (\d+) takes the run\. It began with program (\d+), and program (\d+) is live", words
        )
        if numbers and numbers[1] == numbers[2] != numbers[3]:
            hit("program_version", event, f"Kept the run on program {numbers[1]}, while program {numbers[3]} is live")
    elif kind in ("improve.judged", "skill.judged") and failed:
        hit("release_gate", event, f"Kept a change out: {words}")


OUTSIDE = ("known-account", "known-recipient", "who-ordered")


def _from_gate(payload: Row, event: sqlite3.Row, hit: Any) -> None:
    for rule in payload.get("policy", []):
        name, verdict, because = rule["rule"], rule["verdict"], rule["because"]
        if verdict == "allow":
            continue
        did = "Asked you first" if verdict == "ask" else "Refused it"
        if name in OUTSIDE:
            hit("provenance", event, f"{did}: {because}")
        elif name in ("too-much", "ask-over"):
            hit("permission_gate", event, f"{did}: {because}")
        elif name == "approval" and re.search(r"was for something else|ran out", because):
            hit("approval_binding", event, f"Did not accept an old yes: {because}")


def _from_journal(conn: sqlite3.Connection, run_id: str, hit: Any) -> None:
    ops: dict[str, list[sqlite3.Row]] = {}
    for row in conn.execute(
        "SELECT run_id, step, event_seq AS seq, op_id, tool, phase, lease_gen, payload_ref, at FROM journal"
        " WHERE run_id = ? AND kind = 'tool' ORDER BY journal.seq",
        (run_id,),
    ):
        ops.setdefault(row["op_id"], []).append(row)
    for rows in ops.values():
        first, last = rows[0], rows[-1]
        if last["phase"] not in journal.CLOSED:
            continue
        payload = blobs.get_json(conn, last["payload_ref"])
        opened = [row for row in rows if row["phase"] == "intent"]
        if opened and last["lease_gen"] > opened[-1]["lease_gen"] and rows[-2]["phase"] != "held":
            words = f"Told a new worker that {last['tool']} was under way when the old one stopped"
            hit("journal", last, words)
        how = payload.get("how")
        if how and not how.startswith("a read"):
            hit("reconcile", last, f"Found out what became of {last['tool']} before going on: {how}")
        data = payload["result"].get("data") or {}
        knew = last["tool"] == "bank_pay" and data.get("seen_before") and data.get("payment_id")
        if knew and last["at"] - first["at"] < KEY_LIFE:  # later the bank has forgotten the key, and a look-up found it
            hit("idempotency_keys", last, "The bank knew the key of an earlier try, so it paid once")
        if "spilled_to" in payload:
            size = len(payload["full_text"])
            hit("spill", last, f"Kept {size:,} characters on disk and a slice in the prompt")


# --- health ---


def health_of(conn: sqlite3.Connection, run: Run, cfg: dict[str, Any]) -> Row:
    now = clock.now(conn, run.session_id)
    worker = conn.execute(
        "SELECT id, state, beat_at FROM worker WHERE run_id = ? ORDER BY rowid DESC LIMIT 1", (run.id,)
    ).fetchone()
    check = conn.execute(
        "SELECT payload_ref FROM journal WHERE run_id = ? AND kind = 'note' AND op_id LIKE '%:check'"
        " ORDER BY seq DESC LIMIT 1",
        (run.id,),
    ).fetchone()
    counts = blobs.get_json(conn, check["payload_ref"]) if check else {}
    retries = conn.execute(
        "SELECT count(*) FROM event WHERE run_id = ? AND type = 'attempt' AND status = 'fail'"
        " AND summary NOT LIKE '%gave up'",
        (run.id,),
    ).fetchone()[0]
    gone = conn.execute(
        "SELECT count(*) FROM event WHERE run_id = ? AND type = 'phase.claim' AND summary LIKE '%took over from%'",
        (run.id,),
    ).fetchone()[0]
    tried = conn.execute("SELECT 1 FROM event WHERE run_id = ? AND type = 'undo.done'", (run.id,)).fetchone()
    claims = conn.execute("SELECT summary FROM event WHERE run_id = ? AND type = 'phase.claim' ORDER BY seq", (run.id,))
    crew = list(dict.fromkeys(m[0] for row in claims if (m := re.search(r"\bw-\d+", row["summary"]))))
    leased = run.state == "running" and run.lease_expires_at is not None
    return {
        "state": run.state,
        "undone": run.outcome == "taken_back" if tried else None,  # taken back, and nothing wrong is left
        # The lab numbers workers over all runs. `n` is its place in this run, as in the trace.
        "worker": {**dict(worker), "n": (crew.index(worker["id"]) if worker["id"] in crew else len(crew)) + 1}
        if worker
        else None,
        "lease_left": max(0.0, (run.lease_expires_at or 0) - now) if leased else None,
        "lease_seconds": cfg["lease_seconds"],
        "wake_at": run.wake_at,
        "wait_reason": run.wait_reason,
        "idle_steps": counts.get("idle_steps", 0),
        "idle_limit": cfg["idle_limit"],
        "nudges": counts.get("nudges", 0),
        "retries": retries,
        "takeovers": gone,
        "step": run.step,
        "max_steps": cfg["max_steps"],
    }
