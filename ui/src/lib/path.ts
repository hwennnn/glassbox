// The way a step went, in a few plain names.
import type { StepDetail } from "../api/types.ts";
import { span } from "./format.ts";

type Phase = StepDetail["phases"][number];
export const PLAIN: Record<string, string> = { claim: "took the job", deliver: "read what is new", recall: "looked in its memory", assemble: "gathered the context", compact: "squeezed the old steps", fit: "checked the size", send: "called the model", decide: "read the answer", gate: "checked the rules", intent: "wrote down what it is about to do", perform: "did it", result: "wrote down the answer", checkpoint: "saved the step", check: "checked if it is going well" };
// Most phases are quiet. `weight` says which names stay when there are too many: what failed or stopped it always does.
type Dot = { name: string; weight: number; tone: "" | "ask" | "bad" | "warn" };
const dot = (name: string, weight = 1, tone: Dot["tone"] = ""): Dot => ({ name, weight, tone });
function nameOf(p: Phase, all: Phase[], i: number, keys: boolean): Dot | null {
  const s = p.summary, held = /WAITING FOR APPROVAL/.test(s), denied = /DENIED/.test(s);
  switch (p.name) {
    case "claim": return /took over/.test(s) ? dot("a new worker took over", 5) : null;
    case "send": return dot(`called the model${p.ms_sim >= 1000 ? `, ${span(p.ms_sim / 1000)}` : ""}`, p.ms_sim >= 60000 ? 5 : 0);
    case "compact": return /->/.test(s) ? dot("squeezed the old steps", 3) : null;
    case "gate": return /: ask/.test(s) ? dot("a rule asked for you", 5, "ask") : p.status === "fail" ? dot("a rule said no", 5, "bad") : null;
    case "intent": return !/list|read|get|search/.test(s) ? dot("wrote down what it will do", 1) : null;
    case "perform": return p.status === "fail" ? (/simply done again/.test(s) ? dot("did it again, without looking", 5, "bad") : dot("no answer came", 4, "warn")) : !/^(inbox|doc|supplier|order_get|file)/.test(s) ? dot("did it", 2) : null;
    case "result": return held || denied ? null : p.status === "unknown" ? dot("nobody knows if it happened", 5, "warn") : p.status === "fail" ? dot("it did not work", 5, "bad") : p.status === "skipped" ? dot("read the saved answer", 4) : /^Settled \(settle (unknown|refund)/.test(s) && !keys ? dot("sent it again, with a new key", 5, "bad") : /^Settled/.test(s) ? dot("found out what had happened", 4) : null;
    case "check": return p.status === "fail" ? dot("a check failed", 5, "bad") : null;
    case "decide": return p.status === "skipped" && all[i - 1]?.name !== "decide" ? dot("read back its choice", 2) : null;
  }
  return p.status === "fail" ? dot(PLAIN[p.name] ?? p.name, 4, "bad") : null;
}
// What a person would want to know of a step, in order. At most six names: when there are more, the quiet ones go.
export function pathOf(all: Phase[], most = 6, keys = true): Dot[] {
  let names = all.map((p, i) => nameOf(p, all, i, keys)).filter((d) => d !== null);
  names = names.filter((d, i) => names[i - 1]?.name !== d.name);
  for (let w = 0; w < 5 && names.length > most; w++) names = names.filter((d) => d.weight !== w);
  return names;
}
