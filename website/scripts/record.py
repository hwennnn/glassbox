"""Record only the numbered, fictional lessons. Run as python3 -m website.scripts.record from the repo root."""

import gzip
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from unittest.mock import patch

from lab import blobs, clock, cockpit, detail, events, runs
from lab.bot.ctx import Ctx
from lab.bot.view import bot_view
from lab.concepts import page
from lab.heal import breaker
from lab.lessons.base import every, start
from lab.lessons.play import Play
from lab.supervisor import Supervisor

SITE = Path(__file__).resolve().parents[1]
OUTPUT = SITE / "build" / "recordings"
# A new column in a lab table must never become a new field on the site.
RUN = (
    "id session_id agent goal state step version lease_owner lease_gen lease_expires_at pause_mode "
    "budget_limit budget_reserved budget_used wake_at wait_reason outcome config_version parent_run_id "
    "forked_at_step created_at"
)
EVENT = "seq session_id run_id step type actor status summary at_sim"
BAD = re.compile(
    r"(?i)/Users/|/home/|/private/|/tmp/|\b[a-z]:\\\\|https?://|file://|localhost|127\.0\.0\.1|"
    r"BEGIN [A-Z ]*PRIVATE KEY|\bbearer\s+|\b(?:sk-|ghp_|github_pat_|xox[baprs]-|AKIA)[\w-]{8,}|"
    r"\b(?:authorization|api[_-]?key|password|access[_-]?token|secret[_-]?key)\b|"
    r"\bGLASSBOX_(?!(rules|alternatives)\b)\w+|Traceback \(most recent"
)


def pick(row, names):
    return {name: row[name] for name in names.split()}


def rows(items, names):
    return [pick(item, names) for item in items]


ADDRESSES = [
    "accounts@dockside.example",
    "billing@lantern-press.example",
    "billing@northquay.example",
    "deals@cheapboxes.example",
    "desk@harbourstreet.example",
    "hello@tidewater.example",
    "invoices@lanternpress.example",
    "owner@harbourstreet.example",
    "records@dockside-billing.example",
    "accounts@dock",
]


def checked(value):
    text = blobs.canonical(value)
    # Step titles sometimes cut off in the middle of a fictional address.
    addresses = re.findall(r"[\w.+-]+@[\w.-]+", text.replace("\\n", " "))
    if BAD.search(text) or any(a.rstrip(".") not in ADDRESSES for a in addresses):
        raise ValueError("Private path, address, credential or endpoint in recording")
    return text.encode()


def world(game, now):
    w = game.world()
    return {
        "bank": {
            "account": rows(w["account"], "balance"),
            "payments": rows(w["payment"], "id op_id at payee iban amount reference"),
        },
        "mail": rows(w["outbox"], "id op_id at recipient subject body reference"),
        "texts": rows(w["text"], "id op_id at recipient body"),
        "orders": rows(w["orders"], "id op_id at title status version"),
        "inbox": rows((m for m in w["inbox"] if m["arrives_at"] <= now), "id sender subject arrives_at"),
        "documents": rows(w["document"], "id title body"),
        "breakers": rows(breaker.states(game.conn, game.session_id), "service state"),
    }


def run_summary(db, run):
    data = detail.run_page(db, run.id)
    return {
        **pick(data, RUN),
        "worker": pick(data["worker"], "id state") if data["worker"] else None,
        "approvals": rows(
            data["approvals"], "id run_id op_id kind args args_hash shown state answer decided_by expires_at created_at"
        ),
        "steps": rows(data["steps"], "step title at_sim phases badges cost"),
    }


def step(db, run_id, number, texts):
    d = detail.step_detail(db, run_id, number)
    out = pick(d, "run_id step title at_sim config_version badges")
    out["phases"] = rows(d["phases"], "name event_seq ms_sim status summary")
    out["ops"] = rows(d["ops"], "op_id tool args phase replayed how result_text world_rows")
    for op in out["ops"]:
        if set(op["args"]) - {
            "items",
            "mail_id",
            "document_id",
            "amount",
            "iban",
            "payee",
            "reference",
            "line",
            "path",
            "body",
            "subject",
            "to",
            "order_id",
            "hours",
            "mail_from",
            "reason",
            "expect_version",
            "status",
            "report",
            "question",
            "query",
            "text",
            "goal",
            "item_id",
            "title",
            "version",
            "task_id",
            "options",
            "key",
            "value",
            "name",
            "steps",
            "slices",
            "lines",
            "note",
            "contract",
            "item",
            "van_id",
        }:
            raise ValueError("Unreviewed tool argument")
        op["result_ref"] = None
    out["saved"] = rows(d["saved"], "table key before after")
    out["concepts"] = rows(d["concepts"], "id title one_line doc code")
    out["why"] = {
        "rules_matched": rows(d["why"]["rules_matched"], "id text from_block"),
        "policy": rows(d["why"]["policy"], "rule verdict because"),
        "alternatives": rows(d["why"]["alternatives"], "action rejected_because"),
    }
    out["other_calls"] = rows(d["other_calls"], "call_id purpose tokens cost")
    for other in out["other_calls"]:
        other["reply_ref"] = None
    out["call"] = out["context"] = None
    if d["call"]:
        call = d["call"]
        out["call"] = pick(call, "mode model reply_ref tokens cost")
        texts[call["reply_ref"]] = blobs.get_text(db, call["reply_ref"])
    if c := d["context"]:
        out["context"] = pick(c, "call_id request_ref window reserved_output ceiling estimate broke_at_block broke_why")
        common = "layer title reason origin_event tokens"
        out["context"]["blocks"] = rows(c["blocks"], common + " no cache changed text_ref")
        out["context"]["dropped"] = rows(c["dropped"], common)
        # Only these references, never all blobs, files, tool payloads or the improvement gate's held-out cases.
        for ref in [c["request_ref"], *(b["text_ref"] for b in c["blocks"])]:
            texts[ref] = blobs.get_text(db, ref)
        request = json.loads(texts[c["request_ref"]])
        if set(request) != {"messages", "tools", "seed", "model", "max_tokens"} or request["model"] != "sim":
            raise ValueError("Unexpected prompt format or model")
    return out


def instruments(db, run):
    data = cockpit.of_run(db, run.id)
    health = pick(
        data["health"],
        "state undone lease_left lease_seconds wake_at wait_reason idle_steps idle_limit "
        "nudges retries takeovers step max_steps",
    )
    worker = data["health"]["worker"]
    health["worker"] = {**pick(worker, "id n state"), "beat_at": None} if worker else None
    return {
        "run_id": run.id,
        "health": health,
        "context": pick(data["context"], "window room line keep_steps calls squeezes refused"),
        "budget": pick(data["budget"], "limit used held shared calls refused reserves"),
    }


def snapshot(game):
    db, sid = game.conn, game.session_id
    session = runs.get_session(db, sid)
    if (
        session.model != "sim"
        or db.execute("SELECT 1 FROM model_call WHERE mode != 'sim' OR model != 'sim'").fetchone()
    ):
        raise ValueError("Only simulations can be recorded")
    now = clock.now(db, sid)
    log = []
    while batch := events.after(db, sid, log[-1]["seq"] if log else 0):
        for event in batch:
            event["summary"] = re.sub(r", process \d+", "", event["summary"])
            log.append(pick(event, EVENT))
    summary = {
        "session": {**pick(vars(session), "lesson id guards model budget_limit"), "clock": {"now": now}},
        "events": log,
        "world": world(game, now),
        "guards": rows(cockpit.guards_of(db, session), "name on about without hits"),
        "runs": [],
    }
    details = {}
    for run in runs.in_session(db, sid):
        row = run_summary(db, run)
        summary["runs"].append(row)
        texts = {}
        steps = [step(db, run.id, s["step"], texts) for s in row["steps"]]
        details[run.id] = {"steps": steps, "texts": texts, "cockpit": instruments(db, run)}
    if session.lesson == 15:
        files = bot_view(Ctx(db, session), summary["runs"][0]["agent"])["files"]
        asked = [m[1] for e in log if (m := re.fullmatch(r"Write down: (.+?)\.?", e["summary"]))]
        summary["notes"] = [note for note in asked if any(note in f["text"] for f in files)]
    if session.lesson == 16:
        summary["judged"] = rows(db.execute("SELECT title, state FROM candidate ORDER BY rowid"), "title state")
    if not any(run["steps"] for run in summary["runs"]):
        raise ValueError("No trace")
    return {"summary": summary, **details}


def record(lesson, variant):
    # The service binds its own ephemeral loopback port and records it in this new database.
    with (
        tempfile.TemporaryDirectory(prefix="lesson-") as folder,
        patch.dict(os.environ, {"GLASSBOX_DATA": folder, "PATH": os.defpath, "PYTHONHASHSEED": "0"}, clear=True),
    ):
        supervisor = Supervisor(take_turns=True)
        try:
            supervisor.start_services()
            sid, ids = start(supervisor.conn, lesson, model="sim", variant=variant)
            game = Play(supervisor, lesson, sid, ids)
            game.run()
            return snapshot(game)
        finally:
            supervisor.stop()


SETTINGS = {
    "learns",
    "lease_seconds",
    "handover",
    "helpers_write",
    "helper_budget",
    "skills_in_full",
    "gate_noise",
    "one_head",
    "window",
    "skill_lines",
    "check_digests",
    "patched",
    "kill_reply",
    "router",
    "missed",
}


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    catalog, review = [], {}
    for lesson in every():
        data = lesson.as_json()
        if any(set(v["settings"]) - SETTINGS for v in data["variants"]):
            raise ValueError("Unreviewed lesson setting")
        catalog.append(
            {
                **pick(data, "number title question"),
                "page": page(lesson.number),
                "variants": rows(data["variants"], "name guards_off settings"),
            }
        )
        for i, variant in enumerate(lesson.variants, 1):
            key = f"{lesson.number}-{i}"
            print(f"Recording {key}", flush=True)
            raw = checked(record(lesson, variant))
            review[key] = hashlib.sha256(raw).hexdigest()
            (OUTPUT / f"{key}.json.gz").write_bytes(gzip.compress(raw, mtime=0))
    review["lessons"] = hashlib.sha256(checked(catalog)).hexdigest()
    (OUTPUT / "lessons.json").write_bytes(checked(catalog))
    (OUTPUT / "review.json").write_text(json.dumps(review, indent=2) + "\n")


if __name__ == "__main__":
    main()
