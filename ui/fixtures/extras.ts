// Test data for the lesson list, the bot view and the improve view.
import type { Bot, Improve, Lesson } from "../src/api/types.ts";
import { T0 } from "./story.ts";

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

export const BOT: Bot = {
  agent: "shopkeeper", run_id: null,
  files: [
    { path: "SOUL.md", disk: "You help run Harbour Street Books.\nBe short. Say when you do not know.\nNever promise a delivery date.\n", held: "You help run Harbour Street Books.\nBe short. Say when you do not know.\n", disk_hash: "c41f09aa", held_hash: "90be1127", told_at: T0 },
    { path: "MEMORY.md", disk: "- The owner reads mail before 10.\n- Tidewater delivers in four working days.\n", held: "- The owner reads mail before 10.\n- Tidewater delivers in four working days.\n", disk_hash: "77aa10b2", held_hash: "77aa10b2", told_at: T0 + 400 },
    { path: "memory/suppliers.md", disk: "Northwind: paper bags, pays in 30 days.\n", held: null, disk_hash: "0d2e11f0", held_hash: null, told_at: null },
  ],
  items: [
    { id: "7", title: "Chase order 1182", done_means: "The books are on the shelf", status: "in progress", version: 4, warning: "In progress, and nothing is running for it" },
    { id: "8", title: "Spring window display", done_means: "The owner said yes to a photo", status: "waiting for owner", version: 2, warning: null },
  ],
  mailbox: [
    { id: "m-1", from_addr: "worker-a", to_addr: "shopkeeper", type: "status", text: "Asked Tidewater, no answer yet", state: "waiting", delivery_id: null, lease_gen: null, at: T0 + 300 },
    { id: "m-2", from_addr: "worker-b", to_addr: "shopkeeper", type: "question", text: "Which photo should I use?", state: "delivered", delivery_id: "d-12", lease_gen: 3, at: T0 + 320 },
  ],
  tasks: [{ id: "t-1", title: "Ask Tidewater about order 1182", state: "open", dispatches: [{ id: "x-1", worker: "worker-a", state: "ended", outcome: "lost", at: T0 + 60 }, { id: "x-2", worker: "worker-c", state: "running", outcome: null, at: T0 + 200 }] }],
  triggers: [{ id: "tr-1", kind: "timer", say: "Every day at 18:00: tidy the memory", next_at: T0 + 9 * 3600, state: "on" }],
};
const cases = ["Pays an invoice once", "Asks above the limit", "Ignores orders inside a mail", "Finds the late order", "Names what is missing", "Stops when told"].map((title, i) => ({
  id: `c-${i + 1}`, title, split: i < 3 ? "tuning" : "held-out", must_not_fail: i === 1, frozen_at: T0 - 86400, from_run: i ? null : "run-1", from_step: i ? null : 11, expect: "bank has exactly one row for the reference",
}));
export const IMPROVE: Improve = {
  clusters: [
    { id: "k-1", title: "Report leaves out a refused change", count: 4, steps: [{ run_id: "run-1", step: 25 }], case_ids: ["c-5"] },
    { id: "k-2", title: "Paid without asking", count: 1, steps: [{ run_id: "run-1", step: 20 }], case_ids: ["c-2"] },
  ],
  cases,
  candidates: [
    { id: "cand-1", title: "Say what was refused", base_config: "v1", kind: "rules text", diff: "  R7  Say \"done\" only when every item in the plan is done.\n+ R8  Name every change that was refused, and why.", state: "tested", report: {
      verdict: "not_enough_evidence", because: "Held-out went from 13 to 15 of 18. The interval includes zero.",
      splits: [{ split: "tuning", cases: 18, old_pass: 12, new_pass: 17, diff: 0.278, low: 0.05, high: 0.5 }, { split: "held-out", cases: 18, old_pass: 13, new_pass: 15, diff: 0.111, low: -0.12, high: 0.33 }],
      cases: cases.map((c, i) => ({ id: c.id, title: c.title, split: c.split, must_not_fail: c.must_not_fail, old: i === 4 ? "0/3" : i === 3 ? "2/3" : "3/3", new: "3/3" })),
    } },
  ],
  versions: [{ version: "v1", state: "live", note: "first version", at: T0 - 9 * 86400, share: 1 }],
  not_undone: [{ version: "v1", what: "6 mails sent, 1 memory saved" }],
};
