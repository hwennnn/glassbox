"""The tools only the bot has. Each is a thin wrapper: the rules live in the modules it calls."""

from typing import Any

from lab.bot import chat as chats
from lab.bot import home, items, sends, triggers, workers
from lab.bot.ctx import Ctx, Refused
from lab.memory import notes, provenance, store
from lab.tools.base import Args, Context, Result, Tool, params
from lab.tools.client import call


def _ctx(ctx: Context) -> Ctx:
    return Ctx(ctx.conn, ctx.session, ctx.run.id, ctx.step)


def _refusable(perform: Any) -> Any:
    """A rule that says no is an answer the model can read, not a crash."""

    def wrapped(ctx: Context, args: Args) -> Result:
        try:
            return perform(ctx, args)
        except Refused as no:
            return Result(f"REFUSED: {no}", ok=False, error="denied")

    return wrapped


# ---- talking --------------------------------------------------------------

# No hours: only mail wakes a chat.
PARK = {"wait": {"mail_from": "", "hours": None, "reason": "the next message"}}


def say(ctx: Context, args: Args) -> Result:
    """Reply through the text service: the chat app of the owner. It takes no key and cannot be asked later.

    So this is the honest case of a reply whose fate can stay unknown.
    """
    bot = _ctx(ctx)
    chat_id = chats.open_chat(ctx.conn, ctx.session, ctx.run)

    def deliver(_: str, text: str) -> str:
        reply = call(ctx, "texts", "send", {"to": args["to"], "body": text}, effect=True)
        if reply.ok:
            return "the chat app took it"
        if not reply.sent or 400 <= reply.status < 500:
            raise sends.Rejected(f"the chat app refused it ({reply.status})")
        raise TimeoutError(f"status {reply.status or 'none'}")

    state = sends.send(bot, ctx.op_id, chat_id, args["to"], args["text"], deliver)
    return _said(ctx, args, state)


def settle_say(ctx: Context, args: Args) -> Result | None:
    """After a crash between intent and result, or after no answer. Our own row says how far we got."""
    bot = _ctx(ctx)
    if bot.row("SELECT 1 FROM send WHERE id=?", ctx.op_id) is None:
        return say(ctx, args)  # the row comes before the send, so without a row nothing was sent
    sends.recover(bot, chats.open_chat(ctx.conn, ctx.session, ctx.run))
    row = bot.row("SELECT state FROM send WHERE id=?", ctx.op_id)
    if row and row["state"] == "unknown":
        # Nobody can find out, and a chat should not stop for it. It is closed as what it is: unknown.
        words = "UNKNOWN: it may or may not have arrived. It is not sent again by itself."
        return Result(words, {**PARK, "send": ctx.op_id, "state": "unknown"}, ok=False, error="permanent", then="park")
    return _said(ctx, args, row["state"] if row else "rejected")


def _said(ctx: Context, args: Args, state: str) -> Result:
    data = {**PARK, "send": ctx.op_id, "state": state}
    if state == "accepted":
        said = {"text": args["text"], "to": args["to"], "send": ctx.op_id}
        _ctx(ctx).emit("message", "bot", args["text"][:120], said)
        return Result("SENT.", data, then="park")
    if state == "silent":
        return Result("SILENT: nothing was sent.", data, then="park")
    if state == "unknown":
        return Result("No answer from the chat app.", data, ok=False, error="ambiguous")
    return Result("NOT SENT: the chat app refused it.", data, ok=False, error="permanent", then="park")


# ---- remembering ----------------------------------------------------------


def remember(ctx: Context, args: Args) -> Result:
    """Save a fact. The model says what; code finds out who said it."""
    bot = _ctx(ctx)
    trust, source, event = provenance.where_from(bot, args["key"], args["value"], store.current(bot, args["key"]))
    fact = store.write(bot, args["key"], args["value"], trust, source, event)
    return Result(
        f"REMEMBERED {fact['key']} = {fact['value']} [{fact['trust']}, {fact['state']}]: {fact['decided_by']}"
    )


def memory_rewrite(ctx: Context, args: Args) -> Result:
    chat = chats.of_agent(_ctx(ctx), ctx.run.agent)
    # Not recorded here on purpose. The end of the turn compares the file with the record.
    home.path_in_home(chat["home"], notes.PATH).write_text(args["text"].rstrip("\n") + "\n")
    return Result("WROTE MEMORY.md")


# ---- work -----------------------------------------------------------------


def item_create(ctx: Context, args: Args) -> Result:
    return Result(f"ITEM {items.create(_ctx(ctx), args['title'], args['done_means'], ctx.run.agent)} created, planned.")


def item_status(ctx: Context, args: Args) -> Result:
    items.set_status(_ctx(ctx), args["item_id"], args["version"], args["status"], ctx.run.agent)
    return Result(f"ITEM {args['item_id']} is {args['status']}, version {args['version'] + 1}.")


def item_ask(ctx: Context, args: Args) -> Result:
    question = items.ask(
        _ctx(ctx), args["item_id"], args["version"], args["question"], args["options"], ctx.run.agent, "owner"
    )
    return Result(f"ASKED {question}. The item needs the owner now.")


def start_worker(ctx: Context, args: Args) -> Result:
    """Work goes to a run of its own, so the chat stays free to answer."""
    bot = _ctx(ctx)
    item = args["item_id"] or items.create(bot, args["title"], args["goal"], ctx.run.agent)
    task = workers.create_task(bot, args["title"], args["goal"], ctx.run.agent, item)
    dispatch = workers.launch(bot, task, ctx.run.config_version)
    row = items.get(bot, item)
    if row and row["status"] == "planned":
        items.set_status(bot, item, row["version"], "working", ctx.run.agent)
    return Result(f"STARTED {dispatch} for {task} on {item}. Its report will come as mail.")


def tell_worker(ctx: Context, args: Args) -> Result:
    dispatch = workers.follow_up(_ctx(ctx), args["task_id"], args["text"], ctx.op_id)
    return Result(f"TOLD {args['task_id']}, attempt {dispatch}.")


def wait_for(ctx: Context, args: Args) -> Result:
    bot = _ctx(ctx)
    spec = {"match": {"from": args["mail_from"]}, "by": bot.now() + args["hours"] * 3600}
    trigger = triggers.create(bot, ctx.run.agent, "once", args["reason"], spec, args["item_id"] or None)
    return Result(f"WAITING {trigger}: mail from {args['mail_from']}, or {args['hours']} hours.")


def _tool(name: str, words: str, perform: Any, **arguments: str | dict[str, Any]) -> Tool:
    return Tool(name, words, params(**arguments), "local", _refusable(perform))


WHOLE = {"type": "integer"}
SAY = Tool(
    "say",
    "Reply in the chat, and end the turn. NO_REPLY alone means: stay silent.",
    params(to="owner", text="The reply"),
    "effect",
    say,
    service="texts",
    reconcile=settle_say,
)
TOOLS = [
    SAY,
    _tool(
        "remember",
        "Keep one fact for later chats.",
        remember,
        key="kind:name, as in bank:Atlas Paper",
        value="The value",
    ),
    _tool("memory_rewrite", "Replace MEMORY.md with this text.", memory_rewrite, text="The whole file"),
    _tool("item_create", "Add an item of work.", item_create, title="Short title", done_means="When is it done?"),
    _tool(
        "item_status",
        "Move an item. Name the version you read.",
        item_status,
        item_id="Item",
        version=WHOLE | {"description": "The version you read"},
        status="planned, working, waiting, done or cancelled",
    ),
    _tool(
        "item_ask",
        "Ask the owner about an item.",
        item_ask,
        item_id="Item",
        version=WHOLE | {"description": "The version you read"},
        question="The question",
        options={"type": "array", "items": {"type": "string"}, "description": "Answers to pick from"},
    ),
    _tool(
        "start_worker",
        "Give work to a worker with a context of its own.",
        start_worker,
        title="Short title",
        goal="The whole job, in words",
        item_id="Item it belongs to, or empty",
    ),
    _tool(
        "tell_worker",
        "Say something more to the worker of a task. A finished one is opened again.",
        tell_worker,
        task_id="Task",
        text="What to add",
    ),
    _tool(
        "wait_for",
        "Wake when a mail comes from someone, or at the deadline.",
        wait_for,
        mail_from="Address",
        hours=WHOLE | {"description": "At most this long"},
        reason="Why",
        item_id="Item it belongs to, or empty",
    ),
]
