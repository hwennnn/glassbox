"""The desk clerk: the same loop, with a shelf of skills and two tools for it."""

import json
import sqlite3

from lab.agents import Agent, Note, add
from lab.bot import fork
from lab.bot.ctx import Ctx
from lab.runs import Run, Session
from lab.skills import shelf, trial
from lab.skills.shelf import Skill
from lab.tools import own, post, records
from lab.tools.base import Args, Context, Result, Tool, params


def _at(ctx: Context) -> Ctx:
    return Ctx(ctx.conn, ctx.session, ctx.run.id, ctx.step)


def skill_read(ctx: Context, args: Args) -> Result:
    """The text comes back as a result, so it stands at the end of the prompt. All that was sent before keeps its
    bytes, and the cache of it stays good. Put into the rules at the top, it would break the cache."""
    found = next((one for one in shelf.of_session(_at(ctx)) if one.name == args["name"]), None)
    if found is None:
        return Result(f"ERROR: there is no skill {args['name']}", ok=False, error="permanent")
    _at(ctx).emit("skill.read", "clerk", f"{found.name}: {len(found.text)} characters, only for this run")
    return Result(found.whole(), trust="system")


MAX_TRIES = 3  # refused so often in one run, and it stops: each try is one more chance for luck


def skill_write(ctx: Context, args: Args) -> Result:
    """The bot may write a skill. It may not decide that it is good: that is what the gate is for."""
    at, new = _at(ctx), Skill(args["name"], args["line"], args["steps"])
    before = shelf.of_session(at)
    if not shelf.NAME.fullmatch(new.name) or len(new.line) > shelf.LINE_LIMIT or "\n" in new.line:
        raise ValueError(f"a name of small letters, and one line of at most {shelf.LINE_LIMIT} characters")
    if any(one.name == new.name for one in before):
        raise ValueError(f"{new.name} is on the shelf already, and a new skill may not replace it")
    refused = at.rows("SELECT 1 FROM skill WHERE by_run=? AND state='refused'", ctx.run.id)
    if len(refused) >= MAX_TRIES:
        words = f"REFUSED: {MAX_TRIES} skills of this run were not taken. Leave it, or ask the owner."
        return Result(words, ok=False, error="denied")
    report = trial.judge(before, [*before, new])
    if not at.guard("release_gate"):
        report = trial.gate.without_the_gate(report)
    taken = report["verdict"] == "pass"
    at.db.execute(
        "INSERT INTO skill (id, session_id, name, line, text_ref, by_run, state, report_ref, at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (
            at.new_id("skill"), at.session_id, new.name, new.line, at.put(new.text), ctx.run.id,
            "on_shelf" if taken else "refused", at.put(json.dumps(report)), at.now(),
        ),
    )  # fmt: skip
    why = " ".join(report["reasons"])
    at.emit("skill.judged", "gate", f"{new.name}: {report['verdict']}. {why}", report, "ok" if taken else "fail")
    if not taken:
        return Result(f"NOT TAKEN: {why} Write it better, or leave it.")
    return Result(f"TAKEN: {new.name} is on the shelf, from the next run on.")


READ = Tool("skill_read", "Read one skill from the shelf.", params(name="Its name"), "local", skill_read)
WRITE = Tool(
    "skill_write",
    "Propose a new skill. It is tried on old requests before anybody uses it.",
    params(name="Small letters and -", line="One line: use when ...", steps="What to do, step by step"),
    "local",
    skill_write,
)


def _rules(conn: sqlite3.Connection, session: Session, run: Run) -> str:
    return trial.RULES


def _shelf(conn: sqlite3.Connection, session: Session, run: Run) -> list[Note]:
    """Given once, at the first step. A skill that comes later is seen by the next run, not by this one."""
    ctx = Ctx(conn, session, run.id, run.step)
    before = fork.told_at_first(ctx, run)
    if before is not None:
        return before
    skills = shelf.of_session(ctx)
    if session.settings.get("skills_in_full"):
        return [Note("All skills in full", shelf.as_book(skills), "every text, needed or not")]
    return [Note("The shelf of skills", shelf.as_index(skills), "a name and a line for each; the text on demand")]


_NEEDED = ("order_get", "order_set", "supplier_list", "mail_send", "finish")
CLERK = add(
    Agent(
        name="clerk",
        tools=[READ, WRITE, *(t for t in [*records.TOOLS, *post.TOOLS, *own.TOOLS] if t.name in _NEEDED)],
        rules=_rules,
        home=_shelf,
    )
)
