// A stand-in for the lab server, for tests and for working on the screen alone.
// It replays a written story. It proves the app, not the engine.
import { createServer, type ServerResponse } from "node:http";
import { existsSync, readFileSync } from "node:fs";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import type { Approval, LabEvent, RunRow, World, WorldRow } from "../src/api/types.ts";
import { blob, blobs, buildStory, GOAL, INBOX, planAt, T0, type Story } from "./story.ts";
import { BOT, GUARDS, IMPROVE, LESSONS } from "./extras.ts";

type Run = { row: RunRow; story: Story; pos: number; seqOf: number[]; rows: { service: string; row: WorldRow }[]; timer?: NodeJS.Timeout; worker: number };
type Sess = { id: string; lesson: string; guards: Record<string, boolean>; now: number; faults: { id: string; point: string; match: null; times_left: number }[]; stopped: boolean; runs: Map<string, Run>; events: LabEvent[]; approvals: Approval[]; streams: Set<ServerResponse> };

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
function newRun(s: Sess, id: string, story: Story, parent: string | null, forkedAt: number | null): Run {
  const row: RunRow = { id, session_id: s.id, agent: "closer", goal: GOAL, state: "ready", step: 0, version: 1, lease_owner: null, lease_gen: 0, lease_expires_at: null, pause_mode: "pause", budget_limit: 1, budget_reserved: 0, budget_used: 0, wake_at: null, wait_reason: null, config_version: "v1", parent_run_id: parent, forked_at_step: forkedAt };
  const run: Run = { row, story, pos: 0, seqOf: [], rows: [], worker: 1 };
  s.runs.set(id, run);
  return run;
}
// Play one written event. Returns false when nothing can move.
function beat(s: Sess, r: Run): boolean {
  const b = r.story.beats[r.pos];
  if (!b || r.row.state === "cancelled" || s.stopped) return false;
  if (r.row.state === "needs_you" && !s.approvals.some((a) => a.run_id === r.row.id && a.state === "approved")) return false;
  const actor = b.event.actor.startsWith("w") && b.event.actor.length === 2 ? `w${Math.max(r.worker, Number(b.event.actor[1]))}` : b.event.actor;
  r.seqOf[r.pos + 1] = emit(s, { ...b.event, actor, run_id: r.row.id });
  if (b.event.type === "lease.taken") r.worker++;
  r.pos++;
  if (b.world) {
    if (b.world.service === "orders") r.rows = r.rows.filter((x) => x.row.id !== b.world!.row.id);
    r.rows.push(b.world);
  }
  const t = b.event.type;
  r.row.state = b.hold ? "needs_you" : t === "run.parked" ? "parked" : t === "run.done" ? "done" : "running";
  if (b.event.step) r.row.step = b.event.step;
  r.row.lease_owner = r.row.state === "running" ? actor : null;
  r.row.lease_gen = r.worker;
  r.row.wait_reason = b.hold ? "approval: pay Tidewater Books £1,240.00" : t === "run.parked" ? "asleep until Monday 08:00" : null;
  r.row.budget_used = r.story.summaries.filter((x) => x.last_seq <= r.pos).reduce((a, x) => a + x.cost, 0);
  if (b.hold) {
    const d = r.story.details[b.event.step! - 1]!;
    s.approvals.push({ id: `ap-${r.row.id}`, run_id: r.row.id, op_id: d.ops[0]!.op_id, step: d.step, args: d.ops[0]!.args, args_hash: blob(JSON.stringify(d.ops[0]!.args)).slice(0, 16), shown_text: "Pay Tidewater Books £1,240.00 for TB-5590", state: "waiting", expires_at: b.event.at_sim + 86400, at_sim: b.event.at_sim });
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
  else if (action === "pause") { halt(r); r.row.pause_mode = "pause"; }
  else if (action === "phase") { halt(r); beat(s, r); r.row.pause_mode = "pause"; }
  else if (action === "step") {
    halt(r);
    while (beat(s, r)) { const next = r.story.beats[r.pos]; if (next && next.event.step !== r.row.step && r.row.step > step) break; }
    r.row.pause_mode = "pause";
  } else if (action === "kill_worker" || action === "freeze_worker") {
    const kill = action === "kill_worker", w = `w${r.worker}`, at = { run_id: r.row.id, step: r.row.step || null, payload_ref: null };
    emit(s, { ...at, type: kill ? "worker.killed" : "worker.frozen", actor: "server", summary: `${kill ? "SIGKILL" : "SIGSTOP"}. You ${kill ? "killed" : "froze"} ${w}.`, at_sim: s.now });
    emit(s, { ...at, type: "lease.expired", actor: "server", summary: `nobody renewed the lease of ${w} for 30 s`, at_sim: s.now + 30 });
    r.worker++;
    emit(s, { ...at, type: "lease.taken", actor: `w${r.worker}`, summary: `w${r.worker} took the run. Finished results are read from the journal.`, at_sim: s.now + 1 });
  } else if (action === "cancel") { halt(r); r.row.state = "cancelled"; emit(s, { run_id: r.row.id, step: r.row.step, type: "run.cancelled", actor: "owner", summary: "you cancelled the run", payload_ref: null, at_sim: s.now }); }
  else if (action === "stop_all") { s.stopped = true; for (const x of s.runs.values()) halt(x); emit(s, { run_id: null, step: null, type: "stop_all", actor: "owner", summary: "everything stopped: runs, timers, workers", payload_ref: null, at_sim: s.now }); }
}
function world(s: Sess): World {
  const run = [...s.runs.values()][0];
  const rows = [...s.runs.values()].flatMap((r) => (r === run ? r.rows : []));
  const of = (name: string) => rows.filter((x) => x.service === name).map((x) => x.row);
  const orders = of("orders");
  const none = { op_id: null, run_id: null, step: null, at_sim: T0 - 86400 };
  return {
    bank_balance: 8400 - of("bank").reduce((a, r) => a + Number(r.amount), 0), bank: of("bank"), mail: of("mail"), texts: of("texts"),
    orders: orders.length ? orders : [{ id: "1182", title: "40 × The Salt Road", supplier: "Tidewater Books", status: "open", version: 3, ...none }],
    inbox: INBOX.filter((r) => r.at_sim <= s.now), documents: [],
  };
}
// Step details name beats by index; give the browser the sequence numbers that were really sent.
function detail(r: Run, n: number) {
  const d = r.story.details[n - 1];
  if (!d || (r.story.summaries[n - 1]!.first_seq > r.pos)) return null;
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
    if (what === "lessons") return json(LESSONS);
    if (what === "sessions" && req.method === "POST") {
      const sid = `s-${++counter}`;
      const s: Sess = { id: sid, lesson: body.lesson, guards: Object.fromEntries(GUARDS.map((g) => [g, body.guards?.[g] ?? true])), now: T0, faults: [], stopped: false, runs: new Map(), events: [], approvals: [], streams: new Set() };
      sessions.set(sid, s);
      const rid = counter === 1 ? "run-1" : `run-${counter}`;
      const r = newRun(s, rid, buildStory(rid), null, null);
      beat(s, r); beat(s, r);
      r.row.state = "ready";
      if (body.lesson === "many-events") for (let i = 0; i < 5000; i++) emit(s, { run_id: rid, step: null, type: "heartbeat", actor: "server", summary: `checked 4 things, nothing to do (${i + 1})`, payload_ref: null, at_sim: T0 + i * 30 });
      return json({ session_id: sid, run_ids: [rid] });
    }
    if (what === "sessions") {
      const s = sessions.get(id ?? "");
      if (!s) return json({ error: "no such session" }, 404);
      return json({ id: s.id, lesson: s.lesson, guards: s.guards, model: { mode: "sim", name: "sim-1" }, clock: { now: s.now }, faults: s.faults, stopped: s.stopped, runs: [...s.runs.values()].map((r) => r.row) });
    }
    if (what === "events" || what === "stream") {
      const s = sessions.get(q("session") ?? "");
      if (!s) return json({ error: "no such session" }, 404);
      const after = Number(req.headers["last-event-id"] ?? q("after") ?? 0);
      if (what === "events") return json({ events: s.events.slice(after, after + 1000), last: s.events.length });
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
      if (!sub) return json({ run: r.row, steps: r.story.summaries.filter((x) => x.first_seq <= r.pos).map((x) => ({ ...x, first_seq: r.seqOf[x.first_seq], last_seq: r.seqOf[Math.min(x.last_seq, r.pos)], phases: r.story.details[x.step - 1]!.phases.filter((ph) => ph.event_seq <= r.pos).map(({ name, status }) => ({ name, status })) })) });
      if (sub === "steps") { const d = detail(r, Number(n)); return d ? json(d) : json({ error: "this step has not started" }, 404); }
      if (sub === "state") {
        const at = Number(q("at") ?? s.events.length);
        const step = s.events.slice(0, at).filter((e) => e.run_id === r.row.id && e.step).at(-1)?.step ?? 0;
        const used = r.story.summaries.filter((x) => x.step < step).reduce((a, x) => a + x.cost, 0);
        return json({ at, plan: step ? planAt(step) : [], pinned: [{ key: "limit without approval", value: "£500.00", origin_event: 2 }, { key: "report due", value: "Monday 30 March 10:00", origin_event: 2 }], budget: { limit: 1, reserved: 0, used }, journal: r.story.details.slice(0, step).map((d) => ({ seq: d.step, op_id: d.ops[0]!.op_id, step: d.step, tool: d.ops[0]!.tool, phase: d.ops[0]!.phase, lease_gen: 1 })) });
      }
      if (sub === "control") { control(s, r, body.action); return json({ run: r.row }); }
      if (sub === "replay") return json({ ok: true, events: r.pos, say: "The journal gives the same state. No model and no service was called." });
      if (sub === "fork") {
        const rid = `${r.row.id}-f${s.runs.size}`;
        const f2 = newRun(s, rid, buildStory(rid, { forkAt: body.step, drop: body.drop_block }), r.row.id, body.step);
        while (f2.pos < f2.story.summaries[body.step - 1]!.last_seq && beat(s, f2));
        play(s, f2);
        return json({ run_id: rid });
      }
    }
    if (what === "blobs") { const t = blobs.get(id ?? ""); res.writeHead(t === undefined ? 404 : 200, { "content-type": "text/plain; charset=utf-8" }); res.end(t ?? "not found"); return; }
    if (what === "approvals" && req.method === "GET") return json(sessions.get(q("session") ?? "")?.approvals ?? []);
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
    if (what === "messages") { const s = sessions.get(body.session)!; emit(s, { run_id: [...s.runs.keys()][0]!, step: null, type: "message", actor: "owner", summary: body.text, payload_ref: blob(body.text), at_sim: s.now }); return json({ ok: true }); }
    if (what === "clock") { const s = sessions.get(body.session)!; const by = body.seconds ?? 3600; emit(s, { run_id: null, step: null, type: "clock.advanced", actor: "owner", summary: `the clock moved by ${by} s`, payload_ref: null, at_sim: s.now + by }); return json({ now: s.now }); }
    if (what === "faults") { const s = sessions.get(body.session)!; s.faults.push({ id: `f-${s.faults.length + 1}`, point: body.point, match: null, times_left: body.times }); emit(s, { run_id: null, step: null, type: "fault.armed", actor: "owner", summary: `${body.point}, ${body.times} time(s)`, payload_ref: null, at_sim: s.now }); return json({ ok: true }); }
    if (what === "world") { const s = sessions.get(q("session") ?? ""); return s ? json(world(s)) : json({ error: "no such session" }, 404); }
    if (what === "volume") return json({ state: "awake", files: [{ path: "out/bank-search-6.txt", bytes: 9120, at_sim: T0 + 60 }, { path: "notes/recovery.md", bytes: 214, at_sim: T0 + 90 }], checkpoints: [{ id: "cp-1", at_sim: T0 + 80, bytes: 9334, note: "after step 10" }], ...(q("path") ? { text: "2026-02-27  Northwind Paper   £398.00  INV-1987\n" } : {}) });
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
