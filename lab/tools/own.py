"""Tools that touch only what is ours: the disk, the plan, the history, and the run itself."""

from lab import volume
from lab.context import evidence
from lab.tools.base import Args, Context, Result, Tool, params


def file_append(ctx: Context, args: Args) -> Result:
    # Written once per operation: the line carries its op id, so doing it again after a crash adds nothing.
    volume.append_line(ctx.run.id, args["path"], args["line"], ctx.op_id)
    return Result(f"WROTE a line to {args['path']}", {"file": args["path"]})


def file_read(ctx: Context, args: Args) -> Result:
    text = volume.read(ctx.run.id, args["path"])
    if text is None:
        return Result(f"ERROR: no file {args['path']}", ok=False, error="permanent")
    start = args["offset"]
    return Result(f"FILE {args['path']}, {len(text)} characters, from {start}\n{text[start : start + 1200]}")


def history_search(ctx: Context, args: Args) -> Result:
    hits = evidence.search(ctx.conn, ctx.run.id, args["query"], limit=3)
    if not hits:
        return Result("Nothing in the history matches.")
    # Trust does not improve by being remembered.
    trust = "untrusted" if any(hit["trust"] == "untrusted" for hit in hits) else "tool"
    return Result("\n---\n".join(f"[{hit['id']}] {hit['text']}" for hit in hits), trust=trust)


def plan_set(ctx: Context, args: Args) -> Result:
    return Result("Plan saved.", {"plan": args["items"]})


LONGEST_WAIT = 24 * 366


def wait(ctx: Context, args: Args) -> Result:
    if not 0 <= args["hours"] <= LONGEST_WAIT:
        raise ValueError(f"hours must be between 0 and {LONGEST_WAIT}")
    who = f"a mail from {args['mail_from']}" if args["mail_from"] else "the time to come"
    return Result(
        f"WAITING for {who}, at most {args['hours']} hours.",
        {"wait": {"mail_from": args["mail_from"], "hours": args["hours"], "reason": args["reason"]}},
        then="park",
    )


def ask_owner(ctx: Context, args: Args) -> Result:
    return Result(
        "ASKED the owner. The run stops here until they answer.", {"question": args["question"]}, then="needs_you"
    )


def finish(ctx: Context, args: Args) -> Result:
    return Result("CLAIMED to be finished.", {"report": args["report"]}, then="finish")


TOOLS = [
    Tool(
        "file_append",
        "Add one line to a file on your disk.",
        params(path="File", line="The line"),
        "local",
        file_append,
    ),
    Tool(
        "file_read",
        "Read a file on your disk, from a character position.",
        params(path="File", offset={"type": "integer", "description": "Where to start"}),
        "local",
        file_read,
    ),
    Tool(
        "history_search",
        "Search everything you have read or done in this run.",
        params(query="Words"),
        "local",
        history_search,
    ),
    Tool(
        "plan_set",
        "Write down your plan.",
        params(items={"type": "array", "items": {"type": "string"}, "description": "Steps"}),
        "local",
        plan_set,
    ),
    Tool(
        "wait",
        "Sleep until a mail comes from someone, or until the hours are over.",
        params(
            mail_from="Address, or empty for time only",
            hours={"type": "integer", "description": "At most this long"},
            reason="Why",
        ),
        "local",
        wait,
    ),
    Tool(
        "ask_owner",
        "Ask the owner a question and stop until they answer.",
        params(question="Question"),
        "local",
        ask_owner,
    ),
    Tool("finish", "Say that the task is done, with a short report.", params(report="Report"), "local", finish),
]
