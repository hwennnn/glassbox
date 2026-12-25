import { Fragment, useState, type ReactNode } from "react";
import type { Op, RunDetail, StepDetail } from "../api/types.ts";
import { priceOf, useAllDetails } from "../lib/details.ts";
import { cost, num, plural } from "../lib/format.ts";
import { dueIn, list as listed } from "../lib/facts.ts";
import { digestsOf, planOf, shelfOf } from "../lib/own.ts";
import { useBlob } from "../lib/hooks.ts";
import { sum } from "../lib/layers.ts";
import { Chevron, Empty } from "./bits.tsx";
import { useLab } from "./context.ts";

// What three lessons are about, drawn once: the shelf of skills, the helpers of a lead, the plan of a long job.
// Everything here is read from the steps, the events and the shop itself. Nothing is said that no run did.
export const OWN: Record<number, string> = { 17: "Shelf", 18: "Helpers", 19: "Plan" };
type All = { runs: RunDetail[]; steps: Map<string, StepDetail>; names: string[]; calls: Call[] };
type Call = Op & { run: string; step: number };

export function Own({ names }: { names: string[] }) {
  const { snap, lesson } = useLab();
  const runs = snap.session!.runs.flatMap((r) => snap.runs[r.id] ?? []), steps = useAllDetails(runs);
  const calls = runs.flatMap((r) => r.steps.flatMap((s) => (steps.get(`${r.run.id}/${s.step}`)?.ops ?? []).map((o) => ({ ...o, run: r.run.id, step: s.step }))));
  if (!steps.size) return <Empty title={runs.some((r) => r.steps.length) ? "Reading the steps…" : "Nothing has run yet."} busy={runs.some((r) => r.steps.length)}>Press Play first.</Empty>;
  const all = { runs, steps, names, calls };
  return <div className="own">{lesson!.n === 17 ? <Shelf {...all} /> : lesson!.n === 18 ? <Helpers {...all} /> : <Plan {...all} />}</div>;
}
const args = (o: Op) => (o.args ?? {}) as Record<string, string>;
const Head = ({ of }: { of: string[] }) => <thead><tr>{of.map((x) => <th key={x} scope="col">{x}</th>)}</tr></thead>;
function To({ run, step, part = "happened", children }: { run: string; step: number; part?: "saw" | "happened"; children: ReactNode }) {
  const { openStep } = useLab();
  return <button className="link" onClick={() => openStep(run, step, part)}>{children}</button>;
}

// Lesson 17. What the bot saw of its skills, what it opened, and what both cost.
function Shelf({ runs, steps, names, calls }: All) {
  const { snap } = useLab();
  const seen = [...steps.values()].flatMap((d) => d.context?.blocks.filter((b) => b.layer === "home" && /skills/i.test(b.title)) ?? []), last = seen.at(-1);
  const text = useBlob(last?.text_ref ?? null).data, shelf = text ? shelfOf(text) : [], full = /in full/.test(last?.title ?? "");
  const read = calls.filter((c) => c.tool === "skill_read"), wrote = calls.filter((c) => c.tool === "skill_write"), opened = new Set(read.map((c) => args(c).name));
  const test = snap.events.find((e) => e.type === "skill.tested"), good = /^(\d+) of \1 /.test(test?.summary ?? "");
  const textOf = (c: Call) => steps.get(`${c.run}/${c.step + 1}`)?.context?.blocks.find((b) => b.title === `Step ${c.step}: skill_read`)?.tokens;
  return (
    <>
      <section><h3>{plural(shelf.length, "skill")}, {full ? "all of them in full in every prompt" : "one line each in every prompt"}</h3>
        <p><b>{num(last?.tokens ?? 0)} tokens</b> in each of {plural(seen.length, "call")}, {cost(seen.reduce((a, b) => a + priceOf(b.tokens, b.cache), 0))} so far. {full ? "The one that matters stands in the middle." : "The text of a skill comes only when the bot asks for it."}</p>
        {test && <p className={good ? "soft" : "note bad"}>{good ? `Tested before the first request: ${test.summary.replace(/\. *$/, "")}.` : `Tested before the first request, and it was already wrong: ${test.summary}.`}</p>}</section>
      <section><h3>What was asked, and what it opened</h3>
        <table className="grid"><Head of={["Request", "Opened", "Its text", "Then"]} />
          <tbody>{runs.map((r, i) => {
            const mine = calls.filter((c) => c.run === r.run.id), got = mine.filter((c) => c.tool === "skill_read"), set = mine.findLast((c) => c.tool === "order_set");
            return <tr key={r.run.id} className="still"><td className="wide">{r.run.goal.split(/(?<=[.:]) /)[0]}<small> {names[i] ?? ""}</small></td>
              <td>{got.length ? got.map((c) => <To key={c.op_id} run={c.run} step={c.step}>{args(c).name}</To>) : <span className="soft">{r.steps.length ? (full ? "nothing, all are there" : "none, no line fits") : "not yet"}</span>}</td>
              <td className="num">{got.map((c) => { const t = textOf(c); return t ? `${num(t)} tokens` : ""; }).join(", ")}</td>
              <td>{set && <To run={set.run} step={set.step}>{args(set).order_id} is “{args(set).status}”</To>}</td></tr>;
          })}</tbody></table></section>
      {wrote.length > 0 && <section><h3>New skills, written by the bot</h3>
        <table className="grid"><Head of={["Its line", "Verdict"]} />
          <tbody>{wrote.map((c) => { const no = /^NOT TAKEN: (.*?) Write it better/.exec(c.result_text ?? "")?.[1], judged = snap.events.some((e) => e.type === "skill.judged" && e.run_id === c.run && e.step === c.step); return <tr key={c.op_id} className="still"><td className="wide"><b>{args(c).name}</b><small> {args(c).line}</small></td><td><To run={c.run} step={c.step}>{no ? "Refused" : judged ? "Taken" : "Taken, and nobody judged it"}</To>{no && <small> {no}</small>}</td></tr>; })}</tbody></table></section>}
      <section><h3>The shelf</h3>
        <table className="grid"><Head of={["Skill", "When to use it"]} />
          <tbody>{[...shelf].sort((a, b) => Number(opened.has(b.name)) - Number(opened.has(a.name))).map((s) => <tr key={s.name} className="still" aria-selected={opened.has(s.name) || undefined}><td>{s.name}{opened.has(s.name) && <small> opened</small>}</td><td className="wide">{s.line}</td></tr>)}</tbody></table></section>
    </>
  );
}

// Lesson 18. Each helper has a small head of its own. The lead sees only what comes back.
function Helpers({ runs, steps, names, calls }: All) {
  const { snap } = useLab(), [open, setOpen] = useState("");
  const headOf = (r: RunDetail) => { const c = r.steps.flatMap((s) => steps.get(`${r.run.id}/${s.step}`)?.context ?? []); return { used: Math.max(0, ...c.map((x) => sum(x.blocks))), room: c[0]?.window ?? 6000 }; };
  const lead = runs[0]!, others = runs.slice(1), alone = !others.length;
  const note = [...steps.values()].flatMap((d) => (d.run_id === lead.run.id ? (d.context?.blocks.filter((b) => /: helpers$/.test(b.title)) ?? []) : []))[0];
  const told = useBlob(note?.text_ref ?? null).data, rows = digestsOf(others.map((r) => ({ id: r.run.id, goal: r.run.goal, state: r.run.state, lines: (calls.find((c) => c.run === r.run.id && c.tool === "digest")?.args as { lines?: string[] } | undefined)?.lines ?? null })), told);
  const list = snap.world?.orders.find((o) => /D-\d+/.test(String(o.status))), price = snap.events.findLast((e) => e.type === "heads.counted")?.summary, room = Math.max(...runs.map((r) => headOf(r).room));
  const Bar = ({ r }: { r: RunDetail }) => { const h = headOf(r); return <span className="mini" title={`${num(h.used)} of ${num(h.room)} tokens`}><i><u style={{ width: `${(h.used / room) * 100}%` }} /></i>{num(h.used)}</span>; };
  const killed = (id: string) => snap.events.some((e) => e.run_id === id && e.type === "fault.kill"), lastOf = (id: string) => runs.find((r) => r.run.id === id)!.steps.at(-1)?.step ?? 1;
  const docs = snap.world?.documents.length ?? 0, squeezed = lead.steps.filter((s) => s.badges.includes("compacted")).length, gone = rows.filter((x) => x.lost);
  // What is missing on the list, or wrong on it, and where it went astray. Every reason is something a run did or did not do.
  const due = dueIn({ events: snap.events, runs, world: snap.world }), has: string[] = list ? (String(list.status).match(/D-\d+/g) ?? []) : [], right = due.filter((x) => has.includes(x));
  const why = (id: string) => rows.flatMap((x, i) => {
    if (!x.slice.includes(id)) return [];
    const read = calls.some((c) => c.run === x.id && c.tool === "doc_read" && args(c).document_id === id), line = x.lines.find((l) => l.contract === id), who = names[i + 1] ?? "a helper";
    return [line?.no ? `the line of ${who} was refused, ${line.no}` : line ? `${who} ${read ? "opened it, and" : "never opened it, and still"} sent a line for it` : `${who} ${read ? "opened it, and sent no line for it" : "never opened it"}`];
  });
  const wrong = list && due.length ? [...due.filter((x) => !has.includes(x)).map((id) => ({ id, what: "is missing" })), ...has.filter((x) => !due.includes(x)).map((id) => ({ id, what: "does not belong there" }))] : [];
  return (
    <>
      <section><h3>{alone ? "One head" : `One lead, ${rows.some((x) => x.again) ? "" : "and "}${plural(new Set(rows.map((x) => x.slice.join())).size, "helper")}${rows.some((x) => x.again) ? `, and ${plural(rows.filter((x) => x.again).length, "second try", "second tries")}` : ""}`}</h3>
        <p>{alone ? `It read everything itself.${squeezed ? ` Its memory was full ${squeezed === 1 ? "once" : `${squeezed} times`}, and then a summary took the place of the contracts.` : " All of it stayed in its memory."}` : `Nobody has to hold all ${docs}. Each helper reads a few, and sends back one line for each.`}</p></section>
      <section><table className="grid"><Head of={alone ? ["Who", "Contracts", "Fullest prompt", "Ended"] : ["Who", "Contracts", "Fullest prompt", "Sent back", "Ended"]} />
        <tbody>
          <tr className="still"><td><b>{alone ? "One head" : "Lead"}</b></td><td>{alone ? `all ${docs}` : <span className="soft">opened {plural(new Set(calls.filter((c) => c.run === lead.run.id && c.tool === "doc_read").map((c) => args(c).document_id)).size, "contract")} itself</span>}</td><td><Bar r={lead} /></td>{!alone && <td>{note ? <To run={lead.run.id} step={2} part="saw">what it was told</To> : <span className="soft">asleep</span>}</td>}<td>{ENDED[lead.run.state] ?? "at work"}</td></tr>
          {rows.map((x, i) => {
            const r = others[i]!, shown = open === x.id;
            return (
              <Fragment key={x.id}>
                <tr className="still"><td className="who">{names[i + 1]}</td><td>{x.slice[0]} to {x.slice.at(-1)}{x.again && <small> second try, more money</small>}</td><td><Bar r={r} /></td>
                  <td>{x.lines.length ? <button className="fold" aria-expanded={shown} onClick={() => setOpen(shown ? "" : x.id)}><span className="turn"><Chevron /></span><span>{plural(x.lines.length, "line")}{x.lines.some((l) => l.no) && <span className="bad">, {x.lines.filter((l) => l.no).length} refused</span>}</span></button> : <span className={x.lost ? "bad" : "soft"}>nothing</span>}</td>
                  <td><To run={x.id} step={lastOf(x.id)}>{r.run.state === "failed" ? "ran out of money" : (ENDED[r.run.state] ?? "at work")}</To>{killed(x.id) && <small> killed once, and went on</small>}</td></tr>
                {shown && x.lines.map((l) => <tr key={l.text} className="still inside"><td colSpan={3} className="wide">{l.contract}: “{l.words}”<small> in {l.document}</small></td><td colSpan={2} className={l.no ? "bad" : "soft"}>{l.no ? `refused: ${l.no}` : told === null ? "sent" : x.checked ? "its words are in the document" : "believed, nobody looked"}</td></tr>)}
              </Fragment>
            );
          })}
        </tbody></table></section>
      {gone.length > 0 && note && <p className="note bad">Nobody read {gone.map((x) => `${x.slice[0]} to ${x.slice.at(-1)}`).join(", ")}, and the lead was not told.</p>}
      <section><h3>What it came to</h3>{list ? <p><b>The list says:</b> {String(list.status)}</p> : <p className="soft">Nothing is on the list yet.</p>}
        {list && due.length > 0 && <p className={wrong.length ? "bad" : ""}><b>{right.length} of {due.length} were found{wrong.length ? "." : ", and nothing else is on the list."}</b></p>}
        {wrong.length > 0 && <ul>{wrong.map((x) => <li key={x.id}><b>{x.id}</b> {x.what}{why(x.id).length > 0 && `: ${listed(why(x.id))}`}.</li>)}</ul>}{price && <p className="soft">{price}. The prices are made up.</p>}</section>
    </>
  );
}
const ENDED: Record<string, string> = { done: "done", failed: "gave up", cancelled: "stopped", parked: "asleep", needs_you: "waits for you" };

// Lesson 19. The orders are read from the shop, the mails from its outbox: both know who did it.
function Plan({ runs, steps, names, calls }: All) {
  const { snap } = useLab();
  const name = (id: string | null) => names[runs.findIndex((r) => r.run.id === id)] ?? "somebody", contract = (calls.find((c) => c.tool === "plan_write")?.args as { contract?: string[] } | undefined)?.contract;
  const verdicts = calls.filter((c) => c.tool === "verdict"), plan = planOf(snap.world?.orders ?? [], snap.world?.mail ?? [], verdicts.map((c) => ({ run: c.run, step: c.step, lines: (c.args as { lines: string[] }).lines })));
  const mails = plan.reduce((a, x) => a + x.mails.length, 0), moved = plan.filter((x) => x.moved).length, end = snap.events.findLast((e) => e.type === "job.done");
  return (
    <>
      <section><h3>{plural(plan.length, "order")} to move: {moved} moved, {plural(mails, "mail")} sent</h3>
        {contract ? <><p><b>Done means,</b> written down before the work:</p><ul>{contract.map((c) => <li key={c}>{c}</li>)}</ul></> : <p className="soft">Nobody wrote down what done means.</p>}
        {end && moved < plan.length && <p className="note bad">The job says that it is done. Nobody looked.</p>}{mails > plan.length && <p className="note bad">{plural(plan.length, "mail")} would have been enough.</p>}</section>
      <section><table className="grid"><Head of={["Order", "Supplier was told", "Moved", ...(verdicts.length ? ["The checker found"] : [])]} />
        <tbody>{plan.map((x) => <tr key={x.id} className="still"><td className="wide">{x.id}<small> {x.title}</small></td>
          <td className={x.mails.length > 1 ? "bad" : ""}>{x.mails.length ? <>{x.mails.length > 1 && `${x.mails.length} times: `}{x.mails.map((m, i) => <Fragment key={i}>{i > 0 && ", "}{m.run && m.step ? <To run={m.run} step={m.step}>{name(m.run)}</To> : "?"}</Fragment>)}</> : <span className="soft">not yet</span>}</td>
          <td>{x.moved ? (x.run && x.step ? <To run={x.run} step={x.step}>by {name(x.run)}</To> : "yes") : <span className={end ? "bad" : "soft"}>no</span>}</td>
          {verdicts.length > 0 && <td>{x.found.map((f, i) => <Fragment key={i}>{i > 0 && ", then "}<To run={f.run} step={f.step}>{f.ok ? "right" : <span className="bad">not moved</span>}</To></Fragment>)}</td>}</tr>)}</tbody></table></section>
      <section><h3>What each one was given, and left behind</h3>
        <table className="grid"><Head of={["Who", "Was given", "Left behind"]} />
          <tbody>{runs.map((r, i) => {
            const first = steps.get(`${r.run.id}/1`), given = first?.context?.blocks.filter((b) => b.layer === "home") ?? [], word = given.find((b) => /note|old chat/i.test(b.title));
            const left = calls.find((c) => c.run === r.run.id && c.tool === "note_write"), judged = calls.find((c) => c.run === r.run.id && c.tool === "verdict");
            return <tr key={r.run.id} className="still"><td>{names[i] || "Shift 1"}</td><td className="wide">{first ? <To run={r.run.id} step={1} part="saw">{given.length ? given.map((b, j) => (j ? b.title.charAt(0).toLowerCase() + b.title.slice(1) : b.title)).join(", ") : "Only the task"}</To> : <span className="soft">nothing yet</span>}{word && <Words sha={word.text_ref} />}</td>
              <td>{left ? <Note text={args(left).note!} /> : judged ? <span className={/FAIL/.test(judged.result_text ?? "") ? "bad" : ""}>{/(\d+ of \d+) hold/.exec(judged.result_text ?? "")?.[1]} are right</span> : contract && r.run.agent === "planner" ? "the contract and the plan" : <span className="soft">nothing</span>}</td></tr>;
          })}</tbody></table></section>
    </>
  );
}
const Note = ({ text }: { text: string }) => <span className="told">{text.split("\n").map((l) => <span key={l}>{l}</span>)}</span>;
const Words = ({ sha }: { sha: string }) => { const t = useBlob(sha).data; return t ? <Note text={t.split("\n").slice(1).join("\n")} /> : null; };
