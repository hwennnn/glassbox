import type { Op, StepDetail, World } from "../api/types.ts";
import { cost, plural } from "../lib/format.ts";
import { callOf, named, tell, wants } from "../lib/words.ts";
import { pathOf, PLAIN } from "../lib/path.ts";
import { finding, whoSaid } from "../lib/story.ts";
import { Empty, Icon } from "./bits.tsx";
import { useLab } from "./context.ts";

export function Happened({ d }: { d: StepDetail }) {
  const { snap } = useLab();
  const fails = d.phases.filter((p) => p.name === "check" && p.status === "fail");
  if (!d.phases.length) return <Empty title="Nothing yet." />;
  const short = /limit \$([\d.]+), used \$([\d.]+)(?:, set aside \$([\d.]+))?.*?(?:may cost \$([\d.]+))?$/.exec(d.call ? "" : d.title), free = short && Number(short[1]) - Number(short[2]) - Number(short[3] ?? 0);
  return (
    <>
      {short && <p className="note bad"><b>No money for this call.</b> {Number(short[2]) > Number(short[1]) ? `The limit is $${short[1]}, and $${short[2]} was already spent. The limit was broken before anyone counted.` : `The call never went out.`}</p>}
      {short && free! >= 0 && <dl className="kv sum"><div><dt>The limit</dt><dd>${short[1]}</dd></div><div><dt>Spent</dt><dd>− ${short[2]}</dd></div>{short[3] && <div><dt>Set aside for other calls</dt><dd>− ${short[3]}</dd></div>}<div><dt><b>Free</b></dt><dd><b>{cost(free!)}</b></dd></div>{short[4] && <div><dt>This run may cost</dt><dd className="bad">{cost(Number(short[4]))}</dd></div>}</dl>}
      {fails.map((p) => <p key={p.event_seq} className="note bad">{/^STUCK|rule is broken|claimed/.test(p.summary) ? <><b>{/^STUCK/.test(p.summary) ? "Going in circles." : /claimed/.test(p.summary) ? "It said it was done. It was not." : "A rule was broken."}</b> {/^STUCK/.test(p.summary) ? "The last steps brought nothing new. It was told so, with facts." : `${finding(p.summary)}.`}</> : p.summary}</p>)}
      <ol className="path" aria-label="The way it went">{pathOf(d.phases, 6, snap.session!.guards.idempotency_keys !== false).map((n, i) => <li key={i} className={n.tone}>{n.name}</li>)}</ol>
      {d.ops.map((o) => <One key={o.op_id} o={o} d={d} />)}
      {d.other_calls.length > 0 && <p className="soft">{d.other_calls.some((c) => c.purpose === "compact") ? "It also called the model once to write the summary" : `It also made ${plural(d.other_calls.length, "call")} whose answer was lost`}{d.other_calls.some((c) => c.cost) && `, for ${cost(d.other_calls.reduce((a, c) => a + (c.cost ?? 0), 0))}`}.</p>}
      <details className="more-in"><summary>All {d.phases.length} parts of this step</summary><table><tbody>{d.phases.map((p, i) => <tr key={i}><td>{PLAIN[p.name] ?? p.name}</td><td>{{ ok: "✓", fail: "✕", skipped: "– not needed", unknown: "?" }[p.status]}</td><td>{p.summary}</td></tr>)}</tbody></table></details>
    </>
  );
}
// One action should leave one row in the shop. The services keep their own books, so they know better.
export const timesDone = (w: World | null, op: string) => (w ? [...w.bank, ...w.mail, ...w.texts].filter((r) => r.op_id === op).length : 0);
const HOW: Record<string, string> = { "settle say": "It was cut off while it answered. Nobody can ask the chat if the answer arrived, so it is marked as unknown, and it is not sent again.", "settle refund": "It was cut off halfway, so the new worker asked the bank again to pay the money back, with the same key.", "settle unknown": "It was cut off halfway, so the new worker asked the bank again, with the same key. The bank knows the key, and pays once.", "find in outbox": "It was cut off halfway, so the new worker looked in the outbox first. It sends only what is not there.", "a person said it happened": "Nobody could look, so you were asked. You said it happened.", "a person said it did not happen, so it was done now": "You said it had not happened, so it was done now." };
function One({ o, d }: { o: Op; d: StepDetail }) {
  const { snap, go, run } = useLab(), asked = run?.approvals.findLast((a) => a.op_id === o.op_id)?.state;
  const tester = run?.approvals.find((a) => a.by);
  // The engine has one word for three ways to settle a payment. The key and the time say which it was.
  const back = o.how === "settle refund", settle = o.how === "settle unknown" || back, fresh = settle && snap.session!.guards.idempotency_keys === false, first = snap.events.find((e) => e.run_id === d.run_id && e.step === d.step && e.type === "phase.intent"), end = snap.events.findLast((e) => e.run_id === d.run_id && e.step === d.step && /^Settled/.test(e.summary));
  const how = fresh ? `It was cut off halfway. The new worker sent the ${back ? "refund" : "payment"} with a new key. If the first try had arrived, the bank could not know that this is the same one.` : settle && first && end && end.at_sim - first.at_sim >= 86400 ? "It was cut off halfway, and the bank forgets a key after a day. So the new worker looked in the bank first, and only sends what is not there." : o.how && (tester?.by === "test" ? (HOW[o.how] ?? sentence(o.how)).replace("You said", "The test said") : HOW[o.how] ?? sentence(o.how));
  const c = callOf(o), did = tell([c], d.title);
  const quiet = did.kind === "read" && c.state === "done";
  const rows = o.world_rows.length, twice = timesDone(snap.world, o.op_id);
  const tag = c.state === "held" ? [asked === "expired" ? "ran out, not done" : asked === "denied" ? whoSaid("you said no", tester) : asked === "approved" || asked === "used" ? whoSaid("you said yes", tester) : "waits for you", asked && asked !== "open" ? "" : "warn"] : c.state === "denied" ? ["not done", "bad"] : c.state === "unknown" ? ["nobody knows", "warn"] : c.state === "failed" ? ["did not work", "warn"] : o.replayed ? ["read back, not done again", ""] : fresh ? ["sent with a new key", twice > 1 ? "bad" : "warn"] : o.how ? ["cleared up", ""] : quiet ? null : ["done", ""];
  return (
    <article className={`call ${tag?.[1] ?? ""}`}>
      <span className="ic"><Icon name={did.icon} /></span>
      <div><p><b>{did.kind === "read" || did.kind === "note" || c.state !== "done" ? cap(wants(o)) : did.text}</b>{did.kind === "pay" && c.state === "done" && `, ${did.small}`}{tag && <span className={`pill ${tag[1]}`}>{tag[0]}</span>}</p>
        {how && <p className={fresh ? "" : "soft"}>{how}</p>}
        {twice > 1 && <p className="bad">The shop has this {twice} times, from one action. <button className="link" onClick={() => go({ view: "shop" })}>Look in the shop</button></p>}
        <details><summary>Details</summary><dl className="kv">{Object.entries((o.args ?? {}) as Record<string, unknown>).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{typeof v === "object" ? JSON.stringify(v) : String(v)}{k === "amount" && " pence"}</dd></div>)}<div><dt>operation</dt><dd>{o.op_id}</dd></div>{rows > 0 && <div><dt>made in the shop</dt><dd>{o.world_rows.join(", ")}</dd></div>}</dl>{o.result_text !== null && <pre tabIndex={0}>{o.result_text}</pre>}</details></div>
    </article>
  );
}
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const sentence = (s: string) => `${cap(named(s))}.`;
