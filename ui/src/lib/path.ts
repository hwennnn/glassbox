// The parts of a step as one line of dots, with names only where something is worth a look.
import type { StepDetail } from "../api/types.ts";
import { span } from "./format.ts";

type Phase = StepDetail["phases"][number];
export const PLAIN: Record<string, string> = { claim: "took the job", deliver: "read what is new", recall: "looked in its memory", assemble: "gathered the context", compact: "squeezed the old steps", fit: "checked the size", send: "called the model", decide: "read the answer", gate: "checked the rules", intent: "wrote down what it is about to do", perform: "did it", result: "wrote down the answer", checkpoint: "saved the step", check: "checked if it is going well" };
// Most phases are quiet dots. Only the ones that a person would want to know about have a name. `weight`
// says which names stay when the line would get too long: the thing that failed or stopped it always does.
type Dot = { name: string; weight: number; tone: "" | "ask" | "bad" | "warn" };
const dot = (name: string, weight = 1, tone: Dot["tone"] = ""): Dot => ({ name, weight, tone });
function nameOf(p: Phase, all: Phase[], i: number): Dot | null {
  const s = p.summary, held = /WAITING FOR APPROVAL/.test(s), denied = /DENIED/.test(s);
  switch (p.name) {
    case "claim": return /took over/.test(s) ? dot("a new worker took over", 5) : null;
    case "send": return dot(`called the model${p.ms_sim >= 1000 ? `, ${span(p.ms_sim / 1000)}` : ""}`, p.ms_sim >= 60000 ? 5 : 0);
    case "compact": return /->/.test(s) ? dot("squeezed the old steps", 3) : null;
    case "gate": return /: ask/.test(s) ? dot("a rule asked for you", 5, "ask") : p.status === "fail" ? dot("a rule said no", 5, "bad") : null;
    case "intent": return !/list|read|get|search/.test(s) ? dot("wrote down what it will do", 1) : null;
    case "perform": return p.status === "fail" ? (/simply done again/.test(s) ? dot("did it again, without looking", 5, "bad") : dot("no answer came", 4, "warn")) : !/^(inbox|doc|supplier|order_get|file)/.test(s) ? dot("did it", 2) : null;
    case "result": return held || denied ? null : p.status === "unknown" ? dot("nobody knows if it happened", 5, "warn") : p.status === "fail" ? dot("it did not work", 5, "bad") : p.status === "skipped" ? dot("read the saved answer", 4) : /^Settled/.test(s) ? dot("found out what had happened", 4) : null;
    case "check": return p.status === "fail" ? dot("a check failed", 5, "bad") : null;
    case "decide": return p.status === "skipped" && all[i - 1]?.name !== "decide" ? dot("read back its choice", 2) : null;
  }
  return p.status === "fail" ? dot(PLAIN[p.name] ?? p.name, 4, "bad") : null;
}
// The whole step on one line: names until the line is full, and never more than three quiet dots in a row.
export function pathOf(all: Phase[], room = 74): (Dot | null)[] {
  const out: (Dot | null)[] = [];
  const names = all.map((p, i) => nameOf(p, all, i));
  const long = () => names.reduce((a, d) => a + (d ? d.name.length + 5 : 0), 0);
  for (let w = 0; w < 6 && long() > room; w++) for (let i = 0; i < names.length && long() > room; i++) if (names[i]?.weight === w) names[i] = null;
  for (const d of names) { if (d && out.at(-1)?.name === d.name) continue; if (d || out.length < 3 || out.slice(-3).some(Boolean)) out.push(d); }
  return out;
}
