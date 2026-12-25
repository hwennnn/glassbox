// Test data for the lesson list, the bot view and the improve view.
import { readFileSync } from "node:fs";
import type { RawLab } from "../src/api/adapt.ts";
import type { BotView, ImproveView } from "../src/api/types.ts";

const L = (number: number, title: string, question: string, off: string[] = []): RawLab["lessons"][number] => ({
  page: `docs/lessons/${number}.md`,
  number, title, question, look_at: ["The top of the stack stays the same; only the end changes."], faults: [],
  variants: [...(off.length ? [{ name: "Without the guard", guards_off: off, expect: "It goes wrong.", settings: {} }] : []), { name: "Everything on", guards_off: [], expect: "Each invoice is paid once.", settings: {} }],
});
export const GUARDS = ["journal", "idempotency_keys", "reconcile", "lease_fencing", "pinned_facts", "stable_prefix", "spill", "approval_binding", "permission_gate", "provenance", "evaluator", "stuck_detection", "circuit_breaker", "budget_reserve", "receipts", "memory_putback", "release_gate"];

export const LAB: RawLab = {
  lessons: [
    L(1, "First run", "What does the agent do all day, and what is in its head at each step?"), L(2, "Killed halfway", "What is left when the worker dies in the middle of a payment?", ["reconcile"]),
    L(8, "Yes to what, exactly?", "What did the owner agree to?", ["approval_binding"]), L(13, "A bot with a home", "What was the model told about its own files?", ["receipts"]), L(16, "Getting better, and proving it", "Is the new version better, or lucky?", ["release_gate"]),
  ],
  guards: Object.fromEntries(GUARDS.map((g) => [g, "What it does. Off: what goes wrong."])),
  faults: { crash: { after_intent: "The intent is saved; the request has not left." }, service: { lost_reply: "It does the work and never answers." } },
  live_model: null,
};
// The bot builder's own example answers, so both sides test the same shape.
const read = <T>(name: string): T => JSON.parse(readFileSync(new URL(`../../ui-fixtures/${name}`, import.meta.url), "utf8")) as T;
export const BOT = read<BotView>("bot.json");
export const IMPROVE = read<ImproveView>("improve.json");

// One lesson page and the source file it quotes. The page also tries to be more than text.
export const PAGE = `# First run
<!-- words that only the author sees -->
It **looks before it pays**. See **Step 1, Context** and [the loop](https://example.com/loop).

<img src=x onerror="document.title='broken into'"> and [a bad link](javascript:alert(1)) and [another page](02.md).

<!-- code lab/ops.py Operation.run -->
\`\`\`python
def run(self):
    self.intent()
    ...
    self.outcome()
\`\`\`
`;
export const SOURCE = "import json\n\n\nclass Operation:\n    def run(self):\n        self.intent()\n        answer = self.send()\n        self.outcome()\n";
