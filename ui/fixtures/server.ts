// A stand-in for the lab server, for tests and for working on the screen alone.
// It replays a written story. It proves the app, not the engine.
import { createServer, type ServerResponse } from "node:http";
import { existsSync, readFileSync } from "node:fs";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import type { RawRun, RawWorld } from "../src/api/adapt.ts";
import type { Cockpit, LabEvent, RunRow, WorldRow } from "../src/api/types.ts";
import { blob, blobs, buildStory, GOAL, INBOX, PLAN, T0, type Story } from "./story.ts";
import { BOT, GUARDS, IMPROVE, LAB, PAGE, SOURCE } from "./extras.ts";

type Run = { row: RunRow; story: Story; pos: number; seqOf: number[]; rows: { service: string; row: WorldRow }[]; timer?: NodeJS.Timeout; worker: number; written: number };
type Sess = { id: string; lesson: string; guards: Record<string, boolean>; now: number; faults: { id: string; point: string; match: null; times_left: number }[]; stopped: boolean; runs: Map<string, Run>; events: LabEvent[]; approvals: RawRun["approvals"]; streams: Set<ServerResponse> };

const sessions = new Map<string, Sess>();
const dist = join(fileURLToPath(new URL(".", import.meta.url)), "../dist");
let counter = 0;
const TICK = Number(process.env.FIXTURE_TICK_MS ?? 25);

function emit(s: Sess, e: Omit<LabEvent, "seq" | "session_id" | "at_real">): number {
  const event: LabEvent = { ...e, seq: s.events.length + 1, session_id: s.id, at_real: Date.now() };
  s.events.push(event);
  s.now = Math.max(s.now, e.at_sim);
  for (const r of s.streams) r.write(`id: ${event.seq}\ndata: ${JSON.stringify(event)}\n\n`);
  return event.seq;
}
function newSession(lesson: string, guards?: Record<string, boolean>): Sess {
  const s: Sess = { id: `s-${++counter}`, lesson, guards: Object.fromEntries(GUARDS.map((g) => [g, guards?.[g] ?? true])), now: T0, faults: [], stopped: false, runs: new Map(), events: [], approvals: [], streams: new Set() };
  sessions.set(s.id, s);
  return s;
}
function newRun(s: Sess, id: string, story: Story, parent: string | null, forkedAt: number | null): Run {
  const row: RunRow = { id, session_id: s.id, agent: "closer", goal: GOAL, state: "ready", step: 0, version: 1, lease_owner: null, lease_gen: 0, lease_expires_at: null, pause_mode: "paused", created_at: T0, budget_limit: 1, budget_reserved: 0, budget_used: 0, wake_at: null, wait_reason: null, config_version: "v1", parent_run_id: parent, forked_at_step: forkedAt };
  const run: Run = { row, story, pos: 0, seqOf: [], rows: [], worker: 1, written: 1 };
  s.runs.set(id, run);
  return run;
}
// Play one written event. Returns false when nothing can move.
function beat(s: Sess, r: Run): boolean {
  const b = r.story.beats[r.pos];
  if (!b || r.row.state === "cancelled" || s.stopped) return false;
  if (r.row.state === "needs_you" && !s.approvals.some((a) => a.run_id === r.row.id && a.state === "approved")) return false;
  // Workers killed by hand push the numbers of the written story up.
  let summary = b.event.summary;
  if (b.event.type === "phase.claim") {
    const written = Number(/^w-(\d+)/.exec(summary)![1]);
    if (written > r.written) { r.worker++; r.written = written; }
    summary = `w-${r.worker} claimed the run. Lease ${r.worker}`;
  }
  r.seqOf[r.pos + 1] = emit(s, { ...b.event, summary, run_id: r.row.id });
  r.pos++;
  if (b.world) {
    if (b.world.service === "orders") r.rows = r.rows.filter((x) => x.row.id !== b.world!.row.id);
    r.rows.push(b.world);
  }
  const t = b.event.type;
  r.row.state = b.hold ? "needs_you" : t === "run.parked" ? "parked" : t === "run.done" ? "done" : "running";
  if (b.event.step) r.row.step = b.event.step;
  r.row.lease_owner = r.row.state === "running" ? `w-${r.worker}` : null;
  r.row.lease_gen = r.worker;
  r.row.wait_reason = b.hold ? "approval: pay Tidewater Books £1,240.00" : t === "run.parked" ? "asleep until Monday 08:00" : null;
  r.row.budget_used = r.story.summaries.filter((x) => x.last <= r.pos).reduce((a, x) => a + x.cost, 0);
  if (b.hold) {
    const d = r.story.details[b.event.step! - 1]!;
    s.approvals.push({ id: `ap-${r.row.id}`, run_id: r.row.id, op_id: d.ops[0]!.op_id, kind: "action", args: d.ops[0]!.args, args_hash: blob(JSON.stringify(d.ops[0]!.args)).slice(0, 16), shown: "Pay Tidewater Books £1,240.00 for TB-5590?", state: "open", answer: null, decided_by: null, expires_at: b.event.at_sim + 86400, created_at: b.event.at_sim });
    return false;
  }
  return true;
}
const halt = (r: Run) => { clearInterval(r.timer); r.timer = undefined; };
function play(s: Sess, r: Run) {
  halt(r);
  r.row.pause_mode = "play";
  r.timer = setInterval(() => { if (!beat(s, r) && r.row.state !== "needs_you") halt(r); }, TICK);
}
function control(s: Sess, r: Run, action: string) {
  const step = r.row.step;
  if (action === "play") play(s, r);
  else if (action === "pause") { halt(r); r.row.pause_mode = "paused"; }
  else if (action === "phase") { halt(r); beat(s, r); r.row.pause_mode = "paused"; }
  else if (action === "step") {
    halt(r);
    while (beat(s, r)) { const next = r.story.beats[r.pos]; if (next && next.event.step !== r.row.step && r.row.step > step) break; }
    r.row.pause_mode = "paused";
  } else if (action === "kill_worker" || action === "freeze_worker") {
    const kill = action === "kill_worker", at = { run_id: r.row.id, step: r.row.step || null, payload_ref: null };
    emit(s, { ...at, type: kill ? "worker.kill" : "worker.freeze", status: "fail", actor: "you", summary: `${kill ? "SIGKILL" : "SIGSTOP"} to w-${r.worker}`, at_sim: s.now });
    r.worker++;
    emit(s, { ...at, type: "phase.claim", status: "ok", actor: "engine", summary: `w-${r.worker} claimed the run. Lease ${r.worker}`, at_sim: s.now + 30 });
  } else if (action === "cancel") { halt(r); r.row.state = "cancelled"; emit(s, { run_id: r.row.id, step: r.row.step, type: "run.cancelled", actor: "owner", summary: "you cancelled the run", payload_ref: null, status: "info", at_sim: s.now }); }
  else if (action === "stop_all") { s.stopped = true; for (const x of s.runs.values()) halt(x); emit(s, { run_id: null, step: null, type: "stop_all", actor: "owner", summary: "everything stopped: runs, timers, workers", payload_ref: null, status: "info", at_sim: s.now }); }
}
// The bank counts in pence and has its own column names, as in lab/services/world.sql.
function world(s: Sess): RawWorld {
  const rows = [...s.runs.values()].flatMap((r) => r.rows);
  const of = (name: string) => rows.filter((x) => x.service === name).map(({ row: { at_sim, ref, to, text, ...x } }) => ({ ...x, reference: ref, recipient: to, body: text ?? x.body, at: at_sim }));
  const payments = of("bank").map((r) => ({ ...r, amount: Math.round(Number((r as { amount?: number }).amount) * 100) }));
  const orders = of("orders");
  return {
    bank: { account: [{ balance: 840000 - payments.reduce((a, r) => a + r.amount, 0) }], payments },
    mail: of("mail"), texts: of("texts"),
    orders: orders.length ? orders : [{ id: "1182", title: "40 × The Salt Road", supplier: "Tidewater Books", status: "open", version: 3, op_id: null, at: T0 - 86400 }],
    inbox: INBOX.filter((r) => r.at_sim <= s.now).map((r) => ({ id: r.id, sender: r.from, subject: r.subject, arrives_at: r.at_sim })), documents: [], breakers: [],
  };
}
function runPage(s: Sess, r: Run): RawRun {
  const steps = r.story.summaries.filter((x) => x.first <= r.pos).map(({ first: _first, last: _last, ...x }) => ({ ...x, phases: detail(r, x.step)!.phases.map(({ name, status, event_seq }) => ({ name, status, event_seq })) }));
  return { ...r.row, worker: { id: `w-${r.worker}`, state: "alive" }, approvals: s.approvals.filter((a) => a.run_id === r.row.id), steps };
}
// The operator's bar, from the same written story: what a step saw, what it cost, whom it asked.
function cockpit(s: Sess, r: Run): Cockpit {
  const seen = r.story.details.filter((_, i) => r.story.summaries[i]!.first <= r.pos), asked = s.approvals.filter((a) => a.run_id === r.row.id);
  return {
    run_id: r.row.id,
    context: {
      window: 6000, room: 5300, line: 3975, keep_steps: 4, squeezes: [], refused: [],
      calls: seen.flatMap((d) => (d.context ? [{ step: d.step, tokens: d.context.blocks.reduce((a, b) => a + b.tokens, 0), layers: d.context.blocks.reduce<Record<string, number>>((a, b) => ({ ...a, [b.layer]: (a[b.layer] ?? 0) + b.tokens }), {}) }] : [])),
    },
    budget: { limit: r.row.budget_limit, used: r.row.budget_used, held: r.row.budget_reserved, shared: null, refused: null, reserves: true, calls: seen.flatMap((d) => (d.call ? [{ step: d.step, purpose: "step", estimate: d.call.tokens.input, tok_input: d.call.tokens.input, tok_cached: d.call.tokens.cached, tok_written: d.call.tokens.written, tok_output: d.call.tokens.output, cost: d.call.cost, answered: true }] : [])) },
    guards: GUARDS.map((name) => ({ name, about: `${LAB.guards[name] ?? name}`, on: s.guards[name] ?? true, without: "The call would have gone out as the model asked for it.", hits: name === "permission_gate" ? asked.map(() => ({ run_id: r.row.id, step: r.row.step, event_seq: 1, what: "Asked you first" })) : [] })),
    health: { undone: null, state: r.row.state, worker: { n: 1, id: `w-${r.worker}`, state: "alive", beat_at: null }, lease_left: r.row.state === "running" ? 30 : null, lease_seconds: 30, wake_at: r.row.wake_at, wait_reason: r.row.wait_reason, idle_steps: 0, idle_limit: 3, nudges: 0, retries: 0, takeovers: r.worker - 1, step: r.row.step, max_steps: 80 },
  };
}
// Step details name beats by index; give the browser the sequence numbers that were really sent.
function detail(r: Run, n: number) {
  const d = r.story.details[n - 1];
  if (!d || (r.story.summaries[n - 1]!.first > r.pos)) return null;
  const seq = (i: number | null) => (i === null ? null : (r.seqOf[i] ?? null));
  return { ...d, phases: d.phases.filter((p) => p.event_seq <= r.pos).map((p) => ({ ...p, event_seq: seq(p.event_seq)! })), context: d.context && { ...d.context, blocks: d.context.blocks.map((b) => ({ ...b, origin_event: seq(b.origin_event) })) } };
}

export function start(port = 0): Promise<{ url: string; close: () => Promise<void> }> {
  const server = createServer(async (req, res) => {
    const url = new URL(req.url ?? "/", "http://x");
    const p = url.pathname.split("/").filter(Boolean);
    const json = (body: unknown, status = 200) => { res.writeHead(status, { "content-type": "application/json" }); res.end(JSON.stringify(body)); };
    let raw = "";
    for await (const c of req) raw += c;
    const body = raw ? JSON.parse(raw) : {};
    const q = (k: string) => url.searchParams.get(k);
    const findRun = (id?: string) => { for (const s of sessions.values()) { const r = s.runs.get(id ?? ""); if (r) return { s, r }; } return null; };
    if (p[0] !== "api") {
      const file = join(dist, normalize(url.pathname === "/" ? "/index.html" : url.pathname));
      if (!file.startsWith(dist) || !existsSync(file)) { res.writeHead(404); res.end(); return; }
      const types: Record<string, string> = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml" };
      res.writeHead(200, { "content-type": types[extname(file)] ?? "application/octet-stream" });
      res.end(readFileSync(file));
      return;
    }
    const [, what, id, sub, n] = p;
    if (what === "lessons") return json(LAB);
    if (what === "alerts" && !id) return json({ need: 0, fired: 0, rules: [], alerts: [] }); // the sidebar asks on every page
    if (what === "sessions" && req.method === "POST") {
      const s = newSession(String(body.lesson), { ...Object.fromEntries((LAB.lessons.find((l) => l.number === body.lesson)?.variants[body.variant ?? 0]?.guards_off ?? []).map((g) => [g, false])), ...body.guards }), rid = `run-${counter}`;
      const r = newRun(s, rid, buildStory(rid), null, null);
      beat(s, r); beat(s, r);
      r.row.state = "ready";
      if (body.lesson === "many-events") for (let i = 0; i < 5000; i++) emit(s, { run_id: rid, step: null, type: "heartbeat", actor: "server", summary: `checked 4 things, nothing to do (${i + 1})`, payload_ref: null, status: "info", at_sim: T0 + i * 30 });
      return json({ session_id: s.id, run_ids: [rid] });
    }
    if (what === "sessions" && !id) return json([...sessions.values()].reverse().map((s) => ({ id: s.id, lesson: Number(s.lesson), created_at: s.now, moving: [...s.runs.values()].filter((r) => r.row.pause_mode !== "paused" && !["done", "failed", "cancelled"].includes(r.row.state)).length })));
    if (what === "source") {
      const file = q("path") === "lab/ops.py" ? SOURCE : /^docs\/.*\.md$/.test(q("path") ?? "") ? PAGE : null;
      res.writeHead(file ? 200 : 404, { "content-type": file ? "text/plain; charset=utf-8" : "application/json" });
      return void res.end(file ?? JSON.stringify({ error: "no page or source file at this path" }));
    }
    if (what === "sessions") {
      const s = sessions.get(id ?? "");
      if (!s) return json({ error: "no such session" }, 404);
      return json({ id: s.id, lesson: Number(s.lesson), guards: s.guards, model: "sim", clock: { now: s.now }, faults: s.faults, stopped: s.stopped, workers: [], runs: [...s.runs.values()].map((r) => r.row) });
    }
    if (what === "events" || what === "stream") {
      const s = sessions.get(q("session") ?? "");
      if (!s) return json({ error: "no such session" }, 404);
      const after = Number(req.headers["last-event-id"] ?? q("after") ?? 0);
      if (what === "events") return json(s.events.slice(after, after + 500));
      res.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-store" });
      for (const e of s.events.slice(after)) res.write(`id: ${e.seq}\ndata: ${JSON.stringify(e)}\n\n`);
      res.write(": open\n\n");
      s.streams.add(res);
      req.on("close", () => s.streams.delete(res));
      return;
    }
    if (what === "runs") {
      const f = findRun(id);
      if (!f) return json({ error: "no such run" }, 404);
      const { s, r } = f;
      if (!sub) return json(runPage(s, r));
      if (sub === "steps") { const d = detail(r, Number(n)); return d ? json(d) : json({ error: "this step has not started" }, 404); }
      if (sub === "state") {
        const at = Number(q("at") ?? s.events.length);
        const step = s.events.slice(0, at).filter((e) => e.run_id === r.row.id && e.step).at(-1)?.step ?? 0;
        const used = r.story.summaries.filter((x) => x.step < step).reduce((a, x) => a + x.cost, 0);
        return json({ at, plan: step ? PLAN : [], pinned: [{ key: "limit", text: "limit without approval: £500.00", event: 2 }], budget: { limit: 1, used }, journal: r.story.details.slice(0, step).map((d) => ({ seq: d.step, op_id: d.ops[0]!.op_id, step: d.step, tool: d.ops[0]!.tool, phase: d.ops[0]!.phase, lease_gen: 1 })) });
      }
      if (sub === "cockpit") return json(cockpit(s, r));
      if (sub === "budget") { r.row.budget_limit = body.limit; return json(cockpit(s, r).budget); }
      if (sub === "control") { control(s, r, body.action); return json({ ok: true, stopped: s.stopped }); }
      if (sub === "replay") return json({ ok: true, checkpoints: { same: r.row.step, of: r.row.step }, prompts: { same: r.row.step, of: r.row.step }, differences: [] });
      if (sub === "fork") {
        const s2 = newSession(s.lesson, s.guards);
        const f2 = newRun(s2, `run-${counter}`, buildStory(`run-${counter}`, { forkAt: body.step, drop: body.drop_block?.title }), r.row.id, body.step);
        while (f2.pos < f2.story.summaries[body.step - 1]!.last && beat(s2, f2));
        play(s2, f2);
        return json({ run_id: f2.row.id, session_id: s2.id });
      }
    }
    if (what === "blobs") { const t = blobs.get(id ?? ""); res.writeHead(t === undefined ? 404 : 200, { "content-type": "text/plain; charset=utf-8" }); res.end(t ?? "not found"); return; }
    if (what === "approvals") {
      for (const s of sessions.values()) {
        const a = s.approvals.find((x) => x.id === id);
        if (!a) continue;
        if (a.args_hash !== body.args_hash) return json({ error: "the arguments changed since you were asked" }, 409);
        a.state = body.decision === "approve" ? "approved" : "denied";
        const r = s.runs.get(a.run_id)!;
        if (a.state === "approved") { beat(s, r); if (r.row.pause_mode === "play") play(s, r); } else control(s, r, "cancel");
        return json(a);
      }
      return json({ error: "no such approval" }, 404);
    }
    if (what === "messages") { const s = sessions.get(body.session)!; emit(s, { run_id: [...s.runs.keys()][0]!, step: null, type: "owner.said", actor: "you", status: "info", summary: body.text, payload_ref: null, at_sim: s.now }); return json({ ok: true }); }
    if (what === "clock") { const s = sessions.get(body.session)!; const by = body.seconds ?? 3600; emit(s, { run_id: null, step: null, type: "clock.advanced", actor: "owner", summary: `the clock moved by ${by} s`, payload_ref: null, status: "info", at_sim: s.now + by }); return json({ now: s.now }); }
    if (what === "faults") { const s = sessions.get(body.session)!; s.faults.push({ id: `f-${s.faults.length + 1}`, point: body.point, match: null, times_left: body.times }); emit(s, { run_id: null, step: null, type: "fault.armed", actor: "owner", summary: `${body.point}, ${body.times} time(s)`, payload_ref: null, status: "info", at_sim: s.now }); return json({ ok: true }); }
    if (what === "alerts") return json({ need: 0, fired: 0, rules: [], alerts: [] });
    if (what === "world") { const s = sessions.get(q("session") ?? ""); return s ? json(world(s)) : json({ error: "no such session" }, 404); }
    if (what === "volume") return json(q("path") ? { path: q("path"), text: "2026-02-27  Northwind Paper   £398.00  INV-1987\n" } : { state: "awake", note: "A copy of the files only.", files: [{ path: "out/bank-search-6.txt", size: 9120 }], checkpoints: [{ id: "v1", label: "after step 10", at: T0 + 25, journal_seq: 74, files: [{ size: 9120 }] }] });
    if (what === "bot") { if (req.method === "PUT") { const f = BOT.files.find((x) => x.path === body.path); if (f) { f.text = body.text; f.sha = blob(body.text); f.changed_by = "owner"; const h = BOT.holds.find((x) => x.key === f.path); if (h) { h.disk_sha = f.sha; h.state = "stale"; } } } return json(BOT); }
    if (what === "improve") return json(IMPROVE);
    json({ error: "no such address" }, 404);
  });
  return new Promise((ok) => server.listen(port, "127.0.0.1", () => {
    const a = server.address() as { port: number };
    ok({ url: `http://127.0.0.1:${a.port}`, close: () => new Promise((done) => { for (const s of sessions.values()) for (const r of s.runs.values()) halt(r); server.closeAllConnections(); server.close(() => done()); }) });
  }));
}
if (process.argv[1] === fileURLToPath(import.meta.url)) console.log((await start(Number(process.env.PORT ?? 4700))).url);
