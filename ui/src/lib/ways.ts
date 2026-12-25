// What is different in one way of a lesson: the protections that are off, and the settings that were changed.
// A way without a protection off can still differ, so both are said.
import type { Variant } from "../api/types.ts";
import { num, words } from "./format.ts";

export const GUARD: Record<string, string> = { journal: "writing down before acting", idempotency_keys: "the same key for each try", reconcile: "looking before trying again", lease_fencing: "refusing a late worker", pinned_facts: "exact facts copied by code", stable_prefix: "a prompt that starts the same", spill: "long answers kept on disk", approval_binding: "a yes to exactly this", permission_gate: "rules before every call", provenance: "asking who said it", evaluator: "checking the shop, not the words", stuck_detection: "noticing circles", circuit_breaker: "leaving a dead service alone", budget_reserve: "setting money aside first", receipts: "knowing what the model was told", memory_putback: "putting lost notes back", release_gate: "proof before a change ships", undo: "taking back a job that cannot be finished", due_key: "one run for each planned time", try_budget: "three tries, and then the shelf", program_version: "a run keeps the program it began with" };

const SET: Record<string, (v: unknown) => string> = {
  missed: (v) => (v === "skip" ? "missed times are skipped" : "missed times are made up for"),
  one_by_one: () => "one worker takes the jobs in their order",
  crash_wait: () => "a crashed job waits before its next try",
  shelf: () => "a dead job goes on a shelf",
  router: (v) => (v ? "a worker does the work" : "works in the chat itself"),
  one_head: () => "one head reads everything, without helpers",
  window: (v) => `room for ${num(Number(v))} tokens`,
  check_digests: (v) => (v ? "code checks what a helper says" : "nobody checks what a helper says"),
  helpers_write: () => "every helper writes on the list",
  helper_budget: (v) => `$${v} for each helper`,
  skills_in_full: () => "every skill stands in the prompt, in full",
  skill_lines: (v) => `the lines of the skills are ${v}`,
  learns: () => "it may write new skills",
  handover: (v) => (v === "last_words" ? "a shift gets the end of the old chat" : v === "loose_note" ? "a shift leaves a note in its own words" : words(String(v))),
  kill_reply: () => "the worker is killed while it answers",
  gate_noise: (v) => `the model slips in ${Math.round(Number(v) * 100)}% of the calls`,
  release_after: (v) => `a new program goes live after ${num(Number(v) / 3600)} hours`,
  patched: () => "the new program knows the old names",
  lease_seconds: (v) => `a silent worker is replaced after ${num(Number(v) / 3600)} hours`,
};
export function differsBy(v: Variant): string {
  const off = v.guards_off.map((g) => GUARD[g] ?? words(g)), set = Object.entries(v.settings ?? {}).map(([k, x]) => SET[k]?.(x) ?? `${words(k)}: ${JSON.stringify(x)}`);
  return [off.length && `Off: ${off.join(", ")}.`, set.length && `Setting: ${set.join(", ")}.`].filter(Boolean).join(" ") || "Every protection is on.";
}
// Protections that are off in this run and not by the way that was picked: somebody turned them off.
export const offHere = (guards: Record<string, boolean>, way: string[]) => Object.keys(guards).filter((g) => !guards[g] && !way.includes(g));
