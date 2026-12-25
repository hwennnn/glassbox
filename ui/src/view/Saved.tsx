import type { StepDetail } from "../api/types.ts";
import { cost } from "../lib/format.ts";
import type { Icon as Name } from "../lib/words.ts";
import { Empty, Icon } from "./bits.tsx";
import { useLab } from "./context.ts";

type Row = { icon: Name; text: string; was?: string; now?: string; more?: string[]; long?: string };
// What stands in the database after this step and did not before, in words. The rows themselves are one press away.
export function savedRows(d: StepDetail): Row[] {
  const out: Row[] = [];
  const facts: string[] = [];
  let kept = 0;
  const plain = (v: unknown) => (typeof v === "string" ? v : JSON.stringify(v));
  for (const s of d.saved) {
    const id = `${s.table}/${s.key}`, n = Number(s.after) - Number(s.before);
    if (s.table === "pinned") facts.push(plain(s.after).replace(/^OWNER RULE: "?(.*?)"?$/s, "You said: $1").replace(/^UNPAID /, "To pay: ").replace(/^PAID /, "Paid: "));
    else if (s.table === "evidence") kept++;
    else if (id === "state/plan") out.push({ icon: "note", text: "Its plan", more: s.after as string[] });
    else if (id === "state/idle_steps") Number(s.after) > 0 && out.push({ icon: "over", text: "Steps in a row that brought nothing new", was: plain(s.before), now: plain(s.after) });
    else if (id === "state/repairs") out.push({ icon: "over", text: "Times it was sent back to mend its work", was: plain(s.before), now: plain(s.after) });
    else if (id === "state/nudges") out.push({ icon: "over", text: "Times it was told that it goes in circles", was: plain(s.before), now: plain(s.after) });
    else if (id === "run/budget_used") out.push({ icon: "money", text: "Money spent on the model", was: cost(Number(s.before)), now: cost(Number(s.after)) });
    else if (s.table === "journal") out.push({ icon: "note", text: `${n} new lines in the journal`, more: ["What it meant to do, and what came back. The next worker reads this first."] });
    else if (s.table === "checkpoint") out.push({ icon: "done", text: `Step ${s.key} is safe`, more: ["Another worker can go on from here."] });
    else if (s.table === "summary") out.push({ icon: "squeeze", text: "A summary took the place of the oldest steps", long: plain(s.after) });
    else if (s.table === "approval") out.push({ icon: "ask", text: "A question to you", more: [(s.after as { shown?: string }).shown ?? ""] });
    else out.push({ icon: "file", text: id.replace("/", ", ").replaceAll("_", " "), was: s.before === null ? undefined : plain(s.before), now: plain(s.after) });
  }
  if (facts.length) out.unshift({ icon: "key", text: facts.length === 1 ? "One exact fact, copied by code" : `${facts.length} exact facts, copied by code`, more: facts });
  if (kept) out.push({ icon: "file", text: kept === 1 ? "One full answer, kept so it can be searched" : `${kept} full answers, kept so they can be searched` });
  return out;
}
export function Saved({ d }: { d: StepDetail }) {
  const { snap, setAt, go } = useLab();
  const rows = savedRows(d);
  const end = snap.events.findLast((e) => e.run_id === d.run_id && e.step === d.step)?.at_sim ?? d.at_sim;
  if (!rows.length) return <Empty title="Nothing is saved yet." />;
  return (
    <>
      <ul className="saved">{rows.map((r, i) => <li key={i}><span className="ic"><Icon name={r.icon} /></span><div><p><b>{r.text}</b>{r.now !== undefined && <span className="change">{r.was !== undefined && <><s>{r.was}</s> → </>}{r.now}</span>}</p>{r.more?.map((m, j) => <p key={j} className="soft">{m}</p>)}{r.long && <details><summary>Read it</summary><p className="saved-text">{r.long}</p></details>}</div></li>)}</ul>
      <p><button className="link" onClick={() => { setAt(end); go({ view: "shop" }); }}>Show the shop as it was after this step</button></p>
      <details className="more-in"><summary>Show rows</summary><table><thead><tr><th>Table</th><th>Row</th><th>Before</th><th>After</th></tr></thead><tbody>{d.saved.map((s, i) => <tr key={i}><td>{s.table}</td><td>{s.key}</td><td>{cell(s.before)}</td><td>{cell(s.after)}</td></tr>)}</tbody></table></details>
    </>
  );
}
const cell = (v: unknown) => (v === null ? "–" : typeof v === "string" ? v : JSON.stringify(v));
