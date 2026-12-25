"""Tasks and dispatches. A task is the work. A dispatch is one attempt at it.

They are two tables because an attempt can be given up while it still runs. When
that old worker finally says "done", the task id alone would let it close the
work of its replacement. The dispatch id is what tells the two apart.
"""

from typing import Any

from lab import runs
from lab.bot import mailbox
from lab.bot.ctx import Ctx, Refused

MAX_FAILURES = 3  # after the third failed attempt the task itself fails, and a person hears of it


def create_task(ctx: Ctx, title: str, spec: str, owner_addr: str, item_id: str | None = None) -> str:
    with ctx.tx():
        task_id = ctx.new_id("task")
        ctx.db.execute(
            "INSERT INTO task (id, session_id, title, spec_ref, item_id, owner_addr, state) "
            "VALUES (?,?,?,?,?,?,'ready')",
            (task_id, ctx.session_id, title, ctx.put(spec), item_id, owner_addr),
        )
    return task_id


def start(ctx: Ctx, task_id: str, worker: str, run_id: str | None = None) -> str:
    """A new attempt. If an older one is still running, it is replaced, not killed: it may not notice."""
    with ctx.tx():
        task = _task(ctx, task_id)
        if task["state"] == "failed":
            raise Refused(f"{task_id} failed {MAX_FAILURES} times; a person decides now")
        ctx.db.execute(
            "UPDATE dispatch SET state='replaced', ended_at=? WHERE task_id=? AND state='running'", (ctx.now(), task_id)
        )
        attempt = len(ctx.rows("SELECT 1 FROM dispatch WHERE task_id=?", task_id)) + 1
        dispatch_id = ctx.new_id("disp")
        ctx.db.execute(
            "INSERT INTO dispatch (id, task_id, attempt, worker, run_id, state, at) VALUES (?,?,?,?,?,'running',?)",
            (dispatch_id, task_id, attempt, worker, run_id, ctx.now()),
        )
        ctx.db.execute("UPDATE task SET state='running' WHERE id=?", (task_id,))
        ctx.emit("dispatch.started", "bot", f"{dispatch_id}: attempt {attempt} at {task['title']} by {worker}")
    return dispatch_id


def finish(ctx: Ctx, task_id: str, dispatch_id: str, worker: str, ok: bool, outcome: str) -> bool:
    """A worker reports the end. True: it counted. False: it was refused, and the row says why."""
    with ctx.tx():
        task = _task(ctx, task_id)
        why = _why_not(ctx, task, dispatch_id, worker)
        if why:
            ctx.db.execute(
                "INSERT INTO dispatch_refusal (task_id, dispatch_id, why, at) VALUES (?,?,?,?)",
                (task_id, dispatch_id, why, ctx.now()),
            )
            ctx.emit("dispatch.refused", worker, why, status="fail")
            return False
        ctx.db.execute(
            "UPDATE dispatch SET state=?, outcome=?, ended_at=? WHERE id=?",
            ("done" if ok else "failed", outcome, ctx.now(), dispatch_id),
        )
        failures = len(ctx.rows("SELECT 1 FROM dispatch WHERE task_id=? AND state='failed'", task_id))
        state = "done" if ok else ("failed" if failures >= MAX_FAILURES else "ready")
        ctx.db.execute("UPDATE task SET state=? WHERE id=?", (state, task_id))
        ctx.emit("dispatch.ended", worker, f"{dispatch_id}: {'done' if ok else 'failed'}: {outcome}")
        text = f"{task_id} ({task['title']}), {dispatch_id}: {'done' if ok else 'failed'}. {outcome}"
        mailbox.post(ctx, f"end_of_{dispatch_id}", task["owner_addr"], worker, "report", text, trust="tool")
    return True


def _why_not(ctx: Ctx, task: dict[str, Any], dispatch_id: str, worker: str) -> str | None:
    dispatch = ctx.row("SELECT * FROM dispatch WHERE id=? AND task_id=?", dispatch_id, task["id"])
    if dispatch is None:
        return f"{dispatch_id} is not an attempt at {task['id']}"
    if dispatch["worker"] != worker:
        return f"{dispatch_id} belongs to {dispatch['worker']}, not to {worker}"
    if dispatch["state"] == "replaced":
        newest = ctx.row("SELECT id FROM dispatch WHERE task_id=? ORDER BY attempt DESC LIMIT 1", task["id"])
        return f"{dispatch_id} was replaced by {newest['id'] if newest else '?'}, so its late report does not count"
    if dispatch["state"] != "running":
        return f"{dispatch_id} has already ended as {dispatch['state']}"
    return None


def follow_up(ctx: Ctx, task_id: str, text: str, message_id: str) -> str:
    """Say something more to the worker of a task.

    While it runs, the text is mail to it. When it has finished, there is nobody
    to steer: the same worker is opened again, as a new attempt.
    """
    task = _task(ctx, task_id)
    last = ctx.row("SELECT * FROM dispatch WHERE task_id=? ORDER BY attempt DESC LIMIT 1", task_id)
    if last is None:
        raise Refused(f"{task_id} was never started")
    with ctx.tx():
        reopened = last["state"] != "running"
        dispatch_id = start(ctx, task_id, last["worker"], last["run_id"]) if reopened else last["id"]
        mailbox.post(ctx, message_id, last["worker"], task["owner_addr"], "message", text)
        if reopened:
            ctx.emit("worker.reopened", "bot", f"{last['worker']} had finished; {dispatch_id} opens it again")
    return dispatch_id


def _task(ctx: Ctx, task_id: str) -> dict[str, Any]:
    task = ctx.row("SELECT * FROM task WHERE id=?", task_id)
    if task is None:
        raise Refused(f"there is no {task_id}")
    return task


def settle_ended_runs(ctx: Ctx) -> list[str]:
    """A worker whose run is over reports by that fact. Nobody has to remember to tell us.

    A worker that died before it could say anything looks the same as one that
    finished: its run is in a final state, and here we notice.
    """
    ended = []
    for row in ctx.rows(
        "SELECT d.* FROM dispatch d JOIN task t ON t.id=d.task_id WHERE t.session_id=? AND d.run_id IS NOT NULL "
        "AND d.state IN ('running','replaced') "
        "AND NOT EXISTS (SELECT 1 FROM dispatch_refusal f WHERE f.dispatch_id=d.id)",
        ctx.session_id,
    ):
        run = runs.get(ctx.db, row["run_id"])
        if run.state in runs.FINAL and _is_newest_of_run(ctx, row):
            finish(ctx, row["task_id"], row["id"], row["worker"], run.state == "done", f"run {run.id} is {run.state}")
            ended.append(row["id"])
    return ended


def _is_newest_of_run(ctx: Ctx, row: dict[str, Any]) -> bool:
    newest = ctx.row("SELECT id FROM dispatch WHERE run_id=? ORDER BY attempt DESC LIMIT 1", row["run_id"])
    return newest is not None and newest["id"] == row["id"]
