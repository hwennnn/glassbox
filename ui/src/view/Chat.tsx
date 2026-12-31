import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client.ts";
import type { Approval, LabEvent, RunDetail } from "../api/types.ts";
import { isOver } from "../lib/derive.ts";
import { whoGot } from "../lib/facts.ts";
import { wholeOf } from "../lib/whole.ts";
import { money, when } from "../lib/format.ts";
import { useLoad } from "../lib/hooks.ts";
import { sayNext } from "../lib/guides.ts";
import { buildActs, buildLine, finding, plainKey, tooLate, whoSaid, type Act } from "../lib/story.ts";
import { callsOf, named } from "../lib/words.ts";
import { Icon } from "./bits.tsx";
import { because } from "./Chose.tsx";
import { titled } from "./Agent.tsx";
import { useLab } from "./context.ts";

type Item = Act | { kind: "me" | "it"; key: string; seq: number; text: string; note?: string; step?: number; old?: boolean } | { kind: "ask"; key: string; seq: number; ask: Approval };
const NONE: LabEvent[] = [];
export function Chat({ run, bot }: { run: RunDetail; bot: boolean }) {
  const { snap, told, act, lesson, variant, look, recorded } = useLab();
  const [text, setText] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const from = recorded ? null : run.run.parent_run_id, parent = useLoad(from ? `past/${from}` : null, 0, async () => { const p = await api.run(from!); const until = p.steps.find((x) => x.step === run.run.forked_at_step)?.first_seq ?? 0; return (await api.events(p.run.session_id)).filter((e) => (e.run_id === from || e.run_id === null) && e.seq < until); }), before = parent.data ?? NONE;
  const items = useMemo(() => {
    const out: Item[] = bot ? [] : [{ kind: "me", key: "goal", seq: -1e9, text: run.run.goal }];
    out.push(...buildActs(buildLine(run, snap.events, snap.session!.guards, told)));
    const at = (step: number) => (run.steps.find((s) => s.step === step)?.first_seq ?? 0) + 0.5;
    for (const e of snap.events) {
      if (e.run_id !== null && e.run_id !== run.run.id) continue;
      if (e.type === "owner.said" || (e.type === "message" && e.actor === "owner")) out.push({ kind: "me", key: `e${e.seq}`, seq: e.seq, text: e.summary });
      else if (e.type === "lead.said" || (e.type === "message" && e.actor === "bot")) out.push({ kind: "it", key: `e${e.seq}`, seq: e.seq, text: plainKey(e.summary), step: e.step ?? undefined });
      else if (e.type === "phase.deliver" && e.step === 1 && /^OWNER: /.test(e.summary)) out.push({ kind: "me", key: `e${e.seq}`, seq: -1e9 + 1, text: e.summary.slice(7) });
    }
    for (const m of snap.world?.mail ?? []) if (m.run_id === run.run.id && m.step && /^owner@/.test(String(m.to))) out.push({ kind: "it", key: `m${m.id}`, seq: at(m.step) + 0.1, text: String(m.body ?? ""), note: `By mail: ${m.subject}`, step: m.step });
    // A copy has the past of the run it came from, so what you said then counts here too.
    if (!bot) for (const e of before) if (e.type === "owner.said" || (e.type === "message" && e.actor === "owner") || (e.type === "phase.deliver" && e.step === 1 && /^OWNER: /.test(e.summary))) out.push({ kind: "me", key: `b${e.seq}`, seq: -1e8 + e.seq, text: e.summary.replace(/^OWNER: /, ""), old: true });
    for (const a of run.approvals) out.push({ kind: "ask", key: a.id, seq: at(a.step) + 0.2, ask: a });
    return out.sort((a, b) => a.seq - b.seq);
  }, [run, snap.events, snap.world, snap.session, told, bot, before]);
  // Stay at the newest line. A card can grow after it is there, so watch the height.
  useEffect(() => {
    const el = box.current!, down = () => el.scrollTo(0, el.scrollHeight);
    down();
    const ro = new ResizeObserver(down);
    ro.observe(el);
    ro.observe(el.firstElementChild!);
    return () => ro.disconnect();
  }, [items.length]);
  const name = bot ? titled(run.run.agent) : "the bookkeeper", closed = snap.session!.stopped || (!bot && isOver(run.run));
  const whole = wholeOf(snap.session!.runs, snap.events), goesOn = !bot && isOver(run.run) && !!whole && !whole.over;
  const send = async (t: string) => { if (t.trim() && (await act("Sending the message", () => api.message(snap.session!.id, run.run.id, t.trim())))) setText(""); };
  // Only when the guide asks for it: two quick presses must not send two messages.
  const hint = bot && lesson && /^(say|free)$/.test(look.place) ? sayNext(lesson.n, variant, items.filter((i) => i.kind === "me").length) : null;
  return (
    <>
      <div className="chat" ref={box} tabIndex={0} aria-label="Chat"><div>
        {items.map((i) => (i.kind === "act" ? <Did key={i.key} a={i} /> : i.kind === "ask" ? <Ask key={i.key} a={i.ask} /> : <Said key={i.key} i={i} run={run.run.id} />))}
        {!items.length && <p className="soft">Nothing was said yet. You own the shop, and {name} works for you.</p>}
      </div></div>
      {hint && !text && <button className="hint" data-tip="say" onClick={() => void send(hint)}><span>Say this</span>{hint.length > 90 ? `${hint.slice(0, 84).replace(/ \S*$/, "")} … and so on, ${new Set(hint.match(/INV-\d+/g)).size} in all.` : hint}</button>}
      {!recorded && <form className="comp" onSubmit={(e) => { e.preventDefault(); void send(text); }}>
        <textarea rows={1} value={text} aria-label={`Write to ${name}`} placeholder={snap.session!.stopped ? "Everything is stopped" : goesOn ? "This run has ended, the job goes on" : closed ? `${name.replace("the", "The")} has finished` : `Write to ${name}`} disabled={closed}
          onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(text); } }} />
        {text.trim() && <button className="btn line">Send</button>}
      </form>}
    </>
  );
}
function Did({ a }: { a: Act }) {
  const { openStep, snap } = useLab();
  const inside = <><Icon name={a.icon} /><span><b>{whoGot(a.text, snap.world, a.run, a.from, a.to)}</b>{a.more}</span>{a.from > 0 && <span className="ref">{a.from === a.to ? `step ${a.from}` : `steps ${a.from}–${a.to}`}</span>}</>;
  return a.from > 0 ? <button className={`act ${a.tone}`} onClick={() => openStep(a.run, a.from)}>{inside}</button> : <p className={`act ${a.tone}`}>{inside}</p>;
}
function Said({ i: { kind, text, note, step, old }, run }: { i: { kind: "me" | "it"; text: string; note?: string; step?: number; old?: boolean }; run: string }) {
  const { openStep } = useLab();
  return <article className={old ? `${kind} old` : kind} aria-label={kind === "me" ? "You" : "The agent"}>{(note || old) && <small>{note ?? "Said before the copy was made"}</small>}{text}{step && <button className="ref" onClick={() => openStep(run, step)}>step {step}</button>}</article>;
}

const DONE: Record<Approval["state"], string> = { open: "", approved: "You said yes", used: "You said yes", denied: "You said no", expired: "The question ran out", landed: "You said it happened", not_landed: "You said it did not happen", answered: "You answered" };
type Pay = { amount?: number; payee?: string; reference?: string };
// Code reads this answer, not the model: only the word "accept" at the start lets damage stand. So it is a button.
const HOW = / Begin your answer with "accept".*$/;
// What it asks, in words. The number is the thing to read, so it stands alone and large.
function question(a: Approval, reason: string): { lead: string; big?: string; text: string } {
  const p = (a.args ?? {}) as Pay;
  if (a.kind === "action" && p.amount) return { lead: "May I pay this?", big: money(p.amount / 100), text: `${p.payee}, invoice ${p.reference}.\n${reason}` };
  if (a.kind === "action") return { lead: "May I do this?", text: a.shown_text };
  if (a.kind === "outcome") return { lead: "Did this arrive?", text: `${named(a.shown_text.replace(/^I tried this and never heard back: /, "").replace(/ Did it arrive\?$/, "")).replace("TEXT to", "A text to").replace("handed to the network.", "went out, and I never heard back. I cannot ask the network.")}\nThe Shop tab shows what is really there.` };
  if (/checks? |NOT DONE|must always hold/.test(a.shown_text)) { const said = a.shown_text.replace(HOW, ""); return { lead: /must always hold/.test(a.shown_text) ? "A rule was broken. How shall I go on?" : /repair/.test(a.shown_text) ? "I tried twice to mend it. What now?" : "Something is not right. What now?", text: `${cap(finding(said.replace(/^Something that must always hold is broken\. /, "").replace(/ How shall I go on\?$/, "").replace(/ What now\?$/, "")))}.`.replace("..", ".") }; }
  const shelf = SHELF.exec(a.shown_text);
  if (shelf) return { lead: "This job is on the shelf.", text: `${shelf[1]} workers crashed on it, at step ${shelf[2]}. The last error:\n${shelf[3]}` };
  return { lead: "It asks you", text: a.shown_text.replace(/: this is about \S+\. May I\?$/, ". May I pay it?") };
}
// A job that no worker survived. Send it again, or drop it: a no in words would do nothing.
const SHELF = /^ON THE SHELF: (\d+) workers crashed at step (\d+)\. The last error: (.*)\. Mend the cause first\..*$/s;
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
function Ask({ a }: { a: Approval }) {
  const { act, openStep, atSim, snap, run, recorded } = useLab();
  const [answer, setAnswer] = useState("");
  const why = useMemo(() => callsOf(snap.events.filter((e) => e.run_id === a.run_id && e.step === a.step)).find((c) => c.state === "held")?.because ?? "", [snap.events, a.run_id, a.step]);
  const limit = /is over (£[\d,]+)\.00/.exec(why)?.[1];
  const q = question(a, `${limit ? `It is over your ${limit} limit.` : ""}${/was for something else/.test(why) ? `\n${cap(because(why.replace(/^.*?decides\. /, "")))}.` : ""}`.trim());
  if (a.state !== "open") return <button className="act" onClick={() => openStep(a.run_id, a.step, "chose")}><Icon name="ask" /><span><b>{a.state === "expired" && tooLate(snap.events, a.id) ? "Your answer came too late" : whoSaid(DONE[a.state], a)}</b>{a.state === "expired" ? (q.big ? `, so ${q.big} was not paid` : "") : q.big ? ` to ${q.big}` : a.answer ? `: “${a.answer}”` : ""}</span><span className="ref">step {a.step}</span></button>;
  if (recorded) return <article className="ask"><b>{q.lead} {q.big}</b><p>{q.text}</p><small>No answer in this recording.</small></article>;
  // The clock of the lab can jump, so a question can run out while you read it.
  const gone = !!a.expires_at && snap.session!.clock.now > a.expires_at, before = run?.approvals.findLast((x) => x.state === "expired" && x.args_hash === a.args_hash);
  const decide = (d: Parameters<typeof api.decide>[1]) => () => void act("Your answer", () => api.decide(a.id, d, a.args_hash, d === "answer" ? answer.trim() : undefined).catch((e: Error) => { throw /already expired/.test(e.message) ? new Error("This question ran out. If it is still needed, it asks you again.") : e; }));
  const button = (d: Parameters<typeof api.decide>[1], name: string, main = false) => <button className={main ? "btn pri" : "btn line"} disabled={atSim !== null || (d === "answer" && !answer.trim())} onClick={decide(d)}>{name}</button>;
  return (
    <article className="ask" data-tip="ask" aria-label="It asks you">
      <p>{q.lead}</p>{q.big && <div className="big">{q.big}</div>}<p className={q.big ? "" : "strong"}>{q.text}</p>
      {gone ? <p className="late">This question ran out on {when(a.expires_at!)}. If you answer now, nothing is done, and it asks you again.</p> : <>{before && <p className="late">{tooLate(snap.events, before.id) ? "Your last answer came too late, so I ask again." : "The last question ran out, so I ask again."}</p>}{a.expires_at && <p>Your answer counts until {when(a.expires_at)}.</p>}</>}
      {a.kind === "question" && !SHELF.test(a.shown_text) && <input aria-label="Your answer" placeholder="Your answer" value={answer} onChange={(e) => setAnswer(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && answer.trim()) decide("answer")(); }} />}
      <div className="row">{a.kind === "action" ? <>{button("approve", "Approve", true)}{button("deny", "Refuse")}</> : a.kind === "outcome" ? <>{button("landed", "It arrived", true)}{button("not_landed", "It did not")}</> : SHELF.test(a.shown_text) ? <><button className="btn pri" disabled={atSim !== null} onClick={() => void act("Your answer", () => api.decide(a.id, "answer", a.args_hash, "Send it again."))}>Send it again</button><button className="btn line" disabled={atSim !== null} onClick={() => void act("Dropping the job", () => api.control(a.run_id, "cancel"))}>Drop the job</button></> : <>{HOW.test(a.shown_text) && !answer && <button className="btn pri" onClick={() => void act("Your answer", () => api.decide(a.id, "answer", a.args_hash, "Accept. Leave it as it is."))}>Take it as it is</button>}{button("answer", "Send", !HOW.test(a.shown_text))}{!answer && !HOW.test(a.shown_text) && <button className="btn line" onClick={() => void act("Your answer", () => api.decide(a.id, "answer", a.args_hash, "No. Leave it as it is."))}>No, leave it</button>}</>}</div>
      {a.kind !== "question" && <details><summary>Details</summary>{a.kind === "action" && <p>Your yes counts once, for exactly this.</p>}<dl className="kv">{Object.entries((a.args ?? {}) as Record<string, unknown>).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{String(v)}{k === "amount" && " pence"}</dd></div>)}<div><dt>fingerprint</dt><dd>{a.args_hash.slice(0, 16)}</dd></div></dl></details>}
    </article>
  );
}
