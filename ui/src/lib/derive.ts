// Pure functions from the event log to what is drawn. No fetching and no React here, so they are easy to test.
import type { RunRow, StepDetail, World, WorldRow } from "../api/types.ts";

export const isOver = (r: Pick<RunRow, "state">) => ["done", "failed", "cancelled"].includes(r.state);

// The world as it was: rows that did not exist yet are hidden, and the bank gets its money back.
export function worldAt(world: World, now: number | null): World {
  if (now === null) return world;
  const cut = (rows: WorldRow[]) => rows.filter((r) => r.at_sim <= now);
  const later = world.bank.filter((r) => r.at_sim > now).reduce((a, r) => a + (Number(r.amount) || 0), 0);
  return { ...world, bank: cut(world.bank), mail: cut(world.mail), texts: cut(world.texts), orders: cut(world.orders), inbox: cut(world.inbox), documents: world.documents, bank_balance: world.bank_balance === null ? null : world.bank_balance + later };
}
// The same effect standing twice in a service, found in the service's own rows, not in the trace.
const SAME: Record<string, string[]> = { bank: ["payee", "amount", "ref"], mail: ["to", "subject", "ref"], texts: ["to", "text"] };
export function twiceIn(service: string, rows: WorldRow[]): Set<string> {
  const fields = SAME[service];
  const out = new Set<string>();
  if (!fields) return out;
  const seen = new Map<string, string>();
  for (const r of rows) {
    const key = JSON.stringify(fields.map((f) => r[f] ?? null));
    const first = seen.get(key);
    if (first) { out.add(first); out.add(r.id); } else seen.set(key, r.id);
  }
  return out;
}

// Two runs side by side: what each step did, without ids that always differ.
export type Did = { title: string; ops: string; reply: string | null };
export const did = (d: StepDetail | null): Did | null => d && { title: d.title, ops: JSON.stringify(d.ops.map((o) => [o.tool, o.args])), reply: d.call?.reply_ref ?? null };
export const differs = (a: Did | null, b: Did | null) => !a || !b || a.ops !== b.ops || a.title !== b.title;

export function runWord(r: RunRow): string {
  return { ready: "Ready", running: "Running", parked: "Asleep", needs_you: "Needs you", done: "Done", failed: "Failed", cancelled: "Cancelled" }[r.state] ?? r.state;
}
