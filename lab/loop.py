"""The loop: one step after another until the run parks, needs a person, or ends.

    claim -> deliver -> recall -> assemble -> fit -> send -> decide
          -> (gate -> intent -> perform -> result) for each call -> checkpoint -> check

Every step can be started again from the top. Each phase first looks in the journal, and what is there
is read back instead of done. So a new worker needs no message from the dead one.
"""

import re
import sqlite3
from dataclasses import asdict
from typing import Any

from lab import (
    agents,
    blobs,
    clock,
    config,
    events,
    faults,
    journal,
    leases,
    programs,
    runs,
    settings,
    turns,
    undo,
    volume,
)
from lab.calls import ModelCall, TooBig
from lab.db import new_id, tx
from lab.heal import evaluator, stuck
from lab.journal import Entry
from lab.model.openai_compatible import ModelDown
from lab.ops import ComeBackLater, NeedsPerson, Operation, skipped
from lab.policy import approvals, budget
from lab.policy.budget import NoMoney
from lab.runs import LostRun, Run
from lab.state import State, apply, fold
from lab.tools import client
from lab.tools.base import Context
from lab.tools.client import NotNow

ACCEPTS = re.compile(r"\s*accept\b", re.IGNORECASE)
HOW_TO_ACCEPT = 'Begin your answer with "accept" to take it as it is. Any other answer goes to the agent.'


class Stop(Exception):
    """Leave the loop. The run was already put into the state it should have."""


def drive(conn: sqlite3.Connection, run_id: str, worker_id: str) -> str:
    """Claim the run and work on it until there is nothing for a worker to do. Returns why it ended."""
    first_look = runs.get(conn, run_id)
    seconds = config.load(conn, runs.get_session(conn, first_look.session_id), first_look)["lease_seconds"]
    run = leases.claim(conn, run_id, worker_id, seconds)
    if run is None:
        return "not claimed: somebody else has it, or it is not ready"
    with leases.Heartbeat(run, seconds):
        worker = Worker(conn, run)
        try:
            worker.point("after_claim_pause")
            while True:
                worker.step()
        except Stop as stop:
            return str(stop)
        except LostRun as lost:
            # The fence refused us. This line is the only thing a late worker leaves behind.
            events.emit(
                conn,
                run.session_id,
                "lease.refused",
                f"{worker_id} is late and stops. {lost}",
                run_id=run_id,
                actor=worker_id,
                status="fail",
                payload={"lease_gen": run.lease_gen},
            )
            return str(lost)


class Worker:
    def __init__(self, conn: sqlite3.Connection, run: Run):
        self.conn, self.run = conn, run
        self.session = runs.get_session(conn, run.session_id)
        self.cfg = config.load(conn, self.session, run)
        self.outcome: str | None = None  # how the job ended, when the state alone does not say it
        self.program = programs.choose(conn, self.session, run)
        self.agent = self.program.build(agents.get(run.agent))
        self.fenced = self.session.on("lease_fencing")
        self.state = fold(journal.read(conn, run.id))
        volume.wake(conn, self.session.id, run.id, run.step)

    # --- one step ---

    def step(self) -> None:
        if runs.get(self.conn, self.run.id).pause_mode == "paused":
            self._let_go("Paused between two steps. No worker is needed for that")
        self.between_phases()
        # Read the journal again at each step: the state is always the fold, never something we remember.
        self.state = fold(journal.read(self.conn, self.run.id))
        seen_before = self._seen_before_step()
        try:
            self.deliver()
            reply = self.think()
            then = self.act(reply)
        except TooBig as error:
            self.end("failed", f"Refused before sending: {error}")
        except NoMoney as error:
            self.end("failed", f"Not enough money: {error}", say="budget.refused")
        except ModelDown as error:
            self.say("send", str(error), "fail")
            self.park_mid_step(f"the model does not answer: {error}")
        except NeedsPerson as error:
            self.hand_over(str(error))
        except NotNow as error:
            self.between_phases()  # it sees the same switch or the same cancel, and acts on it
            self._let_go(str(error))
        except (ComeBackLater, client.WorldAway) as error:
            self.park_mid_step(str(error))
        try:
            self.checkpoint(reply)
            self.check(then, seen_before)
        except client.WorldAway as error:
            # Everything of this step is in the journal, so it can end later. Without the world nobody can judge it.
            self.park_mid_step(str(error))

    def deliver(self) -> None:
        """What is new: the owner's words, why we woke, what the evaluator found."""
        op_id = self.op("deliver")
        if journal.of(self.conn, self.run.id, op_id):
            self.say("deliver", "Already delivered: read back", "skipped", {"replayed": True})
            return
        if self.run.step == 1:  # the world before this run did anything, so that a fork can begin here
            client.world(self.conn, self.session.id, "snapshot", {"label": f"{self.run.id}:0"})
        with tx(self.conn):
            rows = self.conn.execute(
                "SELECT * FROM inbound WHERE run_id = ? AND delivered_step IS NULL ORDER BY rowid", (self.run.id,)
            ).fetchall()
            notes = [
                {"title": row["kind"], "text": row["text"], "trust": row["trust"], "reason": "new since the last step"}
                for row in rows
            ]
            notes += [asdict(note) for note in self.agent.deliver(self.conn, self.session, self.run)]
            first = self.run.step == 1
            home = [asdict(note) for note in self.agent.home(self.conn, self.session, self.run)] if first else []
            # Marked as delivered in the transaction that writes them down, so nothing is lost or said twice.
            self.conn.execute(
                "UPDATE inbound SET delivered_step = ? WHERE run_id = ? AND delivered_step IS NULL",
                (self.run.step, self.run.id),
            )
            words = "; ".join(note["text"].splitlines()[0][:90] for note in notes) or "Nothing new"
            entry = self.write(op_id, "deliver", "result", {"notes": notes, "home": home}, "phase.deliver", words)
        apply(self.state, entry)
        self.between_phases()

    def think(self) -> Entry:
        """Ask the model, or read back what it said. A saved answer is never sampled again: the new one
        could differ, and half of the old one may already be done."""
        op_id = self.op("model")
        for entry in journal.of(self.conn, self.run.id, op_id):
            if entry.phase == "result":
                words = f"Read back, no tokens spent: {entry.payload['text']}"
                self.say("decide", words, "skipped", {"replayed": True})
                self._fold_unless_there(entry)
                return entry
        call = ModelCall(self.conn, self.session, self.run, self.agent, self.state, self.cfg, self.say)
        parts = call.gather()
        self.between_phases()
        parts, built = call.fit(parts)
        self.between_phases()
        entry = call.send(parts, built)
        self._fold_unless_there(entry)
        self.between_phases()
        return entry

    def act(self, reply: Entry) -> dict[str, Any] | None:
        """Carry out what was asked, in order. Returns what the run should do next, if a tool said so."""
        then: dict[str, Any] | None = None
        tools = {tool.name: tool for tool in self.agent.tools}
        for index, asked in enumerate(reply.payload["calls"]):
            context = Context(self.conn, self.session, self.run, self.run.step, self.op(str(index)))
            if then is not None:
                entry = skipped(context, asked["name"], asked["args"], "an earlier call in this step stopped the run")
            else:
                self.between_phases()  # the last look at cancel and at the kill switch before an effect
                tool = programs.tool_for(self.session, self.program, tools, asked["name"])
                entry = Operation(context, tool, asked["name"], asked["args"], self.cfg).run()
            if undo.refused(entry) and self._whole_or_nothing():
                why = f"{asked['name']} was refused: {entry.payload['result']['text'].splitlines()[0]}"
                self.end("failed", f"The job cannot be done. {why}. {self._take_back(why)}")
            result = entry.payload["result"]
            if result["then"] and then is None:
                then = {"do": result["then"], "op_id": entry.op_id, "ok": result["ok"], **result["data"]}
        return then

    def _whole_or_nothing(self) -> bool:
        return self.cfg["all_or_nothing"] and self.session.on("undo")

    def _take_back(self, why: str) -> str:
        """Run the opposite of each thing that was done, newest first. Returns what came of it, in words.

        Nothing here remembers how far it came. The list is made from the journal, and an opposite that is in the
        journal already is read back, so a new worker may simply begin at the top.
        """
        back, stays = undo.plan(self.conn, self.run)
        self._emit("undo.started", f"{why}. {len(back)} thing(s) to take back, newest first", "info")
        failed = []
        for opposite in back:
            # A wish to stop must not stop this half way, so it counts as settling what was under way.
            name = undo.op_id(self.run, self.run.step, opposite)
            context = Context(self.conn, self.session, self.run, self.run.step, name, cancelling=True)
            entry = Operation(context, opposite.tool, opposite.tool.name, opposite.args, self.cfg).run()
            if not entry.payload["result"]["ok"]:
                failed.append(f"{opposite.of.tool}: {entry.payload['result']['text'].splitlines()[0]}")
        words = f"{len(back) - len(failed)} of {len(back)} things were taken back"
        words += f". Not taken back: {'; '.join(failed)}" if failed else ""
        words += f". {len(stays)} message(s) went out and stay out" if stays else ""
        if self.session.on("evaluator"):  # the same judge as for a job that is done
            world = client.world(self.conn, self.session.id, "all")
            wrong = [f for f in evaluator.judge(world, self.run.acceptance, "done") if not f["ok"]]
            words += "".join(f". WRONG: {f['says']}, but {f['found']}" for f in wrong)
            failed += [f["says"] for f in wrong]
        self._emit("undo.done", words, "fail" if failed else "ok")
        # What stays out in the world was not taken back, so only a clean undo has this name.
        self.outcome = None if failed or stays else "taken_back"
        return words

    def checkpoint(self, reply: Entry) -> None:
        """Save the state in one piece. It is only a shortcut for people and forks; the journal could rebuild it."""
        self.point("before_checkpoint")
        entries = journal.read(self.conn, self.run.id)
        self.state = fold(entries)
        with tx(self.conn):
            if self.fenced:
                journal.check_lease(self.conn, self.run)
            self.agent.step_ended(self.conn, self.session, self.run, reply.payload["text"])
            self.conn.execute(
                "INSERT OR REPLACE INTO checkpoint VALUES (?, ?, ?, ?, ?, ?)",
                (
                    self.run.id,
                    self.run.step,
                    entries[-1].seq,
                    blobs.put_json(self.conn, self.state.as_json()),
                    self.state.hash(),
                    clock.now(self.conn, self.session.id),
                ),
            )
            self.say("checkpoint", f"Saved after journal entry {entries[-1].seq}", more={"hash": self.state.hash()})
        client.world(self.conn, self.session.id, "snapshot", {"label": f"{self.run.id}:{self.run.step}"})
        if self.run.step % self.cfg["volume_every"] == 0:
            volume.checkpoint(self.conn, self.session.id, self.run.id, self.run.step, f"after step {self.run.step}")
        self.between_phases()

    # --- check: what does the run do now? ---

    def check(self, then: dict[str, Any] | None, seen_before: int) -> None:
        """Look at the world and at the progress, not at what the agent says about them."""
        idle = stuck.idle_after(self.state, seen_before)
        counts = {"idle_steps": idle, "nudges": self.state.nudges, "repairs": self.state.repairs}
        do = then["do"] if then else None

        broken = self._broken_promises()
        if broken:
            words = "; ".join(f"{f['says']}: {f['found']}" for f in broken)
            self._ask(f"Something that must always hold is broken. {words}. How shall I go on? {HOW_TO_ACCEPT}")
            self.next_step("needs_you", counts, f"A rule is broken: {words}", "fail", findings=broken)
        elif do == "finish":
            self._finish(counts)
        elif do == "park":
            assert then is not None
            self._park(then["wait"], counts)
        elif do == "needs_you":
            assert then is not None
            if "question" in then:
                self._ask(then["question"], then["op_id"])
            self.next_step("needs_you", counts, "Waiting for a person. No worker, no tokens")
        elif not self.agent.tools:
            self.next_step("done", counts, "Answered. It has no tools, so there is nothing more it could do")
        elif self.run.step >= self.cfg["max_steps"]:
            self.next_step("failed", counts, f"Step limit of {self.cfg['max_steps']} reached", "fail")
        else:
            self._go_on(counts)

    def _go_on(self, counts: dict[str, int]) -> None:
        verdict = "ok"
        if self.session.on("stuck_detection"):
            verdict = stuck.verdict(counts["idle_steps"], counts["nudges"], self.cfg)
        if verdict == "ok":
            words = f"Go on. {counts['idle_steps']} step(s) in a row without anything new"
            self.next_step("running", counts, words)
            return
        note = stuck.finding(self.state, self.run.step, counts["idle_steps"])
        if verdict == "nudge":
            counts = {**counts, "idle_steps": 0, "nudges": counts["nudges"] + 1}
            self.next_step("running", counts, note, "fail", tell=[note])
        else:
            self._ask(f"I am going in circles and telling me did not help. {note} What shall I do?")
            counts = {**counts, "idle_steps": 0, "nudges": 0}
            self.next_step("needs_you", counts, "Stuck again: a person decides", "fail")

    def _finish(self, counts: dict[str, int]) -> None:
        """The agent says it is done. That is a claim, and the world is the judge."""
        if not self.session.on("evaluator"):
            self.next_step("done", counts, "Done, because the agent says so. Nobody looked")
            return
        findings = evaluator.judge(client.world(self.conn, self.session.id, "all"), self.run.acceptance, "done")
        accepted = [f for f in findings if not f["ok"] and self._person_knows(f)]
        wrong = [f for f in findings if not f["ok"] and f not in accepted]
        if not wrong:
            words = f"Done: {len(findings) - len(accepted)} of {len(findings)} checks hold in the world"
            if accepted:
                words += ". You were told about the rest: " + "; ".join(f"{f['says']}: {f['found']}" for f in accepted)
            self.next_step("done", counts, words, findings=findings)
            return
        notes = [f"NOT DONE: {f['says']}. Found: {f['found']}." for f in wrong]
        words = f"The agent claimed to be done. {len(wrong)} of {len(findings)} checks fail: {' '.join(notes)}"
        if all(f["mendable"] for f in wrong) and counts["repairs"] < self.cfg["repair_limit"]:
            counts = {**counts, "repairs": counts["repairs"] + 1}
            self.next_step("running", counts, words, "fail", tell=notes, findings=findings)
        else:
            why = f"I tried {counts['repairs']} repair(s) and" if counts["repairs"] else "I cannot undo this:"
            self._ask(f"{why} it is not right. {' '.join(notes)} What now? {HOW_TO_ACCEPT}")
            self.next_step("needs_you", {**counts, "repairs": 0}, words, "fail", findings=findings)

    def _person_knows(self, finding: dict[str, Any]) -> bool:
        """Damage a person was shown and took as it is. Asking again would only teach them to stop reading.

        Only a plain yes counts, and code reads it, not the model. "Not acceptable" is an answer too.
        """
        asked = approvals.for_run(self.conn, self.run.id)
        # A payment that is missing because a person said no to it is not a mistake that the agent can mend.
        if finding["check"] == "paid" and finding["mendable"]:
            invoice = finding["says"].split()[0]
            if any(row["state"] == "denied" and row["tool"] == "bank_pay" and invoice in row["shown"] for row in asked):
                return True
        return any(
            finding["found"] in row["shown"] and row["state"] == "answered" and ACCEPTS.match(row["answer"] or "")
            for row in asked
        )

    def _broken_promises(self) -> list[dict[str, Any]]:
        """Checks that must hold after every step that touched the world."""
        touched = any(
            op["phase"] in journal.CLOSED and op_id.startswith(f"{self.run.id}:{self.run.step}:")
            and any(t.name == op["tool"] and t.kind == "effect" for t in self.agent.tools)
            for op_id, op in self.state.ops.items()
        )  # fmt: skip
        if not touched or not self.session.on("evaluator") or not self.run.acceptance:
            return []
        world = client.world(self.conn, self.session.id, "all")
        broken = [f for f in evaluator.judge(world, self.run.acceptance, "always") if not f["ok"]]
        return [f for f in broken if not self._person_knows(f)]

    def _park(self, wait: dict[str, Any], counts: dict[str, int]) -> None:
        if wait["hours"] is None:  # a chat: only mail wakes it, and no clock runs for it
            wake_at, until = None, "Wakes when mail comes"
        else:
            wake_at = clock.now(self.conn, self.session.id) + wait["hours"] * clock.HOUR
            until = f"Wakes at {clock.show(wake_at)} at the latest"
        kind = "event" if wait["mail_from"] else "timer"
        words = f"Asleep: {wait['reason']}. No worker, no tokens. {until}"
        # The copy of the disk is made before the run lets go, while the disk is still ours.
        if self.fenced:
            journal.check_lease(self.conn, self.run)
        volume.sleep(self.conn, self.session.id, self.run.id, self.run.step)
        with tx(self.conn):
            self._add_wait(kind, {"sender": wait["mail_from"]}, wake_at, wait["reason"])
            self.next_step("parked", counts, words, wake_at=wake_at, wait_reason=wait["reason"], leave=False)
        raise Stop(words)

    # --- leaving ---

    def next_step(
        self,
        state: str,
        counts: dict[str, int],
        words: str,
        status: str = "ok",
        *,
        tell: list[str] | None = None,
        findings: list[dict[str, Any]] | None = None,
        leave: bool = True,
        **more: Any,
    ) -> None:
        """End the step: the verdict, the note to the model and the new state of the run are one transaction."""
        with tx(self.conn):
            state, words = self._still(state, words)
            if state == "ready":
                more = {}  # it does not go to sleep, so there is no time to wake at
            self.write(
                self.op("check"), "note", "result", {**counts, "findings": findings or []}, "phase.check", words, status
            )
            for note in tell or []:
                approvals.tell(self.conn, self.run.id, "finding", note)
            new: dict[str, Any] = {"state": state, "step": self.run.step + 1, **more}
            if state != "running":
                new |= {"lease_owner": None, "lease_expires_at": None}
                new.setdefault("wait_reason", words if state == "needs_you" else None)
                self._run_event(state, words)
            if state in runs.FINAL:
                budget.release(self.conn, self.session, self.run)
            if self.conn.execute("SELECT pause_mode FROM run WHERE id = ?", (self.run.id,)).fetchone()[0] == "step":
                new["pause_mode"] = "paused"
            self.run = runs.change(self.conn, self.run, fenced=self.fenced, **new)
        if state != "running" and leave:
            raise Stop(words)

    def end(self, state: str, words: str, say: str = "run.ended") -> None:
        """End the run in the middle of a step."""
        with tx(self.conn):
            if say != "run.ended":
                self._emit(say, words, "fail")
            budget.release(self.conn, self.session, self.run)
            self.conn.execute(
                "UPDATE approval SET state = 'expired' WHERE run_id = ? AND state = 'open'", (self.run.id,)
            )
            self._give_back(state, words, wait_reason=words, cancel_requested=0, outcome=self.outcome)
        raise Stop(words)

    def hand_over(self, words: str) -> None:
        """Stop inside a step for a person. The step number stays, so the next worker takes it up where it is."""
        self._give_back("needs_you", words, wait_reason=words)
        raise Stop(words)

    def park_mid_step(self, why: str) -> None:
        wake_at = clock.now(self.conn, self.session.id) + clock.HOUR
        with tx(self.conn):
            self._add_wait("timer", {"quiet": True}, wake_at, why)
            self._give_back("parked", why, wake_at=wake_at, wait_reason=why)
        raise Stop(why)

    def _let_go(self, words: str) -> None:
        """Nothing is wrong with the run. It only may not go on now, and needs no worker for that."""
        self._give_back("ready", words)
        raise Stop(words)

    def _give_back(self, state: str, words: str, **more: Any) -> None:
        """Let go of the run without ending its step. `Stop` is raised by the caller, after the commit."""
        with tx(self.conn):
            rests, words = self._still(state, words, inside_a_step=True)
            self._run_event(rests, words)
            new = more if rests == state else {}
            self.run = runs.change(
                self.conn, self.run, fenced=self.fenced, state=rests, lease_owner=None, lease_expires_at=None, **new
            )

    def _still(self, state: str, words: str, inside_a_step: bool = False) -> tuple[str, str]:
        """Is there still a reason to rest? Asked inside the transaction that writes the new state.

        The owner sees the question on the screen before this worker is out of the door, and may answer at
        once. They find the run "running", so they do not wake it. If nobody looked here, the answer would lie
        there and the run would wait for ever for something that has already come.
        """
        news = None
        if state in ("needs_you", "parked"):
            if self.conn.execute("SELECT cancel_requested FROM run WHERE id = ?", (self.run.id,)).fetchone()[0]:
                news = "Cancel was asked while the run was on its way to rest"
            elif state == "needs_you" and not approvals.waiting(self.conn, self.run.id):
                news = "The answer came before the run had stopped"
            elif state == "parked" and not inside_a_step and self._unheard():
                news = "Something new came while the run was going to sleep"
        elif state == "done" and self._unheard():
            return "running", f"{words}. But the owner wrote meanwhile, so the run goes on"
        if news is None:
            return state, words
        self.conn.execute("UPDATE wait SET state = 'done' WHERE run_id = ? AND state = 'open'", (self.run.id,))
        return "ready", news

    def _unheard(self) -> bool:
        """Words that were left for the run and not delivered yet."""
        row = self.conn.execute("SELECT 1 FROM inbound WHERE run_id = ? AND delivered_step IS NULL", (self.run.id,))
        return row.fetchone() is not None

    # --- between phases: pause, cancel, kill switch ---

    def between_phases(self) -> None:
        clock.pause(self.cfg["pace_ms"])
        self._next_turn()
        if self.fenced:
            journal.check_lease(self.conn, self.run)  # saves a late worker some work; the writes check again
        while True:
            if settings.stopped(self.conn):
                self._let_go("The kill switch is on")
            row = self.conn.execute(
                "SELECT pause_mode, cancel_requested FROM run WHERE id = ?", (self.run.id,)
            ).fetchone()
            if row["cancel_requested"]:
                self._cancel()
            if row["pause_mode"] == "phase":  # one phase further, then stand still again
                self.conn.execute("UPDATE run SET pause_mode = 'paused' WHERE id = ?", (self.run.id,))
                return
            if row["pause_mode"] != "paused":
                return
            clock.pause(50)
            self._next_turn()

    def _next_turn(self) -> None:
        if turns.taken():
            turns.wait()
            # The others may have moved the clock while we stood still. Do not leave it to the moment of the next beat.
            leases.renew(self.conn, self.run, self.cfg["lease_seconds"])

    def _cancel(self) -> None:
        """Nothing new is started. What was under way is settled first, so that the end is honest.

        The wish to cancel is cleared together with the end of the run and not here: if this worker dies on the
        way, the next one must still know that it was asked.
        """
        notes = []
        tools = {tool.name: tool for tool in self.agent.tools}
        for op_id, op in fold(journal.read(self.conn, self.run.id)).ops.items():
            if op["phase"] in journal.CLOSED or op["phase"] == "held" or ":undo-" in op_id:
                continue
            context = Context(self.conn, self.session, self.run, self.run.step, op_id, cancelling=True)
            try:
                tool = programs.tool_for(self.session, self.program, tools, op["tool"])
                entry = Operation(context, tool, op["tool"], op["args"], self.cfg).run()
                notes.append(f"{op['tool']} was under way: {entry.payload['result']['text']}")
            except NotNow as error:
                self._let_go(str(error))  # the kill switch. The wish to cancel stays, for the next worker
            except (NeedsPerson, ComeBackLater):
                notes.append(f"{op['tool']} was under way and nobody knows if it happened")
        effects = [
            t for op in self.state.ops.values() for t in [op["tool"]]
            if op["phase"] in ("result", "reconciled") and t in tools and tools[t].kind == "effect"
        ]  # fmt: skip
        words = "Cancelled. " + (" ".join(notes) or "Nothing was under way.")
        if effects and self._whole_or_nothing():
            try:
                self.end("cancelled", f"{words} {self._take_back('You said stop')}.")
            except NotNow as error:
                self._let_go(str(error))
            except NeedsPerson as error:
                self.hand_over(str(error))
            except ComeBackLater as error:
                self.park_mid_step(str(error))
        if effects:
            words += f" {len(effects)} thing(s) done before stay done."
        self.end("cancelled", words)

    # --- small helpers ---

    def op(self, name: str) -> str:
        return f"{self.run.id}:{self.run.step}:{name}"

    def say(self, phase: str, words: str, status: str = "ok", more: Any = None, payload: Any = None) -> None:
        self._emit(f"phase.{phase}", words, status, payload if payload is not None else more)

    def _emit(self, type: str, words: str, status: str = "ok", payload: Any = None) -> None:
        events.emit(
            self.conn,
            self.session.id,
            type,
            words,
            run_id=self.run.id,
            step=self.run.step,
            status=status,
            payload=payload,
        )

    def _run_event(self, state: str, words: str) -> None:
        status = {"failed": "fail", "needs_you": "info", "parked": "info"}.get(state, "ok")
        self._emit(f"run.{state}", words, status)

    def write(
        self, op_id: str, kind: str, phase: str, payload: dict[str, Any], event: str, words: str, status: str = "ok"
    ) -> Entry:
        return journal.append(
            self.conn, self.run, op_id=op_id, step=self.run.step, kind=kind, phase=phase, payload=payload,
            event=event, summary=words, status=status, fenced=self.fenced,
        )  # fmt: skip

    def point(self, name: str) -> None:
        faults.pass_point(self.conn, self.session.id, self.run.id, self.run.step, self.run.lease_owner or "", name)

    def _fold_unless_there(self, entry: Entry) -> None:
        if not any(turn.event == entry.event_seq for turn in self.state.turns):
            apply(self.state, entry)

    def _seen_before_step(self) -> int:
        """How much was known when this step began, also if this step already ran partly."""
        earlier = [entry for entry in journal.read(self.conn, self.run.id) if entry.step < self.run.step]
        return len(fold(earlier, State()).seen)

    def _ask(self, question: str, op_id: str | None = None) -> None:
        context = Context(self.conn, self.session, self.run, self.run.step, op_id or self.op("check"))
        approvals.ask(context, "question", None, {"question": question}, question, None)

    def _add_wait(self, kind: str, match: dict[str, Any], wake_at: float | None, reason: str) -> None:
        self.conn.execute(
            "INSERT INTO wait(id, run_id, kind, match_json, wake_at, reason) VALUES (?, ?, ?, ?, ?, ?)",
            (new_id(self.conn, "w"), self.run.id, kind, blobs.canonical(match), wake_at, reason),
        )
