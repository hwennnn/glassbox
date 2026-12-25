// Test data for the lesson list, the bot view and the improve view.
import { readFileSync } from "node:fs";
import type { BotView, ImproveView, Lesson } from "../src/api/types.ts";

const L = (n: number, id: string, title: string, one_line: string, guards: string[], rest: Partial<Lesson> = {}): Lesson => ({
  id, n, title, one_line, guards, view: "run", faults: [], doc: null,
  guide: { do: ["Press Play and follow the steps."], watch: ["What each step adds to the context."], off: null }, ...rest,
});
export const LESSONS: Lesson[] = [
  L(1, "first-run", "First run", "One agent closes the month. Open any step and see the exact prompt.", ["journal"], {
    guide: { do: ["Press Next step, then open the step.", "Open Context and read the stack from top to bottom."], watch: ["The top of the stack stays the same; only the end changes.", "The intent is saved before the call, the result after it."], off: { guard: "stable_prefix", say: "The clock moves into the rules. Watch the cached part of the stack disappear." } },
  }),
  L(2, "killed-halfway", "Killed halfway", "The worker dies in the middle of a payment. Another one carries on.", ["journal", "reconcile"], {
    faults: [{ point: "service_committed_no_reply", say: "The bank commits, the worker dies before it saves the answer" }],
    guide: { do: ["Play until step 11, or press Kill the worker at any time.", "Open the step that crashed."], watch: ["The results before the crash are read, not done again.", "One payment stands in the bank."], off: { guard: "reconcile", say: "The next worker pays again without asking the bank." } },
  }),
  L(5, "forgetting-safely", "Forgetting safely", "Old turns become one block. Exact facts are copied by code.", ["pinned_facts"]),
  L(8, "yes-to-what", "Yes to what, exactly?", "The owner's yes covers one set of arguments.", ["approval_binding"]),
  L(13, "bot-home", "A bot with a home", "Files on disk, and what the model was told about them.", ["receipts"], { view: "bot" }),
  L(16, "getting-better", "Getting better, and proving it", "One change, tested on cases it cannot see.", ["release_gate"], { view: "improve" }),
];
export const GUARDS = ["journal", "idempotency_keys", "reconcile", "lease_fencing", "pinned_facts", "stable_prefix", "spill", "approval_binding", "permission_gate", "provenance", "evaluator", "stuck_detection", "circuit_breaker", "budget_reserve", "receipts", "memory_putback", "release_gate"];

// The bot builder's own example answers, so both sides test the same shape.
const read = <T>(name: string): T => JSON.parse(readFileSync(new URL(`../../ui-fixtures/${name}`, import.meta.url), "utf8")) as T;
export const BOT = read<BotView>("bot.json");
export const IMPROVE = read<ImproveView>("improve.json");
