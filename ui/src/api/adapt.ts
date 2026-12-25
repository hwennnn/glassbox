// From the server's rows to what the screen draws. This is the only file that knows both, so when
// the server changes a name, only this file changes.
import type { Approval, Lab, Lesson, RunDetail, RunRow, RunStateAt, Session, StepSummary, Volume, World, WorldRow } from "./types.ts";

type Row = Record<string, unknown>;
type RawLesson = { number: number; page: string; title: string; question: string; look_at: string[]; faults: { point: string; match: Row; times: number }[]; variants: { name: string; guards_off: string[]; expect: string; settings: Row }[] };
export type RawLab = { lessons: RawLesson[]; guards: Record<string, string>; faults: { crash: Record<string, string>; service: Record<string, string> }; live_model: string | null };
export type RawRun = RunRow & {
  worker: { id: string; state: string } | null;
  approvals: { id: string; run_id: string; op_id: string; kind: Approval["kind"]; args: unknown; args_hash: string; shown: string; state: Approval["state"]; answer: string | null; decided_by: string | null; expires_at: number | null; created_at: number }[];
  steps: { step: number; title: string; at_sim: number; phases: (StepSummary["phases"][number] & { event_seq: number })[]; badges: string[]; cost: number; inherited_from?: string }[];
};
export type RawSession = Omit<Session, "lesson" | "model"> & { lesson: number | null; model: string };
export type RawState = Omit<RunStateAt, "at" | "pinned" | "budget"> & { at: number | null; pinned: { key: string; text: string; event: number | null }[]; budget: { limit: number; used: number } };
export type RawWorld = { bank: { account: { balance: number }[]; payments: Row[] }; mail: Row[]; texts: Row[]; orders: Row[]; inbox: Row[]; documents: Row[]; breakers: { service: string; state: string }[] };
export type RawVolume = { state: Volume["state"]; files: { path: string; size: number }[]; checkpoints: { id: string; label: string; at: number; journal_seq: number; files: { size: number }[] }[]; note: string };

const BOT = [13, 14, 15], IMPROVE = 16;
export const lab = (r: RawLab): Lab => ({
  lessons: r.lessons.map((l): Lesson => ({
    id: String(l.number), n: l.number, title: l.title, one_line: l.question, page: l.page, look_at: l.look_at, variants: l.variants,
    view: BOT.includes(l.number) ? "bot" : l.number === IMPROVE ? "improve" : "run",
    guards: [...new Set(l.variants.flatMap((v) => v.guards_off))],
    faults: l.faults,
  })),
  guards: r.guards,
  faults: [...Object.entries(r.faults.crash), ...Object.entries(r.faults.service)],
  live_model: r.live_model,
});
export const session = (r: RawSession): Session => ({ ...r, lesson: String(r.lesson ?? ""), model: { mode: r.model === "sim" ? "sim" : "live", name: r.model } });

// An operation is named run:step:number, so its name says which step made a row in the world.
const madeBy = (op: unknown) => { const p = typeof op === "string" ? op.split(":") : []; return { op_id: p.length ? (op as string) : null, run_id: p[0] ?? null, step: Number(p[1]) || null }; };

export function run({ steps, approvals, worker, ...row }: RawRun): RunDetail {
  return {
    run: row,
    worker,
    approvals: approvals.map((a) => ({ id: a.id, run_id: a.run_id, op_id: a.op_id, step: madeBy(a.op_id).step ?? 0, kind: a.kind, args: a.args, args_hash: a.args_hash, shown_text: a.shown, state: a.state, answer: a.answer, by: a.decided_by, expires_at: a.expires_at, at_sim: a.created_at })),
    steps: steps.map((s) => ({ step: s.step, title: s.title, at_sim: s.at_sim, badges: s.badges, cost: s.cost, inherited_from: s.inherited_from ?? null, phases: s.phases, first_seq: s.phases[0]?.event_seq ?? 0, last_seq: s.phases.at(-1)?.event_seq ?? 0 })),
  };
}
export const state = (r: RawState): RunStateAt => ({ ...r, at: r.at ?? 0, pinned: r.pinned.map((p) => ({ key: p.key, value: p.text, origin_event: p.event })) });

export function world(r: RawWorld): World {
  const rows = (list: Row[], more: (x: Row) => Row = () => ({})): WorldRow[] => list.map((x) => ({ ...x, id: String(x.id), ...madeBy(x.op_id), at_sim: Number(x.at ?? x.arrives_at ?? 0), ...more(x) }));
  return {
    bank_balance: r.bank.account[0] ? r.bank.account[0].balance / 100 : null, // the bank counts in pence
    bank: rows(r.bank.payments, (x) => ({ amount: Number(x.amount) / 100, ref: x.reference })),
    mail: rows(r.mail, (x) => ({ to: x.recipient, ref: x.reference })),
    texts: rows(r.texts, (x) => ({ to: x.recipient, text: x.body })),
    orders: rows(r.orders),
    inbox: rows(r.inbox, (x) => ({ from: x.sender })),
    documents: rows(r.documents),
    breakers: r.breakers,
  };
}
export const volume = (r: RawVolume): Volume => ({ state: r.state, note: r.note, files: r.files.map((f) => ({ path: f.path, bytes: f.size })), checkpoints: r.checkpoints.map((c) => ({ id: c.id, at_sim: c.at, bytes: c.files.reduce((a, f) => a + f.size, 0), note: c.label, journal_seq: c.journal_seq })) });
