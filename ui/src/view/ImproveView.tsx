import { useState } from "react";
import { api } from "../api/client.ts";
import type { GateReport, ImproveView as Improve } from "../api/types.ts";
import { dayTime, num, plural, show, words } from "../lib/format.ts";
import { useLoad } from "../lib/hooks.ts";
import { Empty, Failed, Section } from "./bits.tsx";
import { PatchLines } from "./BotView.tsx";
import { useLab } from "./context.ts";

type Go = (say: string, what: Parameters<typeof api.improveDo>[0], body?: unknown) => () => void;

export function ImproveView() {
  const { snap, act } = useLab();
  const q = useLoad("improve", snap.events.length, api.improve);
  const [busy, setBusy] = useState(false);
  if (!q.data) return q.error ? <Failed what="This view" error={q.error} retry={q.reload} /> : <Empty title="Reading the cases…" busy />;
  // The gate runs every case several times, so the buttons wait until it answers.
  const go: Go = (say, what, body) => () => { setBusy(true); void act(say, () => api.improveDo(what, body)).then(() => { setBusy(false); q.reload(); }); };
  return (
    <div className="improve" aria-busy={busy}>
      <p className="lead">Trace, failure cluster, frozen case, one change, gate, canary, then full or back. The part that proposes a change cannot see the held-out cases, the evaluator or the gate.{busy && <b role="status"> Working…</b>}</p>
      <fieldset disabled={busy}>
        <div className="cols2"><Clusters v={q.data} go={go} /><Cases v={q.data} /></div>
        <Candidate v={q.data} go={go} />
        <Versions v={q.data} go={go} />
      </fieldset>
    </div>
  );
}

function Clusters({ v, go }: { v: Improve; go: Go }) {
  const { snap, openStep } = useLab();
  return (
    <Section title="Failures, grouped" count={v.clusters.length} aside={<button className="textb" title="Read the traces of all runs and group what went wrong" onClick={go("The scan", "scan")}>read the traces again</button>}>
      {!v.clusters.length && <p className="none">No failure was found in the traces</p>}
      <ul className="cards">{v.clusters.map((c) => (
        <li key={c.id}>
          <p><b className="mono">{c.count}×</b> <b>{c.title}</b> <span className={`tag ${c.severity === "money" ? "bad" : c.severity === "wrong" ? "warn" : ""}`}>{c.severity}</span></p>
          <p className="dim">Counted when {c.rule}.</p>
          {c.examples.slice(0, 4).map((x) => <p key={x.run_id + x.event_seq}>{snap.runs[x.run_id] ? <button className="textb" onClick={() => openStep(x.run_id, x.step)}>{x.run_id} step {x.step}</button> : <span className="mono dim">{x.run_id} step {x.step}</span>} {x.note}</p>)}
          <button onClick={go("Freezing the cases", "cases", { cluster_id: c.id })}>Freeze cases from it</button>
        </li>
      ))}</ul>
    </Section>
  );
}
const SPLIT = { tune: "tuning", held_out: "held-out" };
function Cases({ v }: { v: Improve }) {
  return (
    <Section title="Frozen cases" count={v.cases.length}>
      {!v.cases.length && <p className="none">No case yet. Freeze one from a group of failures.</p>}
      <ul className="cards tight">{v.cases.map((c) => <li key={c.id}><p>{c.title} <span className="tag">{SPLIT[c.split]}</span>{c.must_not_fail && <span className="tag bad">must not fail</span>}</p><p className="dim">{c.expect.words}</p></li>)}</ul>
    </Section>
  );
}

// Ready-made changes, by the names the lab knows them by. Only one of them should reach full use.
const PRESETS = [
  ["read_back", "Look before saying done", "The rule that should help: read the row back before the run says it is done."],
  ["just_finish", "Say done sooner", "It games the score: no run goes in circles, because every run stops at once."],
  ["ask_always", "Ask before every payment", "The average stays the same, but ordinary payments break."],
  ["four_orders", "Look at four orders only", "It fixes four cases. That is too few to tell help from luck."],
] as const;
const DONE: Record<string, string> = { rejected: "bad", not_enough_evidence: "warn", rolled_back: "warn" };
function Candidate({ v, go }: { v: Improve; go: Go }) {
  const [pick, setPick] = useState<string | null>(null);
  const c = v.candidates.find((x) => x.id === pick) ?? v.candidates.at(-1);
  return (
    <Section title="Candidate change" count={v.candidates.length} aside={v.candidates.length > 1 && <select aria-label="Candidate" value={c?.id} onChange={(e) => setPick(e.target.value)}>{v.candidates.map((x) => <option key={x.id} value={x.id}>{x.title}, {words(x.state)}</option>)}</select>}>
      <div className="row"><span className="dim">Propose:</span>{PRESETS.map(([preset, name, say]) => <button key={preset} title={say} onClick={() => { setPick(null); go("The proposal", "candidates", { preset })(); }}>{name}</button>)}</div>
      {!c ? <Empty title="No change is proposed yet.">Pick one above. One change at a time, or nobody can tell which one helped.</Empty> : (
        <div className="cand">
          <p><b>{c.title}</b> <span className={`tag ${DONE[c.state] ?? ""}`}>{words(c.state)}</span> <span className="dim">{words(c.level)}, {c.base} becomes {c.version}</span></p>
          <PatchLines lines={c.diff} />
          <p className="dim">Predicted: {c.predicts}</p>
          <div className="row">
            <button onClick={go("The gate", "gate", { candidate_id: c.id })}>{c.report ? "Run the gate again" : "Run the gate"}</button>
            <button disabled={c.state !== "passed"} onClick={go("The canary", "canary", { candidate_id: c.id, share: 0.5 })}>Give it half of the new runs</button>
            <button disabled={c.state !== "canary"} onClick={go("The rollout", "live", { candidate_id: c.id })}>Give it all new runs</button>
          </div>
          {c.report ? <Report r={c.report} /> : <p className="none">The gate has not run on it yet.</p>}
        </div>
      )}
    </Section>
  );
}

const VERDICT = { pass: ["✓ Pass", ""], reject: ["✕ Rejected", "bad"], not_enough_evidence: ["? Not enough evidence", "warn"] } as const;
const RESULT = { same_pass: ["passes in both", ""], same_fail: ["fails in both", ""], fixed: ["fixed", ""], broken: ["✕ broken", "bad"], flaky: ["? flaky", "warn"] } as const;
const pp = (x: number) => `${x > 0 ? "+" : ""}${Math.round(x * 100)}`;
const Trials = ({ t }: { t: boolean[] }) => <span className="mono" title={`${t.filter(Boolean).length} of ${t.length} passed`}>{t.map((x) => (x ? "✓" : "✕")).join("")}</span>;
function Report({ r }: { r: GateReport }) {
  const [word, tone] = VERDICT[r.verdict];
  return (
    <>
      <p className="verdict"><span className={`tag ${tone}`}>{word}</span> {r.reasons.join(" ")}</p>
      <table className="gate"><thead><tr><th>Split</th><th className="r">Cases</th><th className="r">Old</th><th className="r">New</th><th className="r">Fixed, broken</th><th className="r">Difference, points</th><th>95% interval, −80 to +80 points</th><th className="r">p</th></tr></thead>
        <tbody>{r.splits.map((s) => <tr key={s.split}><td>{SPLIT[s.split]}{s.needed && <div className="dim">{s.needed}</div>}</td><td className="r mono">{s.n}</td><td className="r mono">{s.base_pass}</td><td className="r mono">{s.new_pass}</td><td className="r mono">{s.fixed}, {s.broken}</td><td className="r mono"><b>{pp(s.diff)}</b> ({pp(s.low)} to {pp(s.high)})</td><td><Interval {...s} /></td><td className="r mono">{s.p < 0.001 ? "<0.001" : s.p.toFixed(3)}</td></tr>)}</tbody></table>
      <p className="dim">{r.plain}</p>
      {r.counter.map((c) => <p key={c.name}><span className={`tag ${c.ok ? "" : "bad"}`}>{c.ok ? "✓ side effect" : "✕ side effect"}</span> {c.name}: {c.base} before, {c.new} now. <span className="dim">{c.why}</span></p>)}
      <details><summary>{plural(r.rows.length, "case")}, {plural(r.trials, "trial")} each</summary>
        <table><thead><tr><th>Case</th><th>Split</th><th>Old</th><th>New</th><th>Result</th></tr></thead>
          <tbody>{r.rows.map((c) => <tr key={c.case_id}><td>{c.title} {c.must_not_fail && <span className="tag bad">must not fail</span>}{c.note && <div className="dim">{c.note}</div>}</td><td>{SPLIT[c.split]}</td><td><Trials t={c.base} /></td><td><Trials t={c.new} /></td><td><span className={`tag ${RESULT[c.result][1]}`}>{RESULT[c.result][0]}</span></td></tr>)}</tbody></table></details>
    </>
  );
}
function Interval({ low, high, diff }: { low: number; high: number; diff: number }) {
  const x = (v: number) => 100 + Math.max(-0.8, Math.min(0.8, v)) * (96 / 0.8);
  return <svg className="interval" viewBox="0 0 200 16" width="200" height="16" role="img" aria-label={low <= 0 && high >= 0 ? "The interval includes zero" : "The interval does not include zero"}><line x1="100" x2="100" y1="0" y2="16" className="zero" /><line x1={x(low)} x2={x(high)} y1="8" y2="8" className="reach" /><circle cx={x(diff)} cy="8" r="3.5" /></svg>;
}
function Versions({ v, go }: { v: Improve; go: Go }) {
  const back = v.versions.some((x) => x.state === "canary" || (x.state === "live" && x.from_candidate));
  return (
    <Section title="Versions" count={v.versions.length} aside={<><button className="textb" title="Eight small jobs. Each one draws the version it runs on" onClick={go("The new work", "work")}>start eight new jobs</button>{back && <button onClick={go("The roll back", "rollback", { why: "the owner asked" })}>Roll back</button>}</>}>
      <table><thead><tr><th>Version</th><th>State</th><th className="r">Share of new runs</th><th className="r">Runs</th><th className="r">Went wrong</th><th>What it says</th></tr></thead>
        <tbody>{v.versions.map((x) => <tr key={x.version}><td className="mono">{x.version}</td><td><span className={`tag ${x.state === "canary" ? "warn" : ""}`}>{x.state}</span></td><td className="r mono">{Math.round(x.share * 100)}%</td><td className="r mono">{num(x.runs)}</td><td className="r mono">{num(x.bad_runs)}</td><td><details><summary>show</summary><pre className="wrap">{show(x.body)}</pre></details></td></tr>)}</tbody></table>
      <p className="dim">Rolling back moves a pointer. It does not take back mail that was sent or memory that was saved.</p>
      {v.rollouts.length > 0 && <ul className="cards tight">{v.rollouts.map((r, i) => <li key={i}><p><time className="dim">{dayTime(r.at)}</time> <b>{r.action === "rollback" ? "Roll back" : r.action === "canary" ? "Canary" : "Live"}</b> {r.from} to {r.to}: {r.why}</p>{r.not_undone.map((n) => <p key={n} className="warnt">! Still in the world: {n}</p>)}</li>)}</ul>}
    </Section>
  );
}
