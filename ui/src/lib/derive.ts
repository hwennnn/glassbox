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
// One action that stands twice in a service. Both rows carry the operation that made them, and that decides:
// five answers "Noted." to five messages are five actions, and equal words prove nothing.
// A payment has a better name than its operation: the invoice. Two runs that pay one invoice paid it twice.
export const actionOf = (r: WorldRow) => ("payee" in r && r.ref ? `${r.ref} ${r.amount}` : r.op_id);
export function twiceIn(rows: WorldRow[]): Set<string> {
  const by = Map.groupBy(rows.filter(actionOf), actionOf);
  return new Set([...by.values()].flatMap((same) => (same.length > 1 ? same.map((r) => r.id) : [])));
}

// Two runs side by side: what each step did, without ids that always differ.
export type Did = { title: string; ops: string; reply: string | null };
export const did = (d: StepDetail | null): Did | null => d && { title: d.title, ops: JSON.stringify(d.ops.map((o) => [o.tool, o.args])), reply: d.call?.reply_ref ?? null };
export const differs = (a: Did | null, b: Did | null) => !a || !b || a.ops !== b.ops || a.title !== b.title;

export function runWord(r: RunRow): string {
  return { ready: "Ready", running: "Running", parked: "Asleep", needs_you: "Needs you", done: "Done", failed: "Failed", cancelled: "Cancelled" }[r.state] ?? r.state;
}
