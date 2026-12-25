"""One run as a tree of spans, made from the event log and from nothing else.

A span is something with a start and an end: a step, a model call, a call of a tool, one try of it, a wait. The engine
never writes spans. It writes events, one line at the moment something is true, because a worker that is killed cannot
come back to close a span. So a span is worked out later: it begins at one event and ends at another, and if the
second never came, that is said (`unknown`) and not guessed.

A step that was cut by a crash is two spans, one for each worker, both with the same step number. That is why the
engine writes down which worker an event is from.
"""

import json
import re
import sqlite3
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any

from lab import runs
from lab.tools.bank import KEY_LIFE
from lab.traces import titles

Event = dict[str, Any]
# Events of a worker inside a step. Everything else is a line of its own, or belongs to somebody else.
INSIDE = {
    "attempt", "breaker", "budget.refused", "approval.asked", "fault.kill", "fault.freeze",
    "volume.checkpoint", "volume.sleep", "volume.wake",
    "run.parked", "run.needs_you", "run.ready", "run.done", "run.failed", "run.cancelled",
}  # fmt: skip
# Only these are opened. The prompt parts of phase.send are large, and no title needs them.
OPENED = (
    "phase.gate", "phase.intent", "phase.perform", "phase.result", "phase.claim", "attempt",
    "fault.kill", "fault.freeze", "approval.asked", "approval.decided",
)  # fmt: skip


@dataclass
class Span:
    id: str
    parent: str | None
    name: str  # what it is, for code: step, model, summary, tool, try, wait, killed, took_over, slept, ...
    kind: str  # model | tool | person | system
    area: str  # bank, mail, orders, ...; "model" or "engine" when no part of the world is meant
    title: str
    start: float
    end: float | None  # None: not over yet
    status: str  # done | failed | unknown | read_back | waiting | refused | running
    event_seq: int  # the event it begins with
    last_seq: int
    step: int | None = None
    worker: str | None = None
    says: str | None = None  # the model's own words
    detail: str | None = None  # what came back, or why
    ended: str = ""  # how it ended, in a word or two
    marks: list[str] = field(default_factory=list)  # what was special about it
    tokens: dict[str, int] | None = None  # in (all of it), cached, written, out
    cost: float = 0.0
    real_ms: float = 0.0  # on this computer; everything else is simulated time
    tool: str | None = None
    op_id: str | None = None
    call_id: str | None = None
    args: Any = None
    world_rows: list[str] = field(default_factory=list)
    minor: bool = False  # true, but nothing to look at unless you ask

    def as_json(self) -> dict[str, Any]:
        duration = None if self.end is None else round(self.end - self.start, 3)
        return {**asdict(self), "cost": round(self.cost, 6), "duration": duration, "real_ms": round(self.real_ms, 1)}


def of_run(conn: sqlite3.Connection, run_id: str) -> tuple[runs.Run, list[Span]]:
    """The spans in the order in which they began."""
    run = runs.get(conn, run_id)
    events = _events(conn, run)
    parts = _parts(events)
    calls = _calls(conn, run_id)
    session = runs.get_session(conn, run.session_id)
    known: dict[str, titles.Op] = {}
    spans: list[Span] = []
    for (step, worker), inside in parts.items():
        last = run.state == "running" and inside is list(parts.values())[-1]
        spans += Part(run_id, step, worker, inside, calls, known, last, session).spans()
    steps = [s for s in spans if s.name == "step"]
    spans += _lines(run, events, steps)
    for paused in steps[:-1]:
        if paused.status == "waiting":  # it did wait, but a later step says that the answer came
            paused.status = "unknown" if "unknown" in paused.marks else "done"
            paused.ended = "asked you, went on later" if "asked" in paused.marks else "stopped, went on later"
    # Two spans can begin with the same event: the parent comes first.
    return run, sorted(spans, key=lambda s: (s.event_seq, s.parent is not None))


# --- reading ---


def _events(conn: sqlite3.Connection, run: runs.Run) -> list[Event]:
    """The run's own events, and what happened to the whole lab while it ran. Each with the worker it is from."""
    marks = ",".join("?" * len(OPENED))
    rows = conn.execute(
        f"SELECT event.*, CAST(blob.bytes AS TEXT) AS body FROM event"
        f" LEFT JOIN blob ON blob.sha = event.payload_ref AND event.type IN ({marks})"
        " WHERE event.run_id = ? ORDER BY event.seq",
        (*OPENED, run.id),
    ).fetchall()
    wide = conn.execute(
        "SELECT *, NULL AS body FROM event WHERE session_id = ? AND seq > ? AND run_id IS NULL"
        " AND type IN ('lab.stop_all', 'lab.start_all', 'services.restarted')",
        (run.session_id, rows[0]["seq"] if rows else 0),
    ).fetchall()
    out, owner = [], None
    for row in sorted([*rows, *wide], key=lambda r: r["seq"]):
        event = {**dict(row), "data": json.loads(row["body"]) if row["body"] else {}}
        if event["type"] == "phase.claim":
            owner = event["data"]["owner"]
        if event["worker"] is None and _is_inside(event):
            event["worker"] = owner  # a file from before the column: the last one that claimed the run
        out.append(event)
    return out


def _is_inside(event: Event) -> bool:
    return event["step"] is not None and (event["type"].startswith("phase.") or event["type"] in INSIDE)


def _parts(events: list[Event]) -> dict[tuple[int, str], list[Event]]:
    """One worker's share of one step."""
    parts: dict[tuple[int, str], list[Event]] = defaultdict(list)
    for event in events:
        if _is_inside(event) and event["type"] != "phase.claim":
            parts[event["step"], event["worker"] or "?"].append(event)
    return {key: inside for key, inside in parts.items() if any(e["type"].startswith("phase.") for e in inside)}


def _calls(conn: sqlite3.Connection, run_id: str) -> dict[tuple[int, str], list[sqlite3.Row]]:
    """Model calls per step, oldest first. Each is taken once, by the event that sent it."""
    calls = defaultdict(list)
    for row in conn.execute("SELECT * FROM model_call WHERE run_id = ? ORDER BY rowid", (run_id,)):
        calls[row["step"], row["purpose"]].append(row)
    return calls


# --- one step ---


class Part:
    def __init__(
        self,
        run_id: str,
        step: int,
        worker: str,
        events: list[Event],
        calls: dict[tuple[int, str], list[sqlite3.Row]],
        known: dict[str, titles.Op],
        running: bool,
        session: runs.Session,
    ):
        self.id = f"{run_id}:{step}/{worker}"
        self.step, self.worker, self.events, self.calls, self.known = step, worker, events, calls, known
        self.types = {e["type"] for e in events}
        self.running = running and "phase.check" not in self.types
        self.writes_intents, self.keys = session.on("journal"), session.on("idempotency_keys")
        self.cut = bool(self.types & {"fault.kill", "fault.freeze"})
        self.children: list[Span] = []

    def spans(self) -> list[Span]:
        self._prepare()
        self._model()
        self._summary()
        for op_id in dict.fromkeys(e["data"]["op_id"] for e in self.events if "op_id" in e["data"]):
            self._tool(op_id, [e for e in self.events if e["data"].get("op_id") == op_id])
        self._ending()
        return [self._whole(), *self.children]

    def _span(self, name: str, kind: str, title: str, first: Event, last: Event, **more: Any) -> Span:
        given = {
            "area": "engine",
            "status": "done",
            "parent": self.id,
            "step": self.step,
            "worker": self.worker,
            **more,
        }
        return Span(
            id=f"{self.id}/{first['seq']}{name[0]}", name=name, kind=kind, title=title, start=first["at_sim"],
            end=last["at_sim"], event_seq=first["seq"], last_seq=last["seq"],
            real_ms=(last["at_real"] - first["at_real"]) * 1000, **given,
        )  # fmt: skip

    def _of(self, *types: str) -> list[Event]:
        return [e for e in self.events if e["type"] in types]

    def _prepare(self) -> None:
        for event in self._of("phase.deliver"):
            back, quiet = event["status"] == "skipped", event["summary"] == "Nothing new"
            title = "Read back what was new" if back else "Nothing new came in" if quiet else "Was told what is new"
            detail = None if back or quiet else event["summary"]
            status = "read_back" if back else "done"
            self.children.append(
                self._span("deliver", "system", title, event, event, detail=detail, status=status, minor=back or quiet)
            )
        built = self._of("phase.recall", "phase.assemble", "phase.fit")
        if built:
            detail = " · ".join(e["summary"] for e in built)
            self.children.append(
                self._span("prompt", "system", "Built the prompt", built[0], built[-1], detail=detail, minor=True)
            )

    def _model(self) -> None:
        answers = self._of("phase.decide")
        for event in self._of("phase.send"):
            if event["status"] != "ok":  # a line about an earlier call, or "the model does not answer"
                continue
            call = _take(self.calls, self.step, "step")
            answer = next((e for e in answers if e["seq"] > event["seq"]), None)
            if answer:
                more = {"status": "done", "detail": answer["summary"]}
            elif self.running:
                more = {"status": "running"}
            else:
                # The bytes left and no answer was saved. It was billed all the same, at the worst case.
                more = {"status": "unknown", "detail": "No answer was saved. It counts at its worst case"}
            title = "Asked the model" if answer or not self.running else "Asking the model"
            self.children.append(
                self._span(
                    "model", "model", title, event, answer or self.events[-1], area="model", **more, **_paid(call)
                )
            )
        for event in answers:
            if event["status"] == "skipped":
                self.children.append(
                    self._span(
                        "model",
                        "model",
                        "Read back the choice",
                        event,
                        event,
                        area="model",
                        status="read_back",
                        tokens=dict.fromkeys(("in", "cached", "written", "out"), 0),
                        detail="The answer was saved before the crash, so nobody asked again",
                    )  # fmt: skip
                )

    def _summary(self) -> None:
        lines = self._of("phase.compact")
        asked = [e for e in lines if e["summary"].startswith("Asking for a summary")]
        for event in asked:
            call = _take(self.calls, self.step, "compact")
            after = [e for e in lines if e["seq"] > event["seq"] and " -> " not in e["summary"]]
            status = "done" if after else "running" if self.running else "unknown"
            if any("refused" in e["summary"] for e in after):
                status = "failed"
            title = "Asked the model for a summary"
            self.children.append(
                self._span(
                    "summary",
                    "model",
                    title,
                    event,
                    after[-1] if after else self.events[-1],
                    area="model",
                    status=status,
                    detail=event["summary"],
                    **_paid(call),
                )  # fmt: skip
            )

    # --- a tool ---

    def _tool(self, op_id: str, events: list[Event]) -> None:
        op = self.known.setdefault(op_id, {"tool": "?", "args": {}, "status": "running", "how": None})
        closed = [e for e in events if e["type"] == "phase.result"]
        for event in events:
            op["args"] = event["data"].get("args", op["args"])
        op["tool"] = next((e["data"]["tool"] for e in events if "tool" in e["data"]), op["tool"])
        if op["tool"] == "?":  # an old event names it in its words only
            op["tool"] = events[0]["summary"].split(":")[0]
        back = bool(closed) and closed[-1]["status"] == "skipped"
        result = closed[-1]["data"].get("result") if closed else None
        result = result or (op.get("result") if back else None)
        op["result"], op["cut"] = result, False
        op.setdefault("began", events[0]["at_sim"])
        late = bool(closed) and closed[-1]["at_sim"] - op["began"] >= KEY_LIFE
        op["how"] = titles.settled(closed[-1]["data"].get("how"), self.keys, late) if closed else None
        op["status"] = "read_back" if back else self._status(op, events, closed, result)
        last = closed[-1] if closed else events[-1]
        if not closed and (self.cut or self.running):
            last = self.events[-1]
        area = titles.AREA.get(op["tool"], "engine")
        span = self._span(
            "tool", "person" if area == "people" else "tool", titles.tool(op), events[0], last, area=area,
            status=op["status"], tool=op["tool"], op_id=op_id, args=op["args"],
            detail=titles.short(result["text"], 200) if result else None,
            world_rows=(result or {}).get("data", {}).get("world", []),
        )  # fmt: skip
        if events[0]["type"] == "phase.result":
            # Settling an unknown writes one line, at its end. Calls go one after the other, so it began where the
            # line before it was written.
            span.start = max((e["at_sim"] for e in self.events if e["seq"] < events[0]["seq"]), default=span.start)
        span.marks = ["spilled"] * bool(closed and "spilled_to" in closed[-1]["data"])
        self.children.append(span)
        self._tries(span, events, last)
        self.known[op_id] = op

    def _status(self, op: titles.Op, events: list[Event], closed: list[Event], result: Any) -> str:
        if result:
            error = result.get("error")
            return "done" if result["ok"] else {
                "denied": "refused", "circuit_open": "refused", "skipped": "refused", "needs_approval": "waiting",
            }.get(error, "failed")  # fmt: skip
        if closed:
            return "unknown" if closed[-1]["status"] == "unknown" else "refused"  # "held": taken back, nothing was sent
        if self.running:
            return "running"
        op["cut"] = True
        # Without the journal (a lesson can switch it off) there is no line that says "nothing was sent yet".
        sent = any(e["type"] == "phase.intent" for e in events) or not self.writes_intents
        return "unknown" if sent and op["tool"] in titles.EFFECTS else "failed"

    def _tries(self, tool: Span, events: list[Event], last: Event) -> None:
        """Only when there was more than one. A failed try is an event; the wait after it is a number in it."""
        failed = [e for e in events if e["type"] == "attempt"]
        if not failed:
            return
        begun = next((e for e in events if e["type"] == "phase.intent"), events[0])
        start = begun["at_sim"]
        for number, event in enumerate(failed, 1):
            sent = event["status"] != "skipped"
            title = f"Try {number}: no" if sent else "Not sent: the service is given a rest"
            one = self._span("try", "tool", title, event, event, area=tool.area, status="failed" if sent else "refused")
            one.parent, one.start, one.detail, one.minor = tool.id, start, event["summary"], True
            self.children.append(one)
            start = event["at_sim"]
            seconds = _waited(event)
            if seconds:
                wait = self._span("wait", "system", f"Waited {seconds:.1f} s", event, event, minor=True)
                wait.parent, wait.end = tool.id, event["at_sim"] + seconds
                self.children.append(wait)
                start = wait.end
        came = [e for e in events if e["seq"] > failed[-1]["seq"] and e["type"] in ("phase.perform", "phase.result")]
        if tool.status == "done" and came:
            one = self._span("try", "tool", f"Try {len(failed) + 1}: yes", came[0], came[0], area=tool.area, minor=True)
            one.parent, one.start = tool.id, start
            self.children.append(one)
        tool.marks.append("retried")

    # --- the end of the step, and the step itself ---

    def _ending(self) -> None:
        saved = self._of("phase.checkpoint", "volume.checkpoint")
        if saved:
            detail = " · ".join(e["summary"] for e in saved)
            self.children.append(
                self._span("save", "system", "Saved the step", saved[0], saved[-1], detail=detail, minor=True)
            )
        for event in self._of("phase.check"):
            ok, quiet = event["status"] == "ok", event["summary"].startswith("Go on")
            title = "Checked: go on" if quiet else "Checked the result" if ok else "Checked, and it is not right"
            status = "done" if ok else "failed"
            self.children.append(
                self._span("check", "system", title, event, event, detail=event["summary"], status=status, minor=quiet)
            )

    def _whole(self) -> Span:
        tools = [c for c in self.children if c.name == "tool"]
        ops = [self.known[c.op_id] for c in tools if c.op_id]
        choices = [c for c in self.children if c.name == "model"]
        says = next((_said(e) for e in reversed(self._of("phase.decide"))), None)
        back = bool(choices) and all(c.status == "read_back" for c in choices)
        status = self._step_status(ops, choices, back)
        main = titles.main_op(ops)
        area = titles.AREA.get(main["tool"], "engine") if main else "model"
        no_money = "budget.refused" in self.types
        span = self._span(
            "step", "model" if main is None else "person" if area == "people" else "tool",
            titles.step(ops, says or "", status, back, no_money), self.events[0], self.events[-1],
            parent=None, area=area, status=status, says=says, tool=main["tool"] if main else None,
            detail=next((c.detail for c in tools if main and c.tool == main["tool"]), None),
        )  # fmt: skip
        span.id, span.end = self.id, None if self.running else span.end
        paid = [c for c in self.children if c.name in ("model", "summary")]
        span.tokens = {
            key: sum((c.tokens or {}).get(key, 0) for c in paid) for key in ("in", "cached", "written", "out")
        }
        span.cost = sum(c.cost for c in paid)
        span.world_rows = [row for c in tools for row in c.world_rows]
        span.marks = self._marks(tools, ops, back)
        span.ended = titles.ended(span.marks, status, len([e for e in self._of("attempt") if _waited(e)]))
        if no_money:
            span.ended = "no money left"
        elif "run.cancelled" in self.types:
            span.ended = "you stopped the run" if status != "done" else "done, then you stopped the run"
        return span

    def _step_status(self, ops: list[titles.Op], choices: list[Span], back: bool) -> str:
        if self.running:
            return "running"
        if self.cut or "phase.check" not in self.types:
            if "run.cancelled" in self.types and ops and all(op["status"] in ("done", "read_back") for op in ops):
                return "done"  # what was under way was settled first, and only then the run ended
            # The step stopped half way. If a call is open, nobody knows; else nothing is lost, and the next goes on.
            if "run.needs_you" in self.types:
                return "waiting"
            if any(op["status"] == "unknown" for op in ops) or any(c.status == "unknown" for c in choices):
                return "unknown"
            return "waiting" if self.types & {"run.parked", "run.ready"} else "failed"
        if "run.needs_you" in self.types:
            return "waiting"
        if "run.failed" in self.types:
            return "failed"
        if back and not _new_key(ops):
            return "read_back"
        states = {op["status"] for op in ops}
        if states and states <= {"failed", "refused"}:
            return "refused" if "refused" in states else "failed"
        return "done"

    def _marks(self, tools: list[Span], ops: list[titles.Op], back: bool) -> list[str]:
        found = {
            "killed": "fault.kill" in self.types,
            "frozen": "fault.freeze" in self.types,
            "retried": any(_waited(e) for e in self._of("attempt")),
            "asked": "approval.asked" in self.types,
            "squeezed": "phase.compact" in self.types,
            "cache_broke": any(c.name == "model" and "cache_broke" in c.marks for c in self.children),
            "slept": "run.parked" in self.types,
            "unknown": any(c.status == "unknown" for c in self.children),
            "recovered": back and not _new_key(ops),
            "new_key": _new_key(ops),
            "refused": any(c.status == "refused" for c in tools),
            "spilled": any("spilled" in c.marks for c in tools),
            "check_failed": any(e["status"] == "fail" for e in self._of("phase.check")),
        }
        return [name for name, true in found.items() if true]


def _new_key(ops: list[titles.Op]) -> bool:
    """A next worker sent money again under a new key. The bank could not know the first try: no recovery."""
    return any(str(op.get("how") or "").endswith(", new key") for op in ops)


def _said(event: Event) -> str:
    return event["summary"].removeprefix("Read back, no tokens spent: ").split(" It asks for:")[0]


def _waited(event: Event) -> float:
    if "wait" in event["data"]:
        return event["data"]["wait"]
    words = re.search(r"waiting ([\d.]+) s", event["summary"])  # a file from before the number was kept
    return float(words[1]) if words else 0.0


def _take(calls: dict[tuple[int, str], list[sqlite3.Row]], step: int, purpose: str) -> sqlite3.Row | None:
    waiting = calls.get((step, purpose))
    return waiting.pop(0) if waiting else None


def _paid(call: sqlite3.Row | None) -> dict[str, Any]:
    if call is None:
        return {}
    plain, cached, written = (call[k] or 0 for k in ("tok_input", "tok_cached", "tok_written"))
    answered = call["reply_ref"] is not None
    tokens = {
        "in": plain + cached + written if answered else call["estimate"], "cached": cached, "written": written,
        "out": call["tok_output"] or 0,
    }  # fmt: skip
    broke = ["cache_broke"] if call["broke_at_block"] is not None else []
    return {"call_id": call["call_id"], "tokens": tokens, "cost": call["cost"] or 0.0, "marks": broke}


# --- the lines between the steps ---


def _lines(run: runs.Run, events: list[Event], steps: list[Span]) -> list[Span]:
    """What happened to the run and not in it: workers that went, sleep, questions, switches."""
    out: list[Span] = []
    gone: set[str] = set()

    def line(name: str, event: Event, title: str, *, kind: str = "system", status: str = "done", **more: Any) -> Span:
        span = Span(
            id=f"{run.id}/{event['seq']}", parent=None, name=name, kind=kind, area="people" if kind == "person" else
            "engine", title=title, start=event["at_sim"], end=event["at_sim"], status=status, event_seq=event["seq"],
            last_seq=event["seq"], step=event["step"], **more,
        )  # fmt: skip
        out.append(span)
        return span

    def mark(worker: str, name: str, status: str | None = None) -> None:
        """A person's kill has no step in its event. It belongs to the step that this worker was in."""
        mine = [s for s in steps if s.worker == worker]
        if mine and name not in mine[-1].marks:
            mine[-1].marks.append(name)
            if status and mine[-1].status == "running":
                mine[-1].status, mine[-1].end = status, events_end[worker]
            if name == "killed":
                mine[-1].ended = titles.ended(mine[-1].marks, mine[-1].status, 0)

    events_end = {e["worker"]: e["at_sim"] for e in events if e["worker"]}
    asleep: Span | None = None
    questions: dict[str, Span] = {}
    news: str | None = None  # who ended the sleep, if it was not the scheduler
    for event in events:
        kind, data, words = event["type"], event["data"], event["summary"]
        named = re.search(r"\bw-\d+", words)
        worker = named[0] if named else "?"
        if kind == "phase.claim":
            worker = data["owner"]
            if asleep:
                _woke(asleep, event, news or "by its own timer")
                asleep = None
            if data["takeover"]:
                title = titles.took_over(worker, data["before"], _last_save(events, event["seq"]))
                line("took_over", event, title, worker=worker, detail="The lease of the other had run out. The journal"
                     " says what was done, and what nobody knows yet")  # fmt: skip
            else:
                line("claimed", event, f"{titles.who(worker)} took the run", worker=worker, minor=True)
        elif kind in ("fault.kill", "worker.kill") or (kind == "worker.gone" and "signal 9" in words):
            if worker not in gone:
                gone.add(worker)
                title = titles.killed(worker, data.get("point"), kind == "worker.kill")
                line("killed", event, title, worker=worker, status="failed", detail=data.get("why"))
                mark(worker, "killed", "failed")
        elif kind in ("worker.crashed",):
            line("killed", event, f"{titles.who(worker)} crashed", worker=worker, status="failed", detail=words)
        elif kind in ("fault.freeze", "worker.freeze"):
            title = f"{titles.who(worker)} froze" + (", by you" if kind == "worker.freeze" else "")
            line("frozen", event, title, worker=worker, status="failed", detail=data.get("why"))
            mark(worker, "frozen")
        elif kind == "worker.silent":
            line("silent", event, f"{titles.who(worker)} went silent", worker=worker, status="unknown", detail=words)
        elif kind == "worker.thaw":
            line("thawed", event, f"{titles.who(worker)} came back to life", worker=worker)
        elif kind == "lease.refused":
            title = f"{titles.who(worker)} came back too late and was refused"
            line("late", event, title, worker=worker, status="refused", detail=words)
        elif kind == "run.parked":
            asleep, news = line("slept", event, "Asleep", status="waiting", detail=words), None
            asleep.end = None
        elif kind == "run.woke" and asleep:
            _woke(asleep, event, titles.woken_by(words))
            asleep.detail, asleep = words, None
        elif kind == "bot.woken":
            news = "by mail"
        elif kind == "owner.said":
            news = "because you wrote"
            line("said", event, f"You wrote: {titles.short(words, 90)}", kind="person", detail=words)
        elif kind == "run.cancel_asked":
            news = "because you asked it to stop"
            line("cancel", event, "You asked it to stop", kind="person")
        elif kind == "approval.asked":
            shown = data.get("shown") or words.split(": ", 1)[-1]
            asked = line("asked", event, titles.asked(shown), kind="person", status="waiting", detail=shown)
            asked.end, asked.op_id = None, data.get("id")
            questions[data.get("id") or words.split(":")[0]] = asked
        elif kind == "approval.decided" and data["id"] in questions:
            asked, state = questions[data["id"]], data["state"]
            asked.end, asked.last_seq = event["at_sim"], event["seq"]
            asked.status = "refused" if state in ("denied", "expired") else "done"
            asked.ended = titles.answered(state, event["actor"])
        elif kind in ("lab.stop_all", "lab.start_all"):
            on = kind == "lab.stop_all"
            line("kill_switch", event, f"You turned the kill switch {'on' if on else 'off'}", kind="person")
        elif kind == "services.restarted":
            line("services", event, "The outside world went down and came back", status="failed", detail=words)
        elif kind == "volume.lost":
            line("disk_lost", event, "The disk was lost", status="failed")
        elif kind in ("run.created", "run.forked"):
            line("began", event, f"Began: {titles.short(run.goal, 90)}", detail=run.goal, minor=True)
        elif kind in ("run.done", "run.failed", "run.cancelled"):
            title = {"run.done": "Finished", "run.failed": "Gave up", "run.cancelled": "Stopped, as you asked"}[kind]
            status = "failed" if kind == "run.failed" else "done"
            if kind == "run.failed" and run.outcome == "taken_back":
                title, status = "Not done, all taken back", "done"
            line("finished", event, title, status=status, detail=words)
        elif kind == "phase.compact":
            sizes = re.match(r"(\d+) -> (\d+) tokens", words)
            if sizes:
                title = f"Squeezed the history: {int(sizes[1]):,} to {int(sizes[2]):,} tokens"
                status = "failed" if event["status"] == "fail" else "done"
                line("compaction", event, title, status=status, detail=words, worker=event["worker"])
    if asleep and run.wake_at:
        asleep.title = f"Asleep until {titles.clock.show(run.wake_at)} at the latest"
    return out


def _woke(asleep: Span, event: Event, by: str) -> None:
    asleep.end, asleep.last_seq, asleep.status = event["at_sim"], event["seq"], "done"
    asleep.title = titles.slept(asleep.end - asleep.start, asleep.end, by)
    asleep.minor = asleep.end - asleep.start < 1  # a chat that got its next message at once


def _last_save(events: list[Event], before: int) -> int | None:
    return max((e["step"] for e in events if e["type"] == "phase.checkpoint" and e["seq"] < before), default=None)
