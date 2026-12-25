"""Run a lesson without a browser, and print a short trace. The same processes, the same faults."""

import os
import sys
import tempfile
import time
from collections.abc import Callable
from typing import Any

from lab import clock, events, matters, runs, volume
from lab.lessons.base import Lesson, Variant, start
from lab.loop import HOW_TO_ACCEPT
from lab.policy import approvals
from lab.supervisor import Supervisor
from lab.tools import client

QUIET = (
    "phase.recall",
    "phase.assemble",
    "phase.fit",
    "phase.checkpoint",
    "phase.intent",
    "phase.perform",
    "worker.started",
)
SIGNS = {"ok": " ", "fail": "✗", "skipped": "↺", "unknown": "?", "info": "•"}


class Play:
    """One running lesson, and the person beside it."""

    def __init__(self, supervisor: Supervisor, lesson: Lesson, session_id: str, run_ids: list[str]):
        self.supervisor, self.lesson = supervisor, lesson
        self.conn = supervisor.conn
        self.session_id, self.run_ids = session_id, run_ids
        self.done: set[str] = set()

    # --- what a person can do ---

    def did(self, what: str) -> bool:
        """True from the second time on."""
        again = what in self.done
        self.done.add(what)
        return again

    def open_questions(self) -> list[dict[str, Any]]:
        return [a for run in self.run_ids for a in approvals.for_run(self.conn, run) if a["state"] == "open"]

    def decide_all(self, answer: str = "No. Leave it unpaid.") -> bool:
        """Yes to actions, the truth about unknown outcomes, and one plain answer to questions."""
        questions = self.open_questions()
        for q in questions:
            if q["kind"] == "action":
                approvals.decide(self.conn, q["id"], "approve", q["args_hash"])
            elif q["kind"] == "outcome":
                # The person picks up the phone and asks. Here that means looking at the real table.
                landed = any(t["op_id"] == q["op_id"] for table in ("text",) for t in self.world()[table])
                approvals.decide(self.conn, q["id"], "landed" if landed else "not_landed", q["args_hash"])
            else:
                asked = sum(a["kind"] == "question" for a in approvals.for_run(self.conn, q["run_id"]))
                if asked > 2:
                    return False  # it keeps asking and we have no better answer: leave it to rest
                said = "Accept it as it is." if HOW_TO_ACCEPT in q["shown"] else answer
                approvals.decide(self.conn, q["id"], "answer", q["args_hash"], answer=said)
        return bool(questions)

    def advance(self, seconds: float) -> None:
        clock.advance(self.conn, seconds)

    def thaw(self) -> bool:
        """Wake every frozen worker, as if the paused machine came back."""
        frozen = self.conn.execute("SELECT DISTINCT run_id FROM worker WHERE state = 'frozen'").fetchall()
        for row in frozen:
            self.supervisor.signal_worker(row["run_id"], "thaw")
        return bool(frozen)

    def say(self, words: str, run_id: str | None = None) -> None:
        approvals.tell(self.conn, run_id or self.run_ids[0], "owner", f"OWNER: {words}", "owner")

    def world(self) -> dict[str, list[dict[str, Any]]]:
        return client.world(self.conn, self.session_id, "all")

    # --- letting it run ---

    def until_rest(self, limit: float = 60, watch: Callable[[], bool] | None = None) -> None:
        """Let everything move until nothing can, or until `watch` says stop."""
        deadline = time.monotonic() + limit
        while self.supervisor.tick():
            if watch and watch():
                return
            if time.monotonic() > deadline:
                raise TimeoutError(f"lesson {self.lesson.number} did not come to rest in {limit} s")
            if not self.supervisor.take_turns:  # else it has waited for them already
                time.sleep(0.01)

    def run(self) -> None:
        for _ in range(40):
            self.until_rest()
            person = self.lesson.person or (lambda play: play.decide_all())
            if not person(self):
                return

    def states(self) -> dict[str, str]:
        return {run: runs.get(self.conn, run).state for run in self.run_ids}


def play(lesson: Lesson, variant: Variant, out: Callable[[str], None] = print, full: bool = False) -> dict[str, Any]:
    """Run one variant in a data directory of its own and return what the world looks like at the end."""
    before = os.environ.get("GLASSBOX_DATA")
    with tempfile.TemporaryDirectory(prefix="glassbox-") as folder:
        os.environ["GLASSBOX_DATA"] = folder
        supervisor = Supervisor(take_turns=True)
        try:
            supervisor.start_services()
            session_id, run_ids = start(supervisor.conn, lesson, variant=variant)
            game = Play(supervisor, lesson, session_id, run_ids)
            try:
                game.run()
            finally:
                _trace(game, out, full)
            return {
                "world": game.world(),
                "matters": {r: matters.of_run(game.conn, r) for r in run_ids},
                "runs": [runs.get(game.conn, r) for r in run_ids],
                "files": {f["path"]: volume.read(r, f["path"]) for r in run_ids for f in volume.listing(r)},
            }
        finally:
            supervisor.stop()
            if before is None:
                del os.environ["GLASSBOX_DATA"]
            else:
                os.environ["GLASSBOX_DATA"] = before


def _trace(game: Play, out: Callable[[str], None], full: bool) -> None:
    seen: tuple[Any, Any] = (None, None)
    seq = 0
    while page := events.after(game.conn, game.session_id, seq):
        for event in page:
            seq = event["seq"]
            if not full and event["type"] in QUIET and event["status"] in ("ok", "skipped"):
                continue
            if not full and event["summary"] == "Nothing new":
                continue
            where = (event["run_id"], event["step"])
            if where != seen and event["step"] is not None:
                out(f"\n{event['run_id']} step {event['step']}  {clock.show(event['at_sim'])}")
                seen = where
            name = event["type"].removeprefix("phase.")
            out(f"  {SIGNS.get(event['status'], ' ')} {name:<18} {event['summary'][:150]}")


def show_world(world: dict[str, list[dict[str, Any]]], out: Callable[[str], None] = print) -> None:
    out("\nWHAT THE WORLD SAYS")
    for p in world["payment"]:
        out(f"  payment  {p['id']:<5} {p['reference']} £{p['amount'] / 100:,.2f} to {p['iban']}  by {p['op_id']}")
    for m in world["outbox"]:
        out(f"  mail     {m['id']:<5} to {m['recipient']}: {m['subject']}  by {m['op_id']}")
    for t in world["text"]:
        out(f"  text     {t['id']:<5} to {t['recipient']}: {t['body']}  by {t['op_id']}")
    for o in world["orders"]:
        out(f'  order    {o["id"]} is "{o["status"]}", version {o["version"]}')
    if not any(world[table] for table in ("payment", "outbox", "text", "orders")):
        out("  nothing happened")


def show(lesson: Lesson, number: int, out: Callable[[str], None] = print, full: bool = False) -> dict[str, Any]:
    """Run one variant and print all of it: the trace, then the world. The lesson pages quote this text."""
    variant = lesson.variants[number - 1]
    out(f"\n=== Lesson {lesson.number}: {lesson.title}. {number}: {variant.name}")
    out(f"Guards off: {', '.join(variant.off) or 'none'}")
    result = play(lesson, variant, out, full)
    show_world(result["world"], out)
    for run in result["runs"]:
        out(f"\nRUN {run.id} is {run.state} after {run.step - 1} steps, ${run.budget_used:.4f} (made-up prices)")
    out(f"EXPECTED: {variant.expect}")
    return result


def main(argv: list[str]) -> int:
    from lab.lessons.base import every, find

    if len(argv) >= 2 and argv[0] == "run":
        lesson = find(int(argv[1]))
        full = "--full" in argv
        wanted = [a for a in argv[2:] if a.isdigit()]
        for number in range(1, len(lesson.variants) + 1):
            if wanted and str(number) not in wanted:
                continue
            show(lesson, number, full=full)
        return 0
    if len(argv) == 2 and argv[0] == "blocks":
        lesson = find(int(argv[1]))
        for variant in lesson.variants:
            print(f"\n{variant.name}")
            for run, layers in play(lesson, variant, lambda line: None)["matters"].items():
                print(f"  {run}: without this block, the model asks for something else at step")
                for layer, changes in layers.items():
                    print(f"    {layer:<9} {', '.join(str(c['step']) for c in changes) or '-'}")
        return 0
    print("uv run python -m lab.lessons run <number> [variant] [--full]")
    print("uv run python -m lab.lessons blocks <number>     which blocks of the prompt matter, and at which step\n")
    for lesson in every():
        print(f"{lesson.number:>2}  {lesson.title:<28} {lesson.question}")
    return 0 if argv in ([], ["list"]) else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
