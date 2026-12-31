import { whoGot } from "../lib/facts.ts";
import { useMemo } from "react";
import { api } from "../api/client.ts";
import type { Approval, Op, StepDetail } from "../api/types.ts";
import { hour, num, plural } from "../lib/format.ts";
import { useLoad } from "../lib/hooks.ts";
import { sum } from "../lib/layers.ts";
import { spansIn } from "../lib/trace.ts";
import { plainKey, whoSaid, type Part } from "../lib/story.ts";
import { callOf, named, tell, who } from "../lib/words.ts";
import { Empty, Failed } from "./bits.tsx";
import { useLab } from "./context.ts";
import { Chose, reasons } from "./Chose.tsx";
import { Happened, timesDone } from "./Happened.tsx";
import { Saved, savedRows } from "./Saved.tsx";
import { Saw } from "./Saw.tsx";

export function useStep(run: string | null, step: number) {
  const { snap, details, recorded } = useLab();
  // Read again when an event of this step arrives, and not for every event of the session.
  const version = run ? snap.runs[run]?.steps.find((s) => s.step === step)?.last_seq : 0;
  const read = useLoad(!recorded && run && step > 0 ? `${run}/${step}` : null, version, () => api.step(run!, step));
  return recorded ? { ...read, data: details.get(step) ?? null } : read;
}
const PARTS: [Part, string][] = [["saw", "Saw"], ["chose", "Chose"], ["happened", "Did"], ["saved", "Saved"]];

// A step is a story in four parts, always in the same order.
export function Step({ runId, step }: { runId: string; step: number }) {
  const { snap, route, go, run, rows, openStep, view, recorded } = useLab();
  const q = useStep(runId, step), d = q.data;
  const row = rows.find((r) => r.steps.some((s) => s.step === step));
  const steps = run!.steps, i = steps.findIndex((s) => s.step === step);
  const part = (PARTS.some(([p]) => p === route.part) ? route.part : "saw") as Part;
  const calls = useMemo(() => d?.ops.map(callOf) ?? [], [d]);
  const did = row?.did[0] ?? (d && tell(calls, d.title));
  if (!d) return <section className="d" aria-label={`Step ${step}`}>{q.error ? <Failed what="This step" error={q.error} retry={q.reload} /> : <Empty title="Reading the step…" busy />}</section>;
  const asked = run!.approvals.filter((a) => a.step === step).at(-1)?.state;
  const main = mainOp(d), none = broke(d) ? "no call was made" : "nothing yet";
  const over = d.ops.some((o) => timesDone(snap.world, o.op_id) > 1), squeezed = d.phases.some((p) => p.name === "compact" && /->/.test(p.summary));
  // The step in four answers: what it knew, what it chose, what the code allowed, what was saved.
  const under: Record<Part, string> = { saw: d.context ? `${num(sum(d.context.blocks))} tokens${squeezed ? ", the oldest steps as a summary" : ""}` : none, chose: d.ops.length ? reasons(d).say.replace(/^It chose /, "").replace(/\.$/, "") : d.call ? "to do nothing" : none, happened: [allowed(d), over ? "it happened twice" : whoSaid(outcome(d, asked), run!.approvals.find((a) => a.by))].filter(Boolean).join(", "), saved: plural(savedRows(d).length, "change") };
  return (
    <section className="d" aria-label={`Step ${step}`}>
      <div className="d-top"><h2>{whoGot(did!.text, snap.world, runId, step)}{did!.kind === "pay" && did!.small && `, ${did!.small}`}</h2>
        <span className="hop">{view === "explore" && <button className="btn line" onClick={() => go({ view: "trace", left: undefined })}>Open the trace</button>}<button className="btn icon" aria-label="Step before" disabled={i <= 0} onClick={() => openStep(runId, steps[i - 1]!.step, part)}>↑</button><button className="btn icon" aria-label="Step after" disabled={i < 0 || i >= steps.length - 1} onClick={() => openStep(runId, steps[i + 1]!.step, part)}>↓</button><button className="btn icon" aria-label="Close the step" onClick={() => go({ step: undefined })}>✕</button></span></div>
      <p className="sub">Step {step}, {hour(d.at_sim)}. {gloss(d, main)}</p>
      <Hands step={step} />
      <div className="four" role="tablist" aria-label="Parts of the step" aria-orientation="vertical" onKeyDown={(e) => {
        // Arrows move between the four answers while the focus is here. Elsewhere they move between steps.
        const by = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key]; if (!by) return;
        e.preventDefault(); e.nativeEvent.stopImmediatePropagation(); e.stopPropagation();
        const next = PARTS[(PARTS.findIndex(([p]) => p === part) + by + PARTS.length) % PARTS.length]![0];
        go({ part: next }, true); document.getElementById(`part-${next}`)?.focus();
      }}>
        {PARTS.map(([id, name]) => <button key={id} role="tab" tabIndex={part === id ? 0 : -1} id={`part-${id}`} data-tip={`part-${id}`} aria-selected={part === id} aria-controls="part" onClick={() => go({ part: id }, true)}><b>{name}</b> <span className={id === "happened" && /failed|twice|a rule said no|nobody|no money|did not/.test(under[id]) ? "bad" : ""}>{under[id]}</span></button>)}
      </div>
      <div id="part" role="tabpanel" aria-labelledby={`part-${part}`}>
        {part === "saw" ? <Saw d={d} /> : part === "chose" ? <Chose d={d} /> : part === "happened" ? <Happened d={d} /> : <Saved d={d} />}
      </div>
      {!recorded && d.call && <p className="learn"><button className="link" onClick={() => go({ view: "playground", run: d.run_id, step: String(d.step), left: undefined, cmp: undefined })}>Try this step with another prompt</button></p>}
      <Learn d={d} />
    </section>
  );
}
// One step, more than one worker. The title above says how the step ended, so here is who did which part.
function Hands({ step }: { step: number }) {
  const { items, route } = useLab();
  const parts = spansIn(items).filter((s) => s.step.step === step);
  if (parts.length < 2) return null;
  const here = parts.findIndex((p) => p.by && route.left?.endsWith(`/${p.by}`));
  return <ol className="hands-in" aria-label="Who did which part">{parts.map((p, i) => <li key={p.key} aria-current={i === here ? "true" : undefined}><b>Worker {p.worker}</b><span>{p.text}{i < parts.length - 1 && !p.back ? <small> and did not get to the end</small> : i === parts.length - 1 ? <small> and saved the step</small> : null}</span><small>{hour(p.from)}</small></li>)}</ol>;
}
const RANK = ["bank_pay", "ask_owner", "start_worker", "helpers_start", "skill_write", "verdict", "digest", "plan_write", "mail_send", "text_send", "say", "order_set", "wait"];
export const mainOp = (d: StepDetail): Op | undefined => [...d.ops].sort((a, b) => (RANK.indexOf(a.tool) + 99) % 99 - (RANK.indexOf(b.tool) + 99) % 99)[0];
// What the rules of the code said, before anything went out.
function allowed(d: StepDetail): string {
  const said = reasons(d).rules.map((r) => r.verdict);
  return said.includes("deny") ? "a rule said no" : said.includes("ask") ? "a rule asked for you" : said.length ? "the rules allowed it" : "";
}
// Stopped by its budget before the call went out. The step has a number, and nothing else.
export const broke = (d: StepDetail) => !d.call && /^Not enough money/.test(d.title);
function outcome(d: StepDetail, asked?: Approval["state"]): string {
  if (broke(d)) return "no money left";
  const calls = d.ops.map(callOf), has = (s: string) => calls.some((c) => c.state === s);
  const crash = d.phases.some((p) => /took over/.test(p.summary));
  if (d.phases.some((p) => p.name === "check" && p.status === "fail")) return "a check failed";
  return has("held") ? (asked === "expired" ? "your answer did not come in time" : asked === "denied" ? "you said no" : asked === "approved" || asked === "used" ? "you said yes" : "held for your yes") : has("denied") ? "so it was not done" : has("unknown") ? "nobody knows yet" : crash ? "a new worker finished it" : has("failed") ? "it did not work" : has("open") ? "under way" : calls.length ? "done" : "nothing yet";
}
// One sentence under the title. Usually the model's own words; when the rules stepped in, what they did.
function gloss(d: StepDetail, o?: Op) {
  const a = (o?.args ?? {}) as Record<string, string>, c = o && callOf(o);
  if (!d.call) return broke(d) ? "The engine stopped it before it could call the model." : "It is still at work on this step.";
  if (c?.state === "held") return `The agent wanted to pay ${a.payee}. The rules stopped it.`;
  if (c?.state === "denied") return o!.tool === "mail_send" ? `The agent wanted to write to ${who(a.to ?? "")}. The rules stopped it.` : `The agent wanted to pay ${a.payee} on account ${a.iban}. The rules stopped it.`;
  if (o?.tool === "say" && a.text) return <>It said: “{plainKey(a.text)}”</>;
  return <>It said: “{named(d.title).replace(/\.$/, "")}.”</>;
}
// What stands behind the unusual part of a step. Every step also has "step" and "context", so those are the fallback.
const ABOUT: Record<string, string> = {
  compaction: "Read what may be forgotten, and what may not", approval: "Read what a yes covers", crash: "Read what the next worker knows", replayed: "Read what the next worker knows", unknown: "Read what to do when nobody knows", reconcile: "Read what to do when nobody knows",
  lease: "Read how two workers are kept apart", permission: "Read why a rule must stand outside the model", stuck: "Read how going in circles is noticed", breaker: "Read how going in circles is noticed", budget: "Read how money is set aside", evaluator: "Read why its own word is not enough", retry: "Read why its own word is not enough",
  park: "Read how it sleeps and wakes", volume: "Read what the disk is for", dispatch: "Read how work is given away", item: "Read how work is given away", trust: "Read how memory is kept honest", send: "Read how a bot with a home works", mailbox: "Read how it can be busy and answer", skill: "Read how one skill of forty is found", helper: "Read what helpers cost, and whom to believe", digest: "Read what helpers cost, and whom to believe", contract: "Read what must be on the table", "recovery-note": "Read what must be on the table", checker: "Read what must be on the table", cache: "Read what the cache costs and saves",
};
function Learn({ d }: { d: StepDetail }) {
  const { go, lesson } = useLab();
  // The page of the open lesson first; the step may touch ideas of other lessons too.
  const c = d.concepts.find((x) => ABOUT[x.id]) ?? d.concepts.find((x) => x.doc === lesson?.page) ?? d.concepts[0];
  const own = lesson && d.concepts.some((x) => x.doc === lesson.page) && !(c && ABOUT[c.id] && c.doc !== lesson.page) ? lesson.page : null;
  const page = own ?? c?.doc ?? lesson?.page;
  return page ? <p className="learn"><button className="link" onClick={() => go({ doc: page, page: undefined, q: undefined })}>{c ? (ABOUT[c.id] ?? "Read how one step works") : "Read the page of this lesson"}</button></p> : null;
}
