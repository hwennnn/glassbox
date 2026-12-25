"""Asking the model: build the prompt, make it fit, set money aside, save the bytes, send, save the answer."""

import json
import sqlite3
from collections import Counter
from dataclasses import asdict
from typing import Any

from lab import blobs, clock, faults, journal, model, turns
from lab.agents import Agent
from lab.context import cache, compact, evidence
from lab.context.assemble import Assembled, Parts, assemble
from lab.context.tokens import count
from lab.db import new_id, tx
from lab.journal import Entry
from lab.policy import budget
from lab.runs import Run, Session
from lab.state import State, apply


class TooBig(Exception):
    """The prompt does not fit, and there is nothing left to take out. Refused before sending."""


class ModelCall:
    def __init__(
        self,
        conn: sqlite3.Connection,
        session: Session,
        run: Run,
        agent: Agent,
        state: State,
        cfg: dict[str, Any],
        say: Any,
    ):
        self.conn, self.session, self.run, self.agent = conn, session, run, agent
        self.state, self.cfg, self.say = state, cfg, say
        self.fenced = session.on("lease_fencing")

    # --- recall and assemble ---

    def gather(self) -> Parts:
        """Collect what the prompt needs besides the state. Memory is asked here; it goes in at the tail."""
        run, cfg = self.run, self.cfg
        words = self._newest_words()
        recalled = self.agent.recall(self.conn, self.session, run, f"{run.goal}\n{words}")
        hits = []
        if self.state.summaries:
            shown = {turn.event for turn in self.state.live_turns()}
            hits = [h for h in evidence.search(self.conn, run.id, words, 2) if h["origin_event"] not in shown][:1]
        found = f"{len(recalled.chosen)} memories, {len(hits)} pieces of history"
        left = f"; {len(recalled.left_out)} left out" if recalled.left_out else ""
        payload = {
            "chosen": [asdict(n) for n in recalled.chosen],
            "left_out": [asdict(n) for n in recalled.left_out],
            "evidence": [h["id"] for h in hits],
        }
        self.say("recall", found + left, payload=payload)
        rules = self.agent.rules(self.conn, self.session, run)
        fresh = self.conn.execute("SELECT budget_limit - budget_used AS left FROM run WHERE id = ?", (run.id,))
        return Parts(
            step=run.step,
            model=self.session.model,
            seed=cfg.get("seed", 7),
            goal=run.goal,
            rules=f"{rules}\n{cfg['extra_rules']}".strip(),
            tools=[tool.schema() for tool in self.agent.tools],
            now=clock.now(self.conn, self.session.id),
            money_left=round(fresh.fetchone()["left"], 4),
            max_steps=cfg["max_steps"],
            recalled=[asdict(note) for note in recalled.chosen],
            recall_left_out=[asdict(note) for note in recalled.left_out],
            evidence=hits,
            pins_on=self.session.on("pinned_facts"),
            stable_prefix=self.session.on("stable_prefix"),
            mark_outside=self.session.on("provenance"),
            overrides=[o for o in cfg.get("overrides", []) if o["from_step"] <= run.step],
            reserved_output=cfg["reserved_output"],
        )

    def _newest_words(self) -> str:
        for turn in reversed(self.state.turns):
            if turn.role == "assistant":
                return turn.text + " " + " ".join(blobs.canonical(call["args"]) for call in turn.calls)
        return self.run.goal

    # --- fit ---

    def room(self) -> int:
        return self.cfg["window"] - self.cfg["reserved_output"] - self.cfg["safety_margin"]

    def fit(self, parts: Parts) -> tuple[Parts, Assembled]:
        """Too long? First a summary of older steps, then the helpful extras, then refuse."""
        built = assemble(self.state, parts)
        layers = Counter(block.layer for block in built.blocks)
        what = ", ".join(f"{n} {layer}" for layer, n in layers.items())
        self.say("assemble", f"{len(built.blocks)} blocks: {what}. {len(built.dropped)} left out")
        room, ceiling = self.room(), self.room() * self.cfg["compact_at"]
        up_to = compact.boundary(self.state, self.run.step, self.cfg["keep_steps"])
        forced = self.cfg["compact_at_step"] == self.run.step
        if up_to is not None and (built.tokens > ceiling or forced):
            reason = "a lesson asked for it here" if forced else f"{built.tokens} tokens, over {ceiling:.0f}"
            built = self._compact(parts, up_to, built, reason)
        for layer in ("evidence", "memory", "plan"):
            if built.tokens <= room:
                break
            parts = Parts(**{**asdict(parts), "skip_layers": [*parts.skip_layers, layer]})
            built = assemble(self.state, parts)
        if built.tokens > room:
            raise TooBig(f"the prompt needs {built.tokens} tokens and there is room for {room}")
        words = f"{built.tokens} of {room} tokens; {self.cfg['reserved_output']} kept free for the answer"
        self.say("fit", words, payload={"tokens": built.tokens, "room": room, "ceiling": ceiling})
        return parts, built

    def _compact(self, parts: Parts, up_to: int, before: Assembled, reason: str) -> Assembled:
        covered = compact.turns_to_cover(self.state, up_to)
        up_to_event = covered[-1].event
        op_id = f"{self.run.id}:{self.run.step}:compact"
        request = compact.request(self.state, up_to, self.run.goal, self.session.model, parts.seed)
        # Idempotent by (run, last event covered): if a worker died after saving, this finds its summary.
        row = compact.saved(self.conn, self.run.id, up_to_event)
        if row is None:
            self.say("compact", f"Asking for a summary of steps up to {up_to}, because {reason}")
            call_id, reply = self._send_summary(op_id, request, parts)
            bad = compact.problems(reply)
            if bad:
                self.say("compact", f"Summary refused, fields missing: {', '.join(bad)}. Old context kept", "fail")
                return before
            faults.pass_point(
                self.conn, self.session.id, self.run.id, self.run.step, self.run.lease_owner or "", "mid_compaction"
            )
            with tx(self.conn):
                summary_id = new_id(self.conn, "c")
                payload = {"id": summary_id, "up_to_step": up_to, "text": reply, "reason": reason}
                payload |= {"call_id": call_id, "seed": parts.seed}  # enough to build the request again
                entry = self._journal(
                    op_id, "compact", "result", payload, "phase.compact", f"Summary {summary_id} saved"
                )
                self.conn.execute(
                    "INSERT INTO compaction(id, run_id, up_to_step, up_to_event, input_hash, summary_ref,"
                    " tokens_before, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        summary_id,
                        self.run.id,
                        up_to,
                        up_to_event,
                        blobs.hash_of(request),
                        blobs.put(self.conn, reply),
                        before.tokens,
                        clock.now(self.conn, self.session.id),
                    ),
                )
                again = [asdict(note) for note in self.agent.compacted(self.conn, self.session, self.run)]
                told = None
                if again:
                    given = {"notes": again, "home": []}
                    words = f"Told again after the summary: {', '.join(note['title'] for note in again)}"
                    told = self._journal(f"{op_id}:told", "deliver", "result", given, "phase.compact", words)
            apply(self.state, entry)
            if told:
                apply(self.state, told)
        built = assemble(self.state, parts)
        self.conn.execute(
            "UPDATE compaction SET tokens_after = ? WHERE run_id = ? AND up_to_event = ?",
            (built.tokens, self.run.id, up_to_event),
        )
        total = len(self.state.pinned)
        lost = compact.missing_pins(self.state, built.request)
        words = (
            f"{before.tokens} -> {built.tokens} tokens. {total - len(lost)} of {total} exact facts still in the prompt"
        )
        self.say("compact", words, "fail" if lost else "ok", {"missing": lost})
        return built

    def _send_summary(self, op_id: str, request: str, parts: Parts) -> tuple[str, str]:
        """A call like any other: it costs money, and that money is set aside first."""
        tokens = count(request)
        worst = cache.price(self.cfg, plain=tokens, written=0, cached=0, output=600)
        self._settle_lost_summary()
        with tx(self.conn):  # together: money that is set aside with no call to show for it would never come back
            budget.reserve(self.conn, self.session, self.run, worst)
            call_id = new_id(self.conn, "m")
            self._save_request(call_id, "compact", request, tokens, None)
        reply = model.complete(self.session.model, request)
        self._still_ours()
        output = reply.tokens_output or count(reply.text)
        cost = cache.price(self.cfg, plain=reply.tokens_input or tokens, written=0, cached=0, output=output)
        clock.advance(self.conn, 6)
        with tx(self.conn):
            budget.settle(self.conn, self.session, self.run, worst, cost)
            self._save_reply(call_id, reply, tokens, 0, 0, output, cost)
            # Written now and not with the summary: a worker that dies in between has spent the money all the same.
            self._journal(
                op_id, "compact", "paid", {"cost": cost, "call_id": call_id}, "phase.compact", f"It cost ${cost:.4f}"
            )
        return call_id, reply.text

    # --- send ---

    def send(self, parts: Parts, built: Assembled) -> Entry:
        """The exact bytes are saved before they leave. After a crash we know what was asked, if not the answer."""
        op_id, now = f"{self.run.id}:{self.run.step}:model", clock.now(self.conn, self.session.id)
        before = self._last_manifest()
        plan = cache.plan(self.conn, self.session.id, built.blocks, before, self.cfg, now)
        worst = cache.price(self.cfg, plain=0, written=built.tokens, cached=0, output=self.cfg["reserved_output"])
        self._settle_lost_call(op_id)
        call_id = new_id(self.conn, "m")
        with tx(self.conn):
            budget.reserve(self.conn, self.session, self.run, worst)
            self._save_request(call_id, "step", built.request, built.tokens, plan)
            self._save_manifest(call_id, built, plan, before)
            given = {**asdict(parts), "rules": None, "tools": None}
            refs = {"rules": blobs.put(self.conn, parts.rules), "tools": blobs.put_json(self.conn, parts.tools)}
            payload = {"call_id": call_id, "worst": worst, "parts": given, "refs": refs}
            words = f"{self.session.model}: {built.tokens} tokens sent, ${worst:.4f} set aside"
            self._journal(op_id, "model", "intent", payload, "phase.send", words)
        reply = model.complete(self.session.model, built.request)
        self._still_ours()
        if self.cfg["model_ms"] and not turns.taken():
            clock.pause(self.cfg["model_ms"])
        output = reply.tokens_output or count(reply.text + blobs.canonical(reply.calls))
        cached, written, plain = plan.cached, plan.written, plan.plain
        if reply.tokens_input is not None:  # a live model says what it really read
            cached, written = reply.tokens_cached or 0, 0
            plain = reply.tokens_input - cached
        cost = cache.price(self.cfg, plain=plain, written=written, cached=cached, output=output)
        clock.advance(self.conn, 4)
        with tx(self.conn):
            budget.settle(self.conn, self.session, self.run, worst, cost)
            self._save_reply(call_id, reply, plain, cached, written, output, cost)
            cache.keep(
                self.conn, self.session.id, plan, self.cfg["cache_seconds"], clock.now(self.conn, self.session.id)
            )
            calls = [{"id": f"{self.run.id}:{self.run.step}:{i}", **call} for i, call in enumerate(reply.calls)]
            payload = {
                "call_id": call_id,
                "text": reply.text,
                "calls": calls,
                "cost": cost,
                "rules": reply.rules,
                "alternatives": reply.alternatives,
            }
            names = ", ".join(call["name"] for call in calls) or "nothing"
            return self._journal(
                op_id, "model", "result", payload, "phase.decide", f"{reply.text} It asks for: {names}"
            )

    def _still_ours(self) -> None:
        """Did we lose the run while the model was thinking? Then the next worker has already counted this call, at
        its worst case. Counting it again, or moving everybody's clock, is not for us."""
        if self.fenced:
            journal.check_lease(self.conn, self.run)

    def _settle_lost_call(self, op_id: str) -> None:
        """An earlier worker sent this and died. Asking again changes nothing in the world, but it was billed."""
        for entry in journal.of(self.conn, self.run.id, op_id):
            call = self.conn.execute(
                "SELECT cost FROM model_call WHERE call_id = ?", (entry.payload["call_id"],)
            ).fetchone()
            if entry.phase == "intent" and call["cost"] is None:
                self._count_as_lost(op_id, "model", entry.payload["call_id"], entry.payload["worst"])

    def _settle_lost_summary(self) -> None:
        """The same for a summary that an earlier worker asked for and did not live to read."""
        lost = self.conn.execute(
            "SELECT call_id, estimate FROM model_call WHERE run_id = ? AND purpose = 'compact' AND cost IS NULL",
            (self.run.id,),
        ).fetchall()
        for row in lost:
            worst = cache.price(self.cfg, plain=row["estimate"], written=0, cached=0, output=600)
            self._count_as_lost(f"{self.run.id}:{self.run.step}:compact", "compact", row["call_id"], worst)

    def _count_as_lost(self, op_id: str, kind: str, call_id: str, worst: float) -> None:
        words = f"An earlier call never came back. Counted at its worst case, ${worst:.4f}"
        with tx(self.conn):
            budget.settle(self.conn, self.session, self.run, worst, worst)
            self.conn.execute("UPDATE model_call SET cost = ? WHERE call_id = ?", (worst, call_id))
            given = {"cost": worst, "call_id": call_id, "why": "no answer"}
            entry = self._journal(op_id, kind, "paid", given, "phase.send", words, "unknown")
        apply(self.state, entry)

    # --- writing it down ---

    def _last_manifest(self) -> list[sqlite3.Row]:
        row = self.conn.execute(
            "SELECT call_id FROM model_call WHERE run_id = ? AND purpose = 'step' AND reply_ref IS NOT NULL"
            " ORDER BY rowid DESC LIMIT 1",
            (self.run.id,),
        ).fetchone()
        if row is None:
            return []
        return self.conn.execute(
            "SELECT * FROM manifest WHERE call_id = ? ORDER BY block_no", (row["call_id"],)
        ).fetchall()

    def _save_request(
        self, call_id: str, purpose: str, request: str, tokens: int, plan: cache.CachePlan | None
    ) -> None:
        self.conn.execute(
            "INSERT INTO model_call(call_id, run_id, step, purpose, model, mode, request_ref, prefix_hash,"
            " broke_at_block, broke_why, window, reserved_output, estimate, at,"
            " prices_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                call_id,
                self.run.id,
                self.run.step,
                purpose,
                self.session.model,
                model.mode(self.session.model),
                blobs.put(self.conn, request, "application/json"),
                plan.prefixes[-1] if plan else None,
                plan.broke_at if plan else None,
                plan.broke_why if plan else None,
                self.cfg["window"],
                self.cfg["reserved_output"],
                tokens,
                clock.now(self.conn, self.session.id),
                json.dumps(cache.prices(self.cfg)),
            ),
        )

    def _save_manifest(self, call_id: str, built: Assembled, plan: cache.CachePlan, before: list[sqlite3.Row]) -> None:
        for no, (block, mark) in enumerate(zip(built.blocks, plan.marks, strict=True), 1):
            self.conn.execute(
                "INSERT INTO manifest VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    call_id,
                    self.run.id,
                    self.run.step,
                    no,
                    block.layer,
                    block.title,
                    block.origin_event,
                    block.reason,
                    block.tokens,
                    blobs.put(self.conn, block.text),
                    mark,
                    cache.changed(block, before),
                ),
            )
        for d in built.dropped:
            self.conn.execute(
                "INSERT INTO dropped VALUES (?, ?, ?, ?, ?, ?)",
                (call_id, d.layer, d.title, d.origin_event, d.reason, d.tokens),
            )

    def _save_reply(
        self, call_id: str, reply: model.Reply, plain: int, cached: int, written: int, output: int, cost: float
    ) -> None:
        self.conn.execute(
            "UPDATE model_call SET reply_ref = ?, tok_input = ?, tok_cached = ?, tok_written = ?, tok_output = ?,"
            " cost = ? WHERE call_id = ?",
            (blobs.put(self.conn, reply.raw, "application/json"), plain, cached, written, output, cost, call_id),
        )

    def _journal(
        self, op_id: str, kind: str, phase: str, payload: dict[str, Any], event: str, words: str, status: str = "ok"
    ) -> Entry:
        return journal.append(
            self.conn,
            self.run,
            op_id=op_id,
            step=self.run.step,
            kind=kind,
            phase=phase,
            payload=payload,
            event=event,
            summary=words,
            status=status,
            fenced=self.fenced,
        )
