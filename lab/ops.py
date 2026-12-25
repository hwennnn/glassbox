"""One operation, from "the model asked for it" to "we know what happened".

    gate -> intent -> perform -> result

After a crash the journal says how far it came, and each case has its own answer:
a result is read back; no entry means nothing left this process; an intent alone means unknown.
"""

from typing import Any

from lab import blobs, events, faults, journal, volume
from lab.context import evidence
from lab.db import tx
from lab.heal import attempts
from lab.journal import Entry
from lab.policy import approvals, permissions
from lab.tools.base import Args, Context, Result, Tool

UNKNOWN_TRIES = 3  # after so many failed lookups, a person has to say


class NeedsPerson(Exception):
    """Nobody but a person can say whether this happened."""


class ComeBackLater(Exception):
    """The service that knows the answer is not reachable now."""


class Operation:
    def __init__(self, ctx: Context, tool: Tool | None, name: str, args: Any, cfg: dict[str, Any]):
        self.ctx, self.tool, self.name, self.args, self.cfg = ctx, tool, name, args, cfg

    def run(self) -> Entry:
        """Bring the operation to its end. Returns the entry that closed it."""
        history = journal.of(self.ctx.conn, self.ctx.run.id, self.ctx.op_id)
        if history and history[-1].phase in journal.CLOSED:
            self._say("result", "Already in the journal: read back, not done again", "skipped", {"replayed": True})
            return history[-1]
        if history:
            return self._out_of_unknown()
        refusal = self._gate()
        if refusal is not None:
            return self._close("failed", refusal)
        assert self.tool is not None
        self._point("before_intent")
        if self.tool.kind == "local":
            return self._local()
        if self.ctx.session.on("journal"):
            self._write("intent", {"args": self.args}, "phase.intent", f"About to call {self.name}")
        self._point("after_intent")
        result = attempts.run(self.ctx, self.tool, self._perform, self.cfg)
        self._say("perform", f"{self.name}: {result.text.splitlines()[0]}", "ok" if result.ok else "fail")
        self._point("reply_not_saved")
        if result.error == "ambiguous":
            why = {"args": self.args, "why": result.text}
            self._write(
                "unknown", why, "phase.result", f"{self.name}: no clear answer. It may have happened", "unknown"
            )
            return self._out_of_unknown()
        entry = self._close("result" if result.ok else "failed", result)
        self._point("after_result")
        return entry

    # --- gate ---

    def _gate(self) -> Result | None:
        """None means go. Otherwise the refusal, in words the model can act on."""
        if self.tool is None:
            self._gate_said([permissions.Rule("known-tool", "deny", f"there is no tool {self.name}")])
            return Result(f"ERROR: there is no tool called {self.name}.", ok=False, error="permanent")
        wrong = permissions.problems_with(self.tool, self.args)
        if wrong:
            self._gate_said([permissions.Rule("schema", "deny", wrong)])
            return Result(f"ERROR: {self.name}: {wrong}. Correct it and call again.", ok=False, error="permanent")
        rules = permissions.check(self.ctx, self.tool, self.args, self.cfg)
        decided = permissions.decision(rules)
        if decided.verdict == "ask":
            allowed, why = approvals.use(self.ctx, self.name, self.args)
            if allowed:
                rules.append(permissions.Rule("approval", "allow", why))
                self._gate_said(rules, permissions.Rule("approval", "allow", why))
                return None
            shown = approvals.shown_text(self.name, self.args)
            hours = self.cfg["approval_hours"]
            approval = approvals.ask(self.ctx, "action", self.name, self.args, shown, hours)
            rules.append(permissions.Rule("approval", "ask", why))
            self._gate_said(rules, permissions.Rule(decided.rule, "ask", f"{decided.because}. {why}"))
            text = f"WAITING FOR APPROVAL {approval}: {shown} The owner was asked. Nothing was done yet."
            return Result(text, {"approval": approval}, ok=False, error="needs_approval", then="needs_you")
        self._gate_said(rules, decided)
        if decided.verdict == "deny":
            text = f"DENIED {self.name}: {decided.because}. This is final; asking again changes nothing."
            return Result(text, ok=False, error="denied")
        return None

    def _gate_said(self, rules: list[permissions.Rule], decided: permissions.Rule | None = None) -> None:
        decided = decided or rules[0]
        status = {"allow": "ok", "ask": "info", "deny": "fail"}[decided.verdict]
        what = {"policy": [rule.as_json() for rule in rules], "tool": self.name, "args": self.args}
        self._say("gate", f"{self.name}: {decided.verdict}, because {decided.because}", status, what)

    # --- perform and close ---

    def _local(self) -> Entry:
        # The change and its record are one transaction, so there is never an unknown to resolve.
        with tx(self.ctx.conn):
            assert self.tool is not None
            if self.ctx.session.on("lease_fencing"):
                # A file cannot be rolled back, so a late worker must be stopped before it writes one.
                journal.check_lease(self.ctx.conn, self.ctx.run)
            result = self.tool.perform(self.ctx, self.args)
            entry = self._close("result" if result.ok else "failed", result)
        self._point("after_result")
        return entry

    def _out_of_unknown(self) -> Entry:
        """An intent without a result. Not failed, not done: find out."""
        assert self.tool is not None
        ctx = self.ctx
        if self.tool.kind == "read":
            result = attempts.run(ctx, self.tool, self._perform, self.cfg)
            return self._close("reconciled" if result.ok else "failed", result, {"how": "a read: just asked again"})
        if not ctx.session.on("reconcile"):
            return self._blind_retry()

        said = approvals.outcome_answer(ctx.conn, ctx.run.id, ctx.op_id)
        if said == "landed":
            result = Result(f"200 OK. {self._in_words()} The owner says it arrived.", {"world": [f"by {ctx.op_id}"]})
            return self._close("reconciled", result, {"how": "a person said it happened"})
        if said == "not_landed":
            # The answer was about the last try. This is a new one with its own intent, so if we die again
            # the old answer cannot be used for it.
            with tx(ctx.conn):
                approvals.spend_outcome(ctx.conn, ctx.run.id, ctx.op_id)
                again = {"args": self.args, "why": "a person said it did not happen"}
                self._write("intent", again, "phase.intent", f"About to call {self.name} once more")
            result = attempts.run(ctx, self.tool, self._perform, self.cfg)
            if result.error != "ambiguous":
                how = {"how": "a person said it did not happen, so it was done now"}
                return self._close("reconciled" if result.ok else "failed", result, how)

        reconcile = self.tool.reconcile or (lambda c, a: None)
        answer = reconcile(ctx, self.args)
        if answer is None:
            raise self._ask_person()
        if answer.ok or answer.error == "permanent":
            how = {"how": reconcile.__name__.replace("_", " ")}
            return self._close("reconciled" if answer.ok else "failed", answer, how)
        self._write("unknown", {"args": self.args, "why": answer.text}, "phase.result", "Still unknown", "unknown")
        tries = [e for e in journal.of(ctx.conn, ctx.run.id, ctx.op_id) if e.phase == "unknown"]
        if len(tries) >= UNKNOWN_TRIES:
            raise self._ask_person()
        raise ComeBackLater(f"{self.name} is unknown and {self.tool.service} does not answer")

    def _blind_retry(self) -> Entry:
        """The mistake: treat "no answer" as "it did not happen"."""
        assert self.tool is not None
        self._say("perform", f"{self.name}: no result found, so it is simply done again", "fail")
        result = Result("never tried", ok=False)
        for _ in range(self.cfg["retry_max"]):
            result = attempts.run(self.ctx, self.tool, self._perform, self.cfg)
            if result.error != "ambiguous":
                break
        return self._close("result" if result.ok else "failed", result)

    def _ask_person(self) -> NeedsPerson:
        shown = f"I tried this and never heard back: {self._in_words()} Did it arrive?"
        approvals.ask(self.ctx, "outcome", self.name, self.args, shown, None)
        return NeedsPerson(shown)

    def _in_words(self) -> str:
        if self.name == "text_send":
            return f"TEXT to {self.args['to']} handed to the network."
        return f"{self.name} {blobs.canonical(self.args)}."

    def _close(self, phase: str, result: Result, more: dict[str, Any] | None = None) -> Entry:
        """Save what came back. Long results go to disk, and outside text is kept as evidence."""
        payload: dict[str, Any] = {"args": self.args, "result": vars(result), **(more or {})}
        limit, text = self.cfg["spill_chars"], result.text
        if len(text) > limit and self.ctx.session.on("spill"):
            path = f"outputs/{self.ctx.op_id.replace(':', '-')}.txt"
            volume.write(self.ctx.run.id, path, text)
            kept = text[-self.cfg["spill_keep"] :]
            short = f"[{len(text)} characters. All of it is in {path}; use file_read. The end of it:]\n{kept}"
            payload |= {"full_text": text, "spilled_to": path, "result": {**vars(result), "text": short}}
        with tx(self.ctx.conn):
            words = f"{self.name}: {result.text.splitlines()[0]}"
            if more and "how" in more:
                words = f"Settled ({more['how']}). {words}"
            entry = self._write(phase, payload, "phase.result", words, "ok" if result.ok else "fail")
            if self.tool is not None and self.tool.evidence and result.ok:
                evidence.save(self.ctx.conn, self.ctx.run.id, self.name, text, result.trust, entry.event_seq)
        return entry

    # --- small helpers ---

    def _perform(self) -> Result:
        assert self.tool is not None
        return self.tool.perform(self.ctx, self.args)

    def _write(self, phase: str, payload: dict[str, Any], event: str, words: str, status: str = "ok") -> Entry:
        return journal.append(
            self.ctx.conn,
            self.ctx.run,
            op_id=self.ctx.op_id,
            step=self.ctx.step,
            kind="tool",
            tool=self.name,
            phase=phase,
            payload=payload,
            event=event,
            summary=words,
            status=status,
            args_hash=blobs.hash_of(self.args),
            fenced=self.ctx.session.on("lease_fencing"),
        )

    def _say(self, phase: str, words: str, status: str = "ok", more: dict[str, Any] | None = None) -> None:
        events.emit(
            self.ctx.conn,
            self.ctx.session.id,
            f"phase.{phase}",
            words,
            run_id=self.ctx.run.id,
            step=self.ctx.step,
            status=status,
            payload={"op_id": self.ctx.op_id, **(more or {})},
        )

    def _point(self, point: str) -> None:
        ctx = self.ctx
        service = self.tool.service if self.tool else None
        faults.pass_point(
            ctx.conn, ctx.session.id, ctx.run.id, ctx.step, ctx.run.lease_owner or "", point,
            tool=self.name, service=service, op_id=ctx.op_id,
        )  # fmt: skip


def skipped(ctx: Context, name: str, args: Args, why: str) -> Entry:
    """Every call the model made gets an answer, also the ones we never started."""
    history = journal.of(ctx.conn, ctx.run.id, ctx.op_id)
    if history:
        return history[-1]
    operation = Operation(ctx, None, name, args, {"spill_chars": 10_000})
    return operation._close("failed", Result(f"NOT DONE: {why}", ok=False, error="skipped"))
