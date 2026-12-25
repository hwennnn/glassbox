import { useState } from "react";
import { api } from "../api/client.ts";
import type { StepDetail } from "../api/types.ts";
import { cost, dayTime, num, plural, show, span } from "../lib/format.ts";
import { useLoad } from "../lib/hooks.ts";
import { BlobText, Empty, Failed, Id } from "./bits.tsx";
import { ContextTab } from "./ContextTab.tsx";
import { useLab } from "./context.ts";
import { Args } from "./WorldSide.tsx";

const TABS: [string, string][] = [["phases", "What happened"], ["context", "Context"], ["why", "Why"], ["actions", "Actions"], ["saved", "Saved"], ["learn", "Learn"]];

export function useStep(run: string | null, step: number) {
  const { snap } = useLab();
  // Read again when an event of this step arrives, and not for every event of the session.
  const version = run ? snap.runs[run]?.steps.find((s) => s.step === step)?.last_seq : 0;
  return useLoad(run && step > 0 ? `${run}/${step}` : null, version, () => api.step(run!, step));
}

export function StepView({ runId, step }: { runId: string; step: number }) {
  const { route, go, openStep, run, setAt } = useLab();
  const d = useStep(runId, step);
  const tab = route.tab ?? "phases";
  const steps = run!.steps;
  const i = steps.findIndex((s) => s.step === step);
  const s = d.data;
  return (
    <section className="detail" aria-label={`Step ${step}`}>
      <header>
        <h2><span className="mono dim">{step}</span> {s?.title ?? steps[i]?.title ?? ""}</h2>
        <span className="grow" />
        <button className="quiet" disabled={i <= 0} onClick={() => openStep(runId, steps[i - 1]!.step)} aria-label="Previous step">↑ <kbd>k</kbd></button>
        <button className="quiet" disabled={i < 0 || i >= steps.length - 1} onClick={() => openStep(runId, steps[i + 1]!.step)} aria-label="Next step">↓ <kbd>j</kbd></button>
        <button className="quiet" onClick={() => go({ step: undefined })}>Close <kbd>Esc</kbd></button>
      </header>
      {s && <p className="meta">{dayTime(s.at_sim)}. {s.call ? `${s.call.mode === "sim" ? "Simulated reply" : "Live reply"} from ${s.call.model}, cost ${cost(s.call.cost)}.` : "No model call yet."} Config {s.config_version}. {steps[i] && <button className="textb" onClick={() => setAt(steps[i]!.last_seq)}>Show the world as it was after this step</button>}</p>}
      <div className="tabs" role="tablist" aria-label="Parts of the step">
        {TABS.map(([id, name]) => <button key={id} role="tab" id={`tab-${id}`} aria-selected={tab === id} aria-controls="part" onClick={() => go({ tab: id }, true)}>{name}{s && count(id, s)}</button>)}
      </div>
      <div className="part" id="part" role="tabpanel" aria-labelledby={`tab-${tab}`} tabIndex={0}>
        {d.error && !s ? <Failed what="The step" error={d.error} retry={d.reload} /> : !s ? <Empty title="Reading the step…" busy />
          : tab === "context" ? <ContextTab d={s} /> : tab === "why" ? <Why d={s} /> : tab === "actions" ? <Actions d={s} /> : tab === "saved" ? <Saved d={s} /> : tab === "learn" ? <Learn d={s} /> : <Phases d={s} />}
      </div>
    </section>
  );
}
function count(id: string, s: StepDetail) {
  const n = { context: s.context?.blocks.length, actions: s.ops.length, saved: s.saved.length }[id];
  return n === undefined ? null : <span className="count">{n}</span>;
}

const SAY: Record<string, string> = {
  claim: "take the run", deliver: "bring mail and wake reason", recall: "look in memory", assemble: "choose the blocks", compact: "sum up old turns", fit: "stay inside the window", send: "call the model", decide: "read its answer",
  gate: "check policy and approval", intent: "write down the plan to act", perform: "act on the world", result: "write down the answer", checkpoint: "save the step", check: "is it going well", reconcile: "find out what happened",
};
const MARK = { ok: "✓", fail: "✕", skipped: "–", unknown: "?" };
function Phases({ d }: { d: StepDetail }) {
  const total = d.phases.reduce((a, p) => a + p.ms_sim, 0);
  return (
    <>
      <table className="phase-table"><caption className="sr">Phases of the step in order</caption>
        <thead><tr><th>Phase</th><th>Result</th><th>What happened</th><th className="r">Sim time</th></tr></thead>
        <tbody>{d.phases.map((p, i) => (
          <tr key={i} className={p.status}><td><b>{p.name}</b> <span className="dim">{SAY[p.name]}</span></td><td><span className="st">{MARK[p.status]} {p.status}</span></td><td>{p.summary}</td><td className="r mono">{p.ms_sim >= 1000 ? span(p.ms_sim / 1000) : `${p.ms_sim} ms`}</td></tr>
        ))}</tbody>
        <tfoot><tr><td colSpan={3}>{plural(d.phases.length, "phase")}</td><td className="r mono">{(total / 1000).toFixed(2)} s</td></tr></tfoot>
      </table>
      {d.call && <><h3>What the model answered</h3><p className="dim">{d.call.mode === "sim" ? "A simulated reply. The simulator saw only the prompt in Context." : "A live reply."} {num(d.call.tokens.output)} tokens.</p><BlobText sha={d.call.reply_ref} /></>}
    </>
  );
}

function Why({ d }: { d: StepDetail }) {
  const { go } = useLab();
  const block = (no: number) => { sessionStorage.setItem("block", String(no)); go({ tab: "context" }, true); };
  const { rules_matched: rules, policy, alternatives } = d.why;
  return (
    <>
      <p className="dim">Inputs, rules and evidence. This is not a story the model tells about itself.</p>
      <h3>Rules that matched</h3>
      {!rules.length && <p className="none">No rule in the prompt matched this answer.</p>}
      <ul className="plain">{rules.map((r) => { const b = d.context?.blocks.find((x) => x.no === r.from_block); return <li key={r.id}><Id>{r.id}</Id> {r.text} {b && <button className="textb" onClick={() => block(b.no)}>in block {b.no}, {b.title}</button>}</li>; })}</ul>
      <h3>Policy, checked in code</h3>
      {!policy.length && <p className="none">No action, so nothing to check.</p>}
      <ul className="plain">{policy.map((p, i) => <li key={i}><span className={`tag ${p.verdict === "deny" ? "bad" : p.verdict === "ask" ? "warn" : ""}`}>{p.verdict}</span> <Id>{p.rule}</Id> {p.because}</li>)}</ul>
      <h3>Other actions it could have taken</h3>
      {!alternatives.length && <p className="none">None were recorded.</p>}
      <ul className="plain">{alternatives.map((a, i) => <li key={i}><b>{a.action}</b> <span className="dim">not taken:</span> {a.rejected_because}</li>)}</ul>
    </>
  );
}

const PHASE_SAY: Record<string, string> = { intent: "Written down, not sent yet", result: "Done, and the answer is saved", failed: "It failed, and the failure is saved", unknown: "Sent, and nobody knows if it happened", reconciled: "Was unknown, then settled by asking the service" };
function Actions({ d }: { d: StepDetail }) {
  if (!d.ops.length) return <Empty title="This step asked for no action." />;
  return <>{d.ops.map((o) => (
    <article key={o.op_id} className="op">
      <header><b className="mono">{o.tool}</b> <span className={`tag ${o.phase === "unknown" ? "warn" : o.phase === "failed" ? "bad" : ""}`}>{o.phase}</span> <span className="tag">{o.replayed ? "read from the journal" : "performed"}</span></header>
      <p className="dim">{PHASE_SAY[o.phase] ?? o.phase}. Operation <Id>{o.op_id}</Id></p>
      <h4>Arguments</h4><Args value={o.args} />
      <h4>Result</h4>{o.how && <p>Settled by: {o.how}</p>}{o.result_text !== null ? <pre className="wrap" tabIndex={0}>{o.result_text}</pre> : <p className="none">No result is saved.</p>}
      {o.world_rows.length > 0 && <p>In the world: {o.world_rows.map((w) => <Id key={w}>{w} </Id>)}</p>}
    </article>
  ))}</>;
}

function Saved({ d }: { d: StepDetail }) {
  if (!d.saved.length) return <Empty title="This step saved nothing yet." />;
  return <>{d.saved.map((r, i) => <SavedRow key={i} row={r} />)}</>;
}
function SavedRow({ row }: { row: StepDetail["saved"][number] }) {
  const { table, before, after } = row;
  const isObj = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
  if (!isObj(before ?? {}) || !isObj(after ?? {})) return <article className="op"><header><b className="mono">{table}</b></header><pre className="wrap">{show(before)} → {show(after)}</pre></article>;
  const b = (before ?? {}) as Record<string, unknown>, a = (after ?? {}) as Record<string, unknown>;
  const keys = [...new Set([...Object.keys(b), ...Object.keys(a)])];
  return (
    <article className="op">
      <header><b className="mono">{table}</b> <Id>{row.key}</Id> <span className="tag">{before === null ? "new row" : after === null ? "row gone" : "changed"}</span></header>
      <table><thead><tr><th>Field</th><th>Before</th><th>After</th></tr></thead>
        <tbody>{keys.map((k) => { const same = JSON.stringify(b[k]) === JSON.stringify(a[k]); return <tr key={k} className={same ? "dim" : ""}><td>{k}</td><td className="mono">{k in b ? show(b[k]) : "–"}</td><td className="mono">{same ? "same" : k in a ? <b>{show(a[k])}</b> : "–"}</td></tr>; })}</tbody></table>
    </article>
  );
}

function Learn({ d }: { d: StepDetail }) {
  if (!d.concepts.length) return <Empty title="Nothing new to learn in this step." />;
  return <>{d.concepts.map((c) => (
    <article key={c.id} className="op"><header><b>{c.title}</b></header><p>{c.one_line}</p>
      <dl className="kv"><div><dt>Lesson page</dt><dd><Path p={c.doc} /></dd></div><div><dt>Source file</dt><dd><Path p={c.code} /></dd></div></dl></article>
  ))}</>;
}
function Path({ p }: { p: string }) {
  const [done, set] = useState(false);
  return <><Id>{p}</Id> <button className="textb" onClick={() => void navigator.clipboard.writeText(p).then(() => set(true))}>{done ? "copied" : "copy path"}</button></>;
}
