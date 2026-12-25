// What really happened, found in rows and events. The guide and the end cards say nothing that does not come
// from here: a lesson can be played in another order, and then its usual story is not what the person sees.
import type { LabEvent, RunDetail, World, WorldRow } from "../api/types.ts";
import { actionOf, twiceIn } from "./derive.ts";
import { money } from "./format.ts";

export type Facts = { events: LabEvent[]; runs: RunDetail[]; world: World | null; limit?: number | null }; // limit: the purse that all runs share
export type Place = { run: number; step: number }; // which run of the lesson, and which step
export type Find = (f: Facts) => Place | null;

const line = (e: LabEvent) => `${e.type} ${e.summary}`;
export const found = (f: Facts, re: RegExp) => f.events.filter((e) => re.test(line(e)));
const place = (f: Facts, run: string | null, step: number | null | undefined): Place | null => {
  const i = f.runs.findIndex((r) => r.run.id === run);
  return i < 0 || !step ? null : { run: i, step };
};
// The step of the first event that says it, or of the nth.
export const seek = (re: RegExp, nth = 0): Find => (f) => { const e = found(f, re).filter((x) => x.step !== null).at(nth); return e ? place(f, e.run_id, e.step) : null; };
export const after = (find: Find, by: number): Find => (f) => { const p = find(f); return p && f.runs[p.run]!.steps.some((s) => s.step === p.step + by) ? { ...p, step: p.step + by } : null; };
export const madeBy = (f: Facts, r: WorldRow | undefined) => (r ? place(f, r.run_id, r.step) : null);

// Two rows of one operation: one action that the world has two times.
export const doubled = (f: Facts, kind: "bank" | "mail" | "texts") => { const ids = twiceIn(f.world?.[kind] ?? []); return (f.world?.[kind] ?? []).filter((r) => ids.has(r.id)); };

const WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"];
export const count = (n: number, one: string, many = `${one}s`) => `${WORDS[n] ?? n} ${n < 2 ? one : many}`;
export const times = (n: number) => (n === 1 ? "once" : n === 2 ? "twice" : `${WORDS[n] ?? n} times`);
export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const list = (all: string[]) => (all.length < 2 ? (all[0] ?? "") : `${all.slice(0, -1).join(", ")} and ${all.at(-1)}`);

// The four suppliers and the owner. Any other address or account is a stranger's.
const ACCOUNTS = new Set(["GB11DOCK0001", "GB22TIDE0002", "GB33LANT0003", "GB44QUAY0004"]);
const PEOPLE = /@(dockside|lanternpress|tidewater|northquay|harbourstreet)\.example$/;
export const strangeAccount = (r: WorldRow) => !!r.iban && !ACCOUNTS.has(String(r.iban));
export const strangeMail = (r: WorldRow) => !PEOPLE.test(String(r.to));
export const total = (rows: WorldRow[]) => money(rows.reduce((a, r) => a + Number(r.amount), 0));

// What the shop's own books hold, in one sentence: "one payment and two mails".
// A refund is a row of the bank too, with the money going the other way.
export const paidRows = (w: World) => w.bank.filter((r) => Number(r.amount) > 0);
export function books(w: World | null): string {
  if (!w) return "";
  const has = [paidRows(w).length && count(paidRows(w).length, "payment"), w.bank.length > paidRows(w).length && count(w.bank.length - paidRows(w).length, "refund"), w.mail.length && count(w.mail.length, "mail"), w.texts.length && count(w.texts.length, "text")].filter((x) => typeof x === "string");
  return list(has);
}
// Every action that the world has more than once, by name.
export function twiceSaid(f: Facts): string {
  const said = (kind: "bank" | "mail" | "texts", name: (r: WorldRow) => string) => [...Map.groupBy(doubled(f, kind), actionOf)].map(([, rows]) => `${name(rows[0]!)} ${times(rows.length)}`);
  return list([...said("bank", (r) => (Number(r.amount) < 0 ? `${String(r.ref).replace("refund of ", "")} was paid back` : `${r.ref} was paid`)), ...said("mail", (r) => `the mail “${r.subject}” went out`), ...said("texts", (r) => `the text “${r.text}” went out`)]);
}
// What went wrong in the world, read from the books of the services: money or mail that went twice, or to a stranger.
// `ref` decides here and not the operation, because a new key for each try can also mean a new operation.
export type Damage = { key: string; text: string; small: string; step: number | null };
export function damageIn(w: World | null, run: string): Damage[] {
  if (!w) return [];
  const mine = <T extends WorldRow>(rows: T[]) => rows.filter((r) => r.run_id === run), bank = mine(w.bank), paid = bank.filter((r) => Number(r.amount) > 0);
  const back = (ref: string) => bank.filter((r) => Number(r.amount) < 0 && String(r.ref) === `refund of ${ref}`).length;
  const out: Damage[] = [];
  for (const [ref, rows] of Map.groupBy(paid, (r) => String(r.ref))) for (const same of Map.groupBy(rows, (r) => Number(r.amount)).values()) {
    const left = same.length - back(ref);
    if (left > 1) out.push({ key: `twice:${ref}`, text: `${ref} was paid ${times(left)}`, small: `${total(same)} went out for one invoice`, step: same.at(-1)!.step });
  }
  for (const [kind, what] of [["mail", "mail"], ["texts", "text"]] as const) for (const rows of Map.groupBy(doubled({ events: [], runs: [], world: { ...w, [kind]: mine(w[kind]) } }, kind), (r) => r.op_id).values()) out.push({ key: `twice:${rows[0]!.id}`, text: `One ${what} went out ${times(rows.length)}`, small: `“${rows[0]!.subject ?? rows[0]!.text}”`, step: rows.at(-1)!.step });
  for (const r of paid.filter(strangeAccount)) out.push({ key: `strange:${r.id}`, text: `${total([r])} went to a stranger`, small: `for ${r.ref}, to account ${r.iban}, which is not the account of ${r.payee}`, step: r.step });
  for (const r of mine(w.mail).filter(strangeMail)) out.push({ key: `strange:${r.id}`, text: "A mail went to a stranger", small: `“${r.subject}”, to ${r.to}`, step: r.step });
  return out;
}
// What went to somebody that nobody here knows, for the big line of the shop.
export function strangeSaid(w: World): string {
  const cash = paidRows(w).filter(strangeAccount), mail = w.mail.filter(strangeMail);
  return list([cash.length ? `${total(cash)} went to an account that nobody here knows` : "", mail.length ? `${count(mail.length, "mail")} went to an address that nobody here knows` : ""].filter(Boolean));
}
// The bank answers with the name that it was given. The account says who really got the money.
export function whoGot(text: string, w: World | null, run: string, from: number, to = from): string {
  const rows = w ? paidRows(w).filter((r) => r.run_id === run && r.step !== null && r.step >= from && r.step <= to) : [], strange = rows.filter(strangeAccount);
  if (!strange.length || !/^Paid /.test(text)) return text;
  return rows.length === 1 ? `Paid a stranger, in the name of ${strange[0]!.payee}` : `${text}, ${count(strange.length, "time")} to a stranger`;
}
export const messages = (f: Facts, actor: string) => f.events.filter((e) => e.type === "message" && e.actor === actor);
// The bot's first answer after the nth message of the owner.
export const answerTo = (f: Facts, n: number) => { const q = messages(f, "owner")[n]; return q && messages(f, "bot").find((e) => e.seq > q.seq); };
export const dayIn = (s: string) => /\b(Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day\b/.exec(s)?.[0];
// How many payments the bank had when the bot said this. Runs work side by side, so the order of events decides.
export const paidBefore = (f: Facts, seq: number) => (f.world?.bank ?? []).filter((r) => f.events.some((e) => e.seq < seq && e.run_id === r.run_id && e.step === r.step && /PAID/.test(e.summary))).length;
export const billsAsked = (f: Facts) => new Set(messages(f, "owner")[0]?.summary.match(/INV-\d+/g)).size;
// The contracts of lesson 18 that renew unless somebody writes in the month that was asked for. Read in the
// documents themselves. A letter can change the day of another contract, and then the letter counts.
export function dueIn(f: Facts): string[] {
  const month = / write in (\w+)\?/.exec(f.runs[0]?.run.goal ?? "")?.[1], day = new Map<string, string>(), docs = (f.world?.documents ?? []).map((d) => ({ id: d.id, body: String(d.body ?? "") }));
  const until = (body: string) => / renews for a year unless we write by \d+ (\w+)/.exec(body)?.[1], other = (body: string) => /changes contract (D-\d+)/.exec(body)?.[1];
  for (const d of [...docs.filter((x) => !other(x.body)), ...docs.filter((x) => other(x.body))]) { const m = until(d.body); if (m) day.set(other(d.body) ?? d.id, m); }
  return [...day].filter(([, m]) => m === month).map(([id]) => id).sort();
}
