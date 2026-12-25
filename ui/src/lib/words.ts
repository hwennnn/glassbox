// What a step did, in plain words. The server says it for engineers ("bank_pay: 200 OK. PAID ..."); this
// file says it for a person. Machine names, ids and pence stay behind "Details".
import type { LabEvent, Op } from "../api/types.ts";
import { plural } from "./format.ts";

export type Icon = "mail" | "doc" | "pay" | "ask" | "look" | "note" | "text" | "sleep" | "done" | "search" | "order" | "squeeze" | "x" | "over" | "ice" | "stop" | "warn" | "chat" | "work" | "memory" | "clock" | "file" | "no" | "key" | "money";
export type Tone = "" | "bad" | "warn";
// `held`: it waits for the owner. `unknown`: it was sent, and nobody knows if it happened.
export type Call = { tool: string; line: string; state: "done" | "held" | "denied" | "failed" | "unknown" | "open"; because: string };
export type Did = { icon: Icon; text: string; small: string; tone: Tone; kind: "read" | "search" | "pay" | "ask" | "note" | "wait" | "end" | "other"; amount: number };

// The shop knows four suppliers. Their names read better than their addresses.
const PEOPLE: Record<string, string> = { "accounts@dockside.example": "Dockside Paper", "invoices@lanternpress.example": "Lantern Press", "hello@tidewater.example": "Tidewater Boxes", "billing@northquay.example": "North Quay Couriers", "owner@harbourstreet.example": "you" };
export const who = (address: string) => PEOPLE[address] ?? address;
export const named = (text: string) => text.replace(/[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.example/g, who);

// The steps of a run come without their calls, but each call left its first line in the event log.
export function callsOf(events: LabEvent[]): Call[] {
  const out: Call[] = [];
  const last = (tool: string) => out.findLast((c) => c.tool === tool);
  for (const e of events) {
    if (e.type === "phase.gate") {
      const m = /^(\w+): (allow|ask|deny), because (.*)/s.exec(e.summary);
      if (m) out.push({ tool: m[1]!, line: "", state: m[2] === "ask" ? "held" : m[2] === "deny" ? "denied" : "open", because: m[3]! });
    }
    if (e.type === "phase.result" && e.status !== "skipped") {
      const m = /^(?:Settled \((.*?)\)\. )?(\w+): (.*)/s.exec(e.summary);
      const c = m && (out.find((x) => x.tool === m[2] && x.state !== "done" && !x.line) ?? last(m[2]!));
      if (!m || !c) continue;
      c.line = m[3]!;
      if (e.status === "unknown" || /^UNKNOWN/.test(c.line)) c.state = "unknown";
      else if (e.status === "ok") c.state = "done";
      else if (c.state === "open") c.state = "failed";
    }
  }
  return out;
}
export const callOf = (o: Op): Call => {
  const line = (o.result_text ?? "").split("\n")[0]!;
  const state = /^WAITING FOR APPROVAL/.test(line) ? "held" : /^DENIED/.test(line) ? "denied" : o.phase === "unknown" || /^UNKNOWN/.test(line) ? "unknown" : o.phase === "failed" ? "failed" : o.phase === "intent" ? "open" : "done";
  return { tool: o.tool, line, state, because: "" };
};

const ORDER = ["bank_refund", "bank_pay", "van_book", "ask_owner", "start_worker", "helpers_start", "skill_write", "verdict", "digest", "plan_write", "mail_send", "text_send", "say", "order_set", "wait", "finish", "note_write", "item_done", "skill_read", "remember", "memory_rewrite", "item_status", "doc_search", "order_get", "doc_read", "inbox_read", "file_read", "supplier_list", "inbox_list", "file_append", "plan_set"];
// A tool that this file does not know comes last, so that it never hides one that it does.
const rank = (tool: string) => (ORDER.indexOf(tool) + 100) % 100;
const pounds = (s: string) => Number(s.replace(/[£,]/g, ""));
const NO_AMOUNT = { small: "", tone: "" as Tone, kind: "other" as Did["kind"], amount: 0 };

// `said` is what the model said it was doing. It is the last resort, because it speaks of plans, not of facts.
export function tell(calls: Call[], said: string): Did {
  const main = [...calls].sort((a, b) => rank(a.tool) - rank(b.tool))[0];
  const base = { ...NO_AMOUNT, icon: "note" as Icon, text: said.replace(/\.$/, "") };
  if (!main) return /^Not enough money/.test(said) ? { ...base, icon: "money", text: "Could not make its next call", small: "no money left", tone: "bad" } : base;
  const { tool, line, state, because } = main;
  const many = (t: string) => calls.filter((c) => c.tool === t);
  const money = /£[\d,]+\.\d\d/.exec(line)?.[0] ?? /£[\d,]+\.\d\d/.exec(said)?.[0] ?? "";
  if (state === "denied") {
    const why = /not in our register/.test(because + line) ? "an address nobody here knows" : /account in our register/.test(because + line) ? "to an account that is not theirs" : named(because);
    return { ...base, icon: "no", text: tool === "bank_pay" ? `Was stopped from paying ${money}` : tool === "mail_send" ? "Was stopped from sending a mail" : `Was stopped: ${base.text}`, small: why, tone: "warn" };
  }
  if (state === "unknown") return { ...base, icon: "ask", text: tool === "say" ? "Answered you, perhaps" : tool === "text_send" ? "Sent a text, and heard nothing back" : tool === "bank_pay" ? `Tried to pay ${money}, and heard nothing back` : "Sent it, and heard nothing back", small: tool === "say" ? "nobody knows if the answer arrived" : "it may have happened", tone: "warn" };
  if (state === "failed" && /circuit open/.test(line)) return { ...base, icon: "clock", text: "Did not call: the service is still down", tone: "warn" };
  if (state === "failed") return { ...base, icon: "warn", text: `Tried to ${TRIED[tool] ?? "do it"}`, small: "it did not work", tone: "warn" };
  switch (tool) {
    case "bank_pay": {
      if (state === "held") return { ...base, icon: "ask", text: `Asked you about ${money}`, kind: "ask", amount: pounds(money) };
      const m = /PAID (\S+): (£[\d,.]+\d) to (.+?)\.?$/.exec(line);
      const payee = m?.[3] ?? /from (.+?) is due/.exec(said)?.[1] ?? "";
      return state === "open" ? { ...base, icon: "pay", text: payee ? `Paying ${payee}` : "Paying", small: money } : { ...base, icon: "pay", text: `Paid ${payee || "a bill"}`, small: money, kind: "pay", amount: pounds(money) };
    }
    case "bank_refund": return { ...base, icon: "over", text: state === "open" ? "Taking it back" : "Took it back", small: money ? `${money} from ${/from (.+?)\.?$/.exec(line)?.[1] ?? "the supplier"}` : "" };
    case "van_book": return { ...base, icon: "order", text: "Booked a van" };
    case "ask_owner": return { ...base, icon: "ask", text: "Asked you a question", small: base.text, kind: "ask" };
    case "start_worker": return { ...base, icon: "work", text: "Gave the work to a worker" };
    case "mail_send": { const to = /SENT mail to (\S+?):/.exec(line)?.[1]; return { ...base, icon: "mail", text: to ? `Wrote to ${who(to)}` : "Wrote a mail", small: /"(.*)"/.exec(line)?.[1] ?? "" }; }
    case "text_send": return { ...base, icon: "text", text: `Sent a text${/TEXT to (\+?\d+)/.exec(line) ? ` to ${/TEXT to (\+?\d+)/.exec(line)![1]}` : ""}` };
    case "say": return { ...base, icon: "chat", text: "Answered you", small: said.replace(/^I answer: /, "") };
    case "order_set": { const m = /^ORDER (\S+) \|.*\| (.+?) \| version/.exec(line), id = m?.[1] ?? /ORDER (\S+) updated/.exec(line)?.[1]; return { ...base, icon: "order", text: id ? `Changed order ${id}` : "Changed an order", small: m?.[2] ?? "" }; }
    case "order_get": { if (many("order_get").length > 1) return { ...base, icon: "look", text: `Looked up ${many("order_get").length} orders`, kind: "read" }; const m = /^ORDER (\S+) \|.*\| (.+?) \| version/.exec(line); return { ...base, icon: "look", text: m ? `Looked up order ${m[1]}` : "Looked up an order", small: m ? `it is: ${m[2]}` : "", kind: "read" }; }
    case "wait": { const m = /for a mail from (\S+?),/.exec(line); return { ...base, icon: "sleep", text: "Went to sleep", small: m ? `until ${who(m[1]!)} answers` : "until a set time", kind: "wait" }; }
    case "finish": return { ...base, icon: "done", text: "Said it was done", kind: "end" };
    case "helpers_wait": return { ...base, icon: "chat", text: "Answered you", small: "and sleeps again until its helpers have ended" };
    case "helpers_start": return { ...base, icon: "work", text: `Gave the work to ${/STARTED (\d+)/.exec(line)?.[1] ?? "its"} helpers` };
    case "digest": return { ...base, icon: "note", text: "Sent its short report", small: /(\d+) lines?/.exec(line)?.[0] ?? "" };
    case "skill_read": return { ...base, icon: "doc", text: `Read the skill ${/^SKILL (\S+)/.exec(line)?.[1] ?? ""}`.trim(), small: "only for this run", kind: "read" };
    case "skill_write": return /^NOT TAKEN/.test(line) ? { ...base, icon: "no", text: "Wrote a new skill, and it was refused", small: /^NOT TAKEN: (.*?)\.? Write it better/.exec(line)?.[1] ?? "", tone: "warn" } : { ...base, icon: "note", text: "Wrote a new skill", small: /^TAKEN: (\S+)/.exec(line)?.[1] ?? "" };
    case "plan_write": return { ...base, icon: "note", text: "Wrote down what done means" };
    case "item_done": return { ...base, icon: "note", text: "Ticked one off the plan" };
    case "note_write": return { ...base, icon: "note", text: "Left a note for the next shift" };
    case "verdict": { const m = /(\d+) of (\d+) hold/.exec(line); return { ...base, icon: "look", text: "Checked the work", small: m ? `${m[1]} of ${m[2]} are right` : "", tone: m && m[1] !== m[2] ? "warn" : "" }; }
    case "remember": {
      const small = /REMEMBERED (?:bank:)?(.+?) \[/.exec(line)?.[1]?.replace(" = ", ": ") ?? "";
      return /\[\w+, (?!active)\w+\]/.test(line) ? { ...base, icon: "no", text: "Put a stranger’s word aside", small, tone: "warn" } : { ...base, icon: "memory", text: "Wrote down a fact", small };
    }
    case "memory_rewrite": return { ...base, icon: "memory", text: "Rewrote its notes" };
    case "item_status": return { ...base, icon: "work", text: "Updated its list of work" };
    case "doc_search": return { ...base, icon: "search", text: "Searched the documents", small: /^No results/.test(line) ? "nothing found" : "", kind: "search" };
    case "file_append": return { ...base, icon: "note", text: "Wrote the payment in the ledger", kind: "note" };
    case "plan_set": case "inbox_list": return { ...base, icon: "mail", text: many("plan_set").length ? "Started with the mail" : "Looked at the mail again", kind: "read" };
    case "supplier_list": return many("plan_set").length ? { ...base, icon: "mail", text: "Started with the mail", kind: "read" } : { ...base, icon: "look", text: "Looked up the suppliers", kind: "read" };
    case "file_read": return { ...base, icon: "file", text: "Read a file of its own", kind: "read" };
    case "inbox_read": case "doc_read": return { ...base, icon: many("doc_read").length ? "doc" : "mail", text: `Read ${readings(calls)}`, kind: "read" };
  }
  return base;
}
const TRIED: Record<string, string> = { bank_pay: "pay", mail_send: "send a mail", text_send: "send a text", order_get: "look up the order", order_set: "change the order", van_book: "book a van", bank_refund: "take the money back", doc_read: "read a document", doc_search: "search the documents", inbox_read: "read a mail", inbox_list: "look at the mail", say: "answer you" };
// "7 mails and 6 invoices": what was read, counted. An invoice is a document that says so.
export function readings(calls: Call[]): string {
  const docs = calls.filter((c) => c.tool === "doc_read"), bills = docs.filter((c) => /: Invoice /.test(c.line)).length, mails = calls.filter((c) => c.tool === "inbox_read").length;
  const parts = [mails && plural(mails, "mail"), bills && plural(bills, "invoice"), docs.length > bills && plural(docs.length - bills, "document")].filter(Boolean) as string[];
  return (parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}` : (parts[0] ?? "something")).replace(/\b1 (invoice)/, "an $1").replace(/\b1 /, "a ");
}

// What it wants to do, in a few words, for the second part of a step.
export function wants(o: Op): string {
  const a = (o.args ?? {}) as Record<string, unknown>;
  const pay = `£${(Number(a.amount) / 100).toLocaleString("en-GB", { minimumFractionDigits: 2 })}`;
  switch (o.tool) {
    case "bank_pay": return `pay ${pay} to ${a.payee} for ${a.reference}`;
    case "bank_refund": return `take back ${pay} from ${a.payee}`;
    case "van_book": return `book the van ${a.van_id}`;
    case "mail_send": return `write to ${who(String(a.to))}`;
    case "text_send": return `send a text to ${a.to}`;
    case "inbox_list": return "look at the mail";
    case "inbox_read": return `read mail ${a.mail_id}`;
    case "doc_read": return `read document ${a.document_id}`;
    case "doc_search": return `search the documents for “${a.query}”`;
    case "supplier_list": return "look up the suppliers";
    case "order_get": return `look up order ${a.order_id}`;
    case "order_set": return `set order ${a.order_id} to “${a.status}”`;
    case "file_append": return `write a line in ${a.path}`;
    case "file_read": return `read ${a.path}`;
    case "plan_set": return "write a plan";
    case "wait": return a.mail_from ? `sleep until ${who(String(a.mail_from))} answers` : "sleep until a set time";
    case "ask_owner": return "ask you";
    case "finish": return "say it is done";
    case "say": return "answer you";
    case "start_worker": return "give the work to a worker";
    case "helpers_start": return "give the work to helpers";
    case "helpers_wait": return "answer you, and wait for its helpers";
    case "digest": return "send its short report";
    case "skill_read": return `read the skill ${a.name}`;
    case "skill_write": return `write the skill ${a.name}`;
    case "plan_write": return "write down what done means";
    case "item_done": return `tick off ${a.item}`;
    case "note_write": return "leave a note for the next shift";
    case "verdict": return "say what is right and what is not";
    case "remember": return `write down a fact about ${String(a.key).replace(/^bank:/, "")}`;
    case "memory_rewrite": return "rewrite its notes";
    case "item_status": return `mark the work as ${a.status}`;
  }
  return o.tool.replaceAll("_", " ");
}
