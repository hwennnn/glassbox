"""BotView: everything about one bot as one JSON value. Reads rows and files; changes nothing."""

import json
from typing import Any

from lab.bot import chat as chats
from lab.bot import home, items, mailbox, receipts
from lab.bot.ctx import Ctx, sha
from lab.context import tokens
from lab.memory import store


def bot_view(ctx: Ctx, agent: str) -> dict[str, Any]:
    chat = chats.of_agent(ctx, agent)
    disk = chats.on_disk(chat)
    return {
        "agent": agent,
        "name": chat["name"],
        "session_id": ctx.session_id,
        "chat_id": chat["id"],
        "run_id": chat["run_id"],
        "at_sim": ctx.now(),
        "launch": _launch(ctx, chat),
        "files": [_file(ctx, chat, path) for path in _paths(ctx, chat)],
        "holds": _holds(ctx, chat, disk),
        "context_gen": chat["context_gen"],
        "next_update": [
            {"key": update.key, "title": update.title, "why": update.why, "text": update.text}
            for update in receipts.updates(ctx, chat["id"], disk)
        ],
        "mailbox": _mailbox(ctx, chat),
        "sends": ctx.rows(
            'SELECT id, to_addr AS "to", text, state, why, at, run_id, step FROM send WHERE chat_id=? ORDER BY rowid',
            chat["id"],
        ),
        "items": [_item(ctx, item) for item in items.all_items(ctx)],
        "tasks": _tasks(ctx),
        "triggers": _triggers(ctx, agent),
        "memory": {
            "facts": [_fact(fact) for fact in store.all_facts(ctx)],
            "recalls": _recalls(ctx),
            "tidy_ups": _tidy(ctx, chat),
        },
    }


def _launch(ctx: Ctx, chat: dict) -> dict | None:
    if not chat["launch_ref"]:
        return None
    parts = json.loads(chat["launch_json"])
    return {
        "prompt_ref": chat["launch_ref"],
        "sha": chat["launch_ref"],
        "at": chat["created_at"],
        "parts": [part | {"tokens": tokens.count(part["text"])} for part in parts],
    }


def _paths(ctx: Ctx, chat: dict) -> list[str]:
    seen = ctx.rows("SELECT path FROM home_version WHERE chat_id=? GROUP BY path ORDER BY MIN(id)", chat["id"])
    return [row["path"] for row in seen]


def _file(ctx: Ctx, chat: dict, path: str) -> dict:
    text, last = home.read(chat["home"], path), home.last_version(ctx, chat["id"], path) or {}
    lines = len(text.splitlines())
    known = last.get("hash") == sha(text)
    return {
        "path": path,
        "text": text,
        "sha": sha(text),
        "lines": lines,
        "loaded_lines": min(lines, home.MEMORY_LINES_LOADED) if path == "MEMORY.md" else lines,
        "changed_by": last.get("by", "start") if known else "bot",  # not in the record yet: the turn is still open
        "changed_at": last.get("at", ctx.now()) if known else ctx.now(),
    }


def _holds(ctx: Ctx, chat: dict, disk: dict[str, str]) -> list[dict]:
    held = receipts.held(ctx, chat["id"])
    found = []
    for key, text in disk.items():
        receipt = held.get(key)
        state = "unknown" if receipt is None else ("same" if receipt["hash"] == sha(text) else "stale")
        found.append(
            {
                "key": key,
                "title": receipts.TITLES[key],
                "disk_sha": sha(text),
                "held_sha": receipt["hash"] if receipt else None,
                "state": state,
                "told_by": receipt["told_by"] if receipt else None,
                "told_at": receipt["at"] if receipt else None,
                "held_text": ctx.get(receipt["text_ref"]) if receipt else None,
            }
        )
    return found


def _mailbox(ctx: Ctx, chat: dict) -> dict:
    deliveries = ctx.rows(
        "SELECT * FROM delivery WHERE session_id=? AND to_addr=? ORDER BY rowid", ctx.session_id, chat["agent"]
    )
    times = {row["id"]: row["times"] for row in deliveries}
    mail = ctx.rows("SELECT * FROM mail WHERE session_id=? AND to_addr=? ORDER BY rowid", ctx.session_id, chat["agent"])
    return {
        "reader_gen": chat["reader_gen"],
        "mail": [
            {
                "id": row["id"],
                "from": row["from_addr"],
                "type": row["type"],
                "text": ctx.get(row["body_ref"]),
                "trust": row["trust"],
                "state": row["state"],
                "delivery_id": row["delivery_id"],
                "times_handed": times.get(row["delivery_id"], 0),
                "at": row["at"],
                "wakes_at": row["at"] + (mailbox.FYI_WAIT if row["type"] == "fyi" else 0),
                "because": row["because"],
            }
            for row in mail
        ],
        "deliveries": [
            {
                "id": row["id"],
                "reader_gen": row["reader_gen"],
                "state": row["state"],
                "mail_ids": [one["id"] for one in mail if one["delivery_id"] == row["id"]],
                "handed_at": row["handed_at"],
                "times": row["times"],
            }
            for row in deliveries
        ],
    }


def _item(ctx: Ctx, item: dict) -> dict:
    events = ctx.rows("SELECT id, kind, actor, data, mail, at FROM item_event WHERE item_id=? ORDER BY id", item["id"])
    return {
        "id": item["id"],
        "title": item["title"],
        "done_means": item["done_means"],
        "version": item["version"],
        "status": item["status"],
        "nothing_running": items.nothing_running(ctx, item),
        "facts": items.live_work(ctx, item["id"]),
        "question": item["question"],
        "events": [event | {"data": json.loads(event["data"])} for event in events],
    }


def _tasks(ctx: Ctx) -> list[dict]:
    return [
        {
            **task,
            "dispatches": ctx.rows(
                "SELECT id, attempt, worker, run_id, state, outcome, at, ended_at FROM dispatch "
                "WHERE task_id=? ORDER BY attempt",
                task["id"],
            ),
            "refused": ctx.rows(
                "SELECT dispatch_id, why, at FROM dispatch_refusal WHERE task_id=? ORDER BY id", task["id"]
            ),
        }
        for task in ctx.rows(
            "SELECT id, title, state, item_id FROM task WHERE session_id=? ORDER BY rowid", ctx.session_id
        )
    ]


def _triggers(ctx: Ctx, agent: str) -> list[dict]:
    return [
        {
            "id": row["id"],
            "kind": row["kind"],
            "title": row["title"],
            "spec": json.loads(row["spec_json"]),
            "next_at": row["next_at"],
            "state": row["state"],
            "firings": ctx.rows(
                "SELECT at, outcome, note FROM trigger_firing WHERE trigger_id=? ORDER BY id DESC LIMIT 50", row["id"]
            )[::-1],
        }
        for row in ctx.rows(
            'SELECT * FROM "trigger" WHERE session_id=? AND agent=? ORDER BY rowid', ctx.session_id, agent
        )
    ]


FACT = (
    "id", "scope", "key", "value", "trust", "source_event", "source", "valid_from", "expires_at", "superseded_by",
    "state", "decided_by", "derived_from",
)  # fmt: skip
RECALL = ("memory_id", "key", "value", "trust", "score", "matched", "because")


def _fact(fact: dict) -> dict:
    return {name: fact[name] for name in FACT}


def _recalls(ctx: Ctx) -> list[dict]:
    rows = ctx.rows("SELECT * FROM memory_recall WHERE session_id=? ORDER BY id DESC LIMIT 50", ctx.session_id)
    return [
        {
            "at": row["at"],
            "run_id": row["run_id"],
            "step": row["step"],
            "query": row["query"],
            "hits": [{name: hit[name] for name in RECALL} for hit in json.loads(row["hits_json"])],
            "rejected": [{name: hit[name] for name in RECALL} for hit in json.loads(row["rejected_json"])],
        }
        for row in rows
    ]


def _tidy(ctx: Ctx, chat: dict) -> list[dict]:
    found = []
    for row in ctx.rows("SELECT * FROM tidy_up WHERE chat_id=? ORDER BY rowid", chat["id"]):
        draft = json.loads(row["draft_json"])
        diff = [f"- {line}" for line in draft["remove"]] + [f"+ {new['line']}" for new in draft["add"]]
        checks = json.loads(row["checks_json"])
        run = ctx.row(
            "SELECT id, budget_used FROM run WHERE json_extract(settings_json, '$.tidy')=? ORDER BY rowid", row["id"]
        )
        found.append(
            {name: row[name] for name in ("id", "at", "state", "why")}
            | {"diff": diff, "checks": checks}
            | {"run_id": run["id"] if run else None, "cost": round(run["budget_used"], 6) if run else 0.0}
        )
    return found
