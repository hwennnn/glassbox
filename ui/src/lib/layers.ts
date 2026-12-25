// The prompt has many blocks. A person can hold five groups in mind, so that is how it is shown first.
// Every group has a name beside its colour: colour never carries the meaning alone.
import type { Block, StepContext } from "../api/types.ts";

export type GroupKey = "rules" | "sum" | "hist" | "facts" | "task";
export const GROUPS: Record<GroupKey, string> = { rules: "Rules and tools", sum: "Summary", hist: "Last steps", facts: "Exact facts", task: "Task now" };
const LAYERS: [RegExp, GroupKey][] = [[/^(tools|rules|home)/, "rules"], [/^summary/, "sum"], [/^turn|^spill/, "hist"], [/^(pinned|memory|evidence)/, "facts"]];
export const groupOf = (layer: string): GroupKey => LAYERS.find(([re]) => re.test(layer))?.[1] ?? "task";

export type Group = { key: GroupKey; name: string; say: string; tokens: number; blocks: Block[]; cached: number; fresh: "" | "new" | "changed" };
export function groupsOf(c: StepContext): Group[] {
  const covered = c.dropped.flatMap((d) => (/summary/.test(d.reason) ? [Number(/Step (\d+)/.exec(d.title)?.[1] ?? 0)] : []));
  return (Object.keys(GROUPS) as GroupKey[]).flatMap((key) => {
    const blocks = c.blocks.filter((b) => groupOf(b.layer) === key);
    if (!blocks.length) return [];
    const steps = [...new Set(blocks.flatMap((b) => { const m = /^Step (\d+)/.exec(b.title); return m ? [Number(m[1])] : []; }))];
    const has = (layer: string) => blocks.filter((b) => b.layer === layer).length;
    const say = {
      rules: ["who it is", ...homeOf(blocks), "its tools"].join(", "),
      sum: covered.length ? `for steps ${Math.min(...covered)} to ${Math.max(...covered)}` : "for the oldest steps",
      hist: !steps.length ? "what was said so far" : steps.length === 1 ? `step ${steps[0]}, word for word` : `${steps[0]} to ${steps.at(-1)}, word for word`,
      facts: [has("pinned") && "amounts and limits, copied by code", has("memory") && "what it remembers", has("evidence") && "older pieces, found again"].filter(Boolean).join("; "),
      task: blocks.some((b) => b.layer === "plan") ? "goal, plan, money left" : "goal, money left",
    }[key];
    const fresh = key === "sum" && blocks.some((b) => b.changed === "new") ? "new" : blocks.some((b) => b.changed !== "same") ? "changed" : "";
    return [{ key, name: GROUPS[key], say, tokens: sum(blocks), blocks, cached: sum(blocks.filter((b) => b.cache === "read")), fresh }];
  });
}
// The files of a bot are "its files". Anything else that was laid on the table is called by its name.
export const homeOf = (blocks: Block[]) => { const own = blocks.filter((b) => b.layer === "home"), named = own.filter((b) => !/\.md|^Files|^Home/i.test(b.title)); return [...(own.length > named.length ? ["its files"] : []), ...named.map((b) => b.title.charAt(0).toLowerCase() + b.title.slice(1))]; };
export const sum = (blocks: { tokens: number }[]) => blocks.reduce((a, b) => a + b.tokens, 0);

// The title of one block inside its group.
export function blockName(b: Block): string {
  if (b.layer === "tools") return "Its tools";
  if (b.layer === "rules") return "Its rules";
  if (b.layer === "pinned") return "Copied by code";
  const m = /^(Step \d+): (.*)/.exec(b.title);
  if (!m) return b.title.replace(/^Summary c\d+$/, "The summary").replace(/^Evidence .*/, "Found again");
  if (/^Message from owner/.test(m[2]!)) return `${m[1]}, what you wrote`;
  if (/ changed$/.test(m[2]!)) return `${m[1]}, the news that ${m[2]}`;
  return m[2] === "reply" || m[2] === "Reply" ? `${m[1]}, what it said` : m[2] === "owner" ? `${m[1]}, from you` : `${m[1]}, what came back from ${m[2] === "say" ? "the chat" : m[2]!.replaceAll("_", " ")}`;
}
// A copy of a run can leave out one piece of the prompt. This is the name of that piece on the screen.
export function takenOut(s: { settings?: Record<string, unknown> } | null): string {
  const gone = s?.settings?.without as { layer?: string } | null | undefined;
  return gone?.layer ? GROUPS[groupOf(gone.layer)] : "";
}
