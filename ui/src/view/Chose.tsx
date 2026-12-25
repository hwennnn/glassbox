import type { StepDetail } from "../api/types.ts";
import { groupOf, GROUPS } from "../lib/layers.ts";
import { whoSaid } from "../lib/story.ts";
import { callOf, named, wants } from "../lib/words.ts";
import { BlobText, Empty } from "./bits.tsx";
import { useLab } from "./context.ts";

const SIGN = { allow: ["✓", "Allowed", ""], ask: ["?", "Asked you", "warn"], deny: ["✕", "Stopped it", "bad"] } as const;
// What the choice rested on, from the records of code. The end of "Saw" and the tab "Chose" both show it.
export function reasons(d: StepDetail) {
  const list = d.ops.map(wants);
  const ledger = list.length > 1 && d.ops[0]!.tool === "file_append" ? list.shift() : null;
  const say = list.length ? `It chose to ${list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list.at(-1)}` : list[0]}.` : `It chose to do nothing: “${d.title}”`;
  const facts = d.why.rules_matched.map((r) => { const b = d.context?.blocks.find((x) => x.no === r.from_block); return { text: r.text, group: b && groupOf(b.layer) }; }).filter((x, i, all) => all.findIndex((y) => y.text === x.text && y.group === x.group) === i);
  const rules = d.why.policy.filter((p) => p.rule !== "harmless" && p.rule !== "default").filter((p, i, all) => all.findIndex((y) => y.because === p.because) === i)
    .filter((p, _, all) => !/nobody was asked yet/.test(p.because) || all.filter((y) => y.verdict === "ask").length === 1); // the limit already says why
  return { ledger, say, facts, rules };
}
// The choice, what it rested on, and what code said about it. This is evidence, not the model's own story.
export function Chose({ d }: { d: StepDetail }) {
  const { look, setLook, go, run } = useLab();
  if (!d.ops.length && !d.call) return <Empty title={d.title.startsWith("Not enough money") ? "It never got to choose. There was no money for the call." : "It has not chosen yet."} />;
  const { ledger, say, facts, rules } = reasons(d);
  const seen = (key: string) => { setLook({ groups: look.groups.includes(key) ? look.groups : [...look.groups, key] }); go({ part: "saw" }, true); };
  const denied = d.ops.map(callOf).some((c) => c.state === "denied");
  const others = [...new Set(d.why.alternatives.map((a) => a.action))];
  return (
    <>
      <p className="lead">{say}</p>
      {ledger && <p className="soft">It also wrote the payment before this one in the ledger.</p>}
      <h3>Because</h3>
      {!facts.length && <p className="soft">No reason was recorded for this choice.</p>}
      <ul className="why">{facts.map((f, i) => <li key={i}><span className="ic">·</span><span>{sentence(f.text)}{f.group && <> It saw this in <button className="link" onClick={() => seen(f.group!)}><span className={`sw g-${f.group}`} />{GROUPS[f.group]}</button>.</>}</span></li>)}</ul>
      <h3>What the rules said</h3>
      {!rules.length && <p className="soft">It changes nothing outside, so no rule had to look at it.</p>}
      <ul className="why">{rules.map((p, i) => { const [sign, word, tone] = SIGN[p.verdict]; return <li key={i} className={tone}><span className="ic">{sign}</span><span><b>{word}:</b> {whoSaid(because(p.because), run?.approvals.find((a) => a.by))}.</span></li>; })}</ul>
      {others.length > 0 && <><h3>What it could have done instead</h3><p>{denied ? "Do it all the same. Code does not let it: the model cannot talk its way past a rule." : "Pay at once, without asking. Code does not let it."}</p></>}
      {d.call && <details className="more-in"><summary>What the model wrote</summary><BlobText sha={d.call.reply_ref} /></details>}
    </>
  );
}
export const sentence = (s: string) => `${s.charAt(0).toUpperCase()}${s.slice(1)}.`;
export function because(s: string): string {
  const was = /was for something else \(amount: (\d+) -> (\d+)\)/.exec(s), gbp = (p: string) => `£${(Number(p) / 100).toLocaleString("en-GB", { minimumFractionDigits: 2 })}`;
  if (was) return `your yes was for ${gbp(was[1]!)}, and this is ${gbp(was[2]!)}`;
  if (/nobody was asked yet/.test(s)) return "nobody had asked you yet";
  if (/was approved, same arguments/.test(s)) return "you said yes to exactly this";
  return named(s).replace(/: the owner decides$/, ", so you decide").replace("our register", "the shop's own list");
}
