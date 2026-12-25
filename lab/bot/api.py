"""The bot's part of the HTTP API. See "The bot's view" in docs/ARCHITECTURE.md."""

import json
import sqlite3
from typing import Any

from lab import runs
from lab.bot import chat as chats
from lab.bot import home, items, mailbox, workers
from lab.bot.ctx import Ctx, Refused
from lab.bot.view import bot_view
from lab.db import new_id
from lab.memory import consolidate, notes, store
from lab.memory.tidy_model import tidy_draft
from lab.web import HttpError, Request, Router

router = Router()
AGENTS = tuple(chats.NAMES)  # who has a mailbox


def message(conn: sqlite3.Connection, session_id: str, to: str, text: str) -> dict[str, Any]:
    """The owner writes in the chat. The server sends us here for every agent in AGENTS."""
    ctx = Ctx(conn, runs.get_session(conn, session_id))
    chat = ctx.row("SELECT * FROM chat WHERE session_id=? AND ? IN (agent, run_id)", session_id, to)
    if chat is None:
        raise HttpError(404, f"no chat with {to} in this session")
    say(ctx, chat, text)
    return {"ok": True, "run_id": chat["run_id"]}


def say(ctx: Ctx, chat: dict[str, Any], text: str) -> str:
    mail_id = new_id(ctx.db, "mail")
    ctx.emit("message", "owner", text, {"text": text, "to": chat["agent"], "mail": mail_id})
    mailbox.post(ctx, mail_id, chat["agent"], "owner", "message", text)
    chats.wake_for_mail(ctx)
    return mail_id


def _open(request: Request) -> tuple[Ctx, dict[str, Any], str]:
    """(context, chat, agent). Without a session: the newest one that has this agent."""
    agent = request.params["agent"]
    session_id = request.query.get("session") or request.body.get("session")
    if not session_id:
        row = request.conn.execute(
            "SELECT session_id FROM run WHERE agent=? ORDER BY rowid DESC LIMIT 1", (agent,)
        ).fetchone()
        if row is None:
            raise HttpError(404, f"no session has {agent} yet")
        session_id = row["session_id"]
    ctx = Ctx(request.conn, runs.get_session(request.conn, session_id))
    # The run can exist before its first step. Then the chat is opened here, so that there is something to show.
    for run in runs.in_session(request.conn, session_id):
        if run.agent == agent:
            chats.open_chat(request.conn, ctx.session, run)
            break
    return ctx, chats.of_agent(ctx, agent), agent


def _act(request: Request, action: Any) -> dict[str, Any]:
    ctx, chat, agent = _open(request)
    try:
        action(ctx, chat, agent)
    except Refused as no:
        raise HttpError(409, str(no)) from no
    return bot_view(ctx, agent)


@router.get("/api/bot/:agent")
def show(request: Request) -> dict[str, Any]:
    ctx, _, agent = _open(request)
    return bot_view(ctx, agent)


@router.put("/api/bot/:agent/files")
def edit_file(request: Request) -> dict[str, Any]:
    def action(ctx: Ctx, chat: dict, agent: str) -> None:
        path, text = request.body["path"], request.body["text"]
        if path not in home.FILES:
            raise Refused(f"only {' and '.join(home.FILES)} can be edited here")
        home.write(ctx, chat["id"], chat["home"], path, text, "owner")
        ctx.emit("bot.file_edited", "owner", f"{path} edited on disk; the bot is told with the next message")

    return _act(request, action)


@router.post("/api/bot/:agent/mail")
def post_mail(request: Request) -> dict[str, Any]:
    def action(ctx: Ctx, chat: dict, agent: str) -> None:
        body = request.body
        # Only the owner is trusted as the owner. Any other name is an outsider unless the caller says "tool".
        trust = body.get("trust") or ("owner" if body["from"] == "owner" else "untrusted")
        mail_id = body.get("id") or new_id(ctx.db, "mail")
        mailbox.post(ctx, mail_id, agent, body["from"], body["type"], body["text"], trust)
        chats.wake_for_mail(ctx)

    return _act(request, action)


@router.post("/api/bot/:agent/forget")
def forget(request: Request) -> dict[str, Any]:
    def action(ctx: Ctx, chat: dict, agent: str) -> None:
        if "memory_id" in request.body:
            store.forget(ctx, request.body["memory_id"])
        else:
            notes.forget(ctx, chat["id"], chat["home"], request.body["line"])

    return _act(request, action)


@router.post("/api/bot/:agent/answer")
def answer(request: Request) -> dict[str, Any]:
    def action(ctx: Ctx, chat: dict, agent: str) -> None:
        items.answer(ctx, request.body["item_id"], request.body["question_id"], request.body["answer"], agent)
        items.send_owed_mail(ctx)
        chats.wake_for_mail(ctx)

    return _act(request, action)


@router.post("/api/bot/:agent/start_again")
def start_again(request: Request) -> dict[str, Any]:
    """A new attempt at a task. The old one is replaced, and its late report will be refused."""
    return _act(request, lambda ctx, chat, agent: workers.launch(ctx, request.body["task_id"]))


@router.post("/api/bot/:agent/tidy")
def tidy(request: Request) -> dict[str, Any]:
    def action(ctx: Ctx, chat: dict, agent: str) -> None:
        tidy_id = consolidate.draft(ctx, chat["id"], chat["home"], tidy_draft)
        consolidate.apply(ctx, tidy_id, chat["home"])

    return _act(request, action)


@router.post("/api/bot/:agent/compact")
def compact(request: Request) -> dict[str, Any]:
    """Ask for a real compaction. The engine does it at a step boundary; then our hook forgets the receipts."""

    return _act(request, lambda ctx, chat, agent: ask_compaction(ctx, chat))


def ask_compaction(ctx: Ctx, chat: dict[str, Any]) -> None:
    run = runs.get(ctx.db, chat["run_id"])
    settings = run.settings | {"compact_at_step": run.step + 1 if run.state == "running" else run.step}
    # No new version: this is a wish, not a claim on the run, and must not make its worker stop.
    ctx.db.execute("UPDATE run SET settings_json=? WHERE id=?", (json.dumps(settings), run.id))
    ctx.emit("bot.compaction_asked", "owner", "Compact at the next step boundary")
