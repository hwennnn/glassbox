import { useState } from "react";
import { api } from "../api/client.ts";
import type { GateReport, Improve } from "../api/types.ts";
import { dayTime, plural } from "../lib/format.ts";
import { useLoad } from "../lib/hooks.ts";
import { Empty, Failed, Id, Section } from "./bits.tsx";
import { useLab } from "./context.ts";

export function ImproveView() {
  const { snap, act, openStep } = useLab();
  const q = useLoad("improve", snap.events.length, api.improve);
  const [pick, setPick] = useState<string | null>(null);
  if (!q.data) return q.error ? <Failed what="This view" error={q.error} retry={q.reload} /> : <Empty title="Reading the cases…" busy />;
  const { clusters, cases, candidates, versions, not_undone } = q.data;
  const go = (say: string, what: string, body?: unknown) => () => void act(say, () => api.improveDo(what, body)).then(q.reload);
  const cand = candidates.find((c) => c.id === pick) ?? candidates.at(-1);
  const live = versions.find((v) => v.state === "live");
  return (
    <div className="improve">
      <p className="lead">Trace, failure cluster, frozen case, one change, gate, canary, then full or back. The change cannot see the held-out cases, the evaluator or the gate.</p>
      <div className="cols2">
        <Section title="Failures, grouped" count={clusters.length}>
          {!clusters.length && <p className="none">No failure was found in the traces</p>}
          <ul className="cards">{clusters.map((c) => <li key={c.id}><p><b className="mono">{c.count}×</b> <b>{c.title}</b></p><p>{c.steps.map((s) => <button key={s.run_id + s.step} className="textb" onClick={() => openStep(s.run_id, s.step)}>{s.run_id} step {s.step}</button>)}</p>
            {c.case_ids.length ? <p className="dim">Frozen as {c.case_ids.join(", ")}</p> : <button onClick={go("Freezing the case", "cases", { cluster: c.id })}>Freeze a case from it</button>}</li>)}</ul>
        </Section>
        <Section title="Cases" count={cases.length}>
          {!cases.length && <p className="none">No case yet</p>}
          <ul className="cards tight">{cases.map((c) => <li key={c.id}><p><Id>{c.id}</Id> {c.title} <span className="tag">{c.split}</span>{c.must_not_fail && <span className="tag bad">must not fail</span>}</p></li>)}</ul>
        </Section>
      </div>
      <Section title="Candidate change" count={candidates.length} aside={candidates.length > 1 && <select aria-label="Candidate" value={cand?.id} onChange={(e) => setPick(e.target.value)}>{candidates.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}</select>}>
        {!cand ? <Empty title="No change is proposed." action={<button onClick={go("The proposal", "candidates")}>Propose one change</button>}>One change at a time, or nobody can tell which one helped.</Empty> : (
          <div className="cand">
            <p><b>{cand.title}</b> <span className="tag">{cand.state}</span> <span className="dim">{cand.kind}, on top of {cand.base_config}</span></p>
            <pre className="wrap diff">{cand.diff.split("\n").map((l, i) => <span key={i} className={l[0] === "+" ? "add" : l[0] === "-" ? "del" : "same"}>{l}{"\n"}</span>)}</pre>
            <div className="row">
              <button onClick={go("The gate", "gate", { candidate: cand.id })}>{cand.report ? "Run the gate again" : "Run the gate"}</button>
              <button disabled={cand.report?.verdict !== "pass"} onClick={go("The canary", "canary", { candidate: cand.id })}>Start a canary</button>
              <button disabled={cand.state !== "canary"} onClick={go("The rollout", "promote", { candidate: cand.id })}>Use it everywhere</button>
            </div>
            {cand.report ? <Report r={cand.report} /> : <p className="none">The gate has not run on it yet.</p>}
          </div>
        )}
      </Section>
      <Versions versions={versions} not_undone={not_undone} back={(v) => go("The roll back", "rollback", { version: v })} live={live?.version} />
    </div>
  );
}

const VERDICT = { pass: ["✓ Pass", ""], blocked: ["✕ Blocked", "bad"], not_enough_evidence: ["? Not enough evidence", "warn"] } as const;
const pp = (x: number) => `${x > 0 ? "+" : ""}${Math.round(x * 100)}`;
function Report({ r }: { r: GateReport }) {
  const [word, tone] = VERDICT[r.verdict];
  return (
    <>
      <p className="verdict"><span className={`tag ${tone}`}>{word}</span> {r.because}</p>
      <table className="gate"><thead><tr><th>Split</th><th className="r">Runs</th><th className="r">Old</th><th className="r">New</th><th className="r">Difference, points</th><th>95% interval, from −60 to +60 points</th></tr></thead>
        <tbody>{r.splits.map((s) => <tr key={s.split}><td>{s.split}</td><td className="r mono">{s.cases}</td><td className="r mono">{s.old_pass}</td><td className="r mono">{s.new_pass}</td><td className="r mono"><b>{pp(s.diff)}</b> ({pp(s.low)} to {pp(s.high)})</td><td><Interval {...s} /></td></tr>)}</tbody></table>
      <details><summary>{plural(r.cases.length, "case")}, one by one</summary>
        <table><thead><tr><th>Case</th><th>Split</th><th className="r">Old</th><th className="r">New</th><th /></tr></thead>
          <tbody>{r.cases.map((c) => <tr key={c.id}><td>{c.title}{c.must_not_fail && <span className="tag bad">must not fail</span>}</td><td>{c.split}</td><td className="r mono">{c.old}</td><td className="r mono">{c.new}</td><td>{parseInt(c.new) > parseInt(c.old) ? "better" : parseInt(c.new) < parseInt(c.old) ? <span className="tag bad">worse</span> : ""}</td></tr>)}</tbody></table></details>
    </>
  );
}
function Interval({ low, high, diff }: { low: number; high: number; diff: number }) {
  const x = (v: number) => 100 + Math.max(-0.6, Math.min(0.6, v)) * (100 / 0.6);
  return <svg className="interval" viewBox="0 0 200 16" width="200" height="16" role="img" aria-label={low <= 0 && high >= 0 ? "The interval includes zero" : "The interval does not include zero"}><line x1="100" x2="100" y1="0" y2="16" className="zero" /><line x1={x(low)} x2={x(high)} y1="8" y2="8" className="reach" /><circle cx={x(diff)} cy="8" r="3.5" /></svg>;
}
function Versions({ versions, not_undone, back, live }: { versions: Improve["versions"]; not_undone: Improve["not_undone"]; back: (v: string) => () => void; live?: string }) {
  return (
    <Section title="Versions" count={versions.length}>
      <table><thead><tr><th>Version</th><th>State</th><th className="r">Share of runs</th><th>Since</th><th>Note</th><th /></tr></thead>
        <tbody>{versions.map((v) => <tr key={v.version}><td className="mono">{v.version}</td><td><span className="tag">{v.state}</span></td><td className="r mono">{Math.round(v.share * 100)}%</td><td>{dayTime(v.at)}</td><td>{v.note}</td><td>{v.version !== live && v.state !== "canary" && <button className="textb" onClick={back(v.version)}>Roll back to it</button>}</td></tr>)}</tbody></table>
      <p className="dim">Rolling back moves a pointer. It does not take back what was already done{not_undone.length ? ": " + not_undone.map((n) => `${n.what} under ${n.version}`).join("; ") : ""}.</p>
    </Section>
  );
}
