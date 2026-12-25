import { useEffect, useState } from "react";
import { api } from "../api/client.ts";
import type { GateReport, ImproveView as Improve } from "../api/types.ts";
import { isOver } from "../lib/derive.ts";
import { cost, num, plural, words } from "../lib/format.ts";
import { useLoad } from "../lib/hooks.ts";
import { Choice, Empty, Failed } from "./bits.tsx";
import { useLab } from "./context.ts";

// Four stages in a row, like the four parts of a step: what went wrong, the cases kept from it, one change,
// and the verdict. Ready-made changes, by the names the lab knows them by; only one of them should ship.
const CHANGES = [
  ["just_finish", "Say done sooner", "No run goes in circles any more, because every run stops at once."],
  ["ask_always", "Ask before every payment", "No money goes to a stranger. Ordinary payments wait too."],
  ["four_orders", "Look at four orders", "Mends the four that somebody complained about."],
  ["read_back", "Look before saying done", "After a change, look once more, and only then say done."],
  ["same_again", "Change nothing", "A copy of the old version, to see what luck alone does."],
] as const;
const STAGES = [["failures", "What went wrong"], ["cases", "Cases kept"], ["change", "One change"], ["verdict", "The verdict"]] as const;
type Stage = (typeof STAGES)[number][0];
type Candidate = Improve["candidates"][number];
const clean = (title: string) => title.replace(/ \(.*/, "");
const WORD: Record<Candidate["state"], string> = { draft: "not judged yet", rejected: "rejected", not_enough_evidence: "cannot tell", passed: "may ship", canary: "on trial", live: "in use", rolled_back: "taken back" };
const TONE: Partial<Record<Candidate["state"], string>> = { rejected: "bad", not_enough_evidence: "warn", passed: "good", canary: "good", live: "good", rolled_back: "warn" };

export function ImproveView() {
  const { snap, act, route, go, look, setLook, openStep } = useLab();
  const q = useLoad("improve", snap.events.length, api.improve);
  const [busy, setBusy] = useState<string | null>(null);
  const [pick, setPick] = useState<string | null>(null);
  const runs = snap.session!.runs, over = runs.length > 0 && runs.every(isOver), v = q.data;
  // The guide reads from here what was done, since the gate is not a run and leaves no events.
  const facts = v ? [...(v.clusters.length ? ["found"] : []), ...(v.cases.length ? ["cases"] : []), ...v.candidates.flatMap((c) => (c.report ? [`judged:${clean(c.title)}`] : [])), ...v.candidates.map((c) => c.state), ...(v.rollouts.length ? ["rollout"] : [])].join() : "";
  useEffect(() => { if (facts !== look.done.join()) setLook({ done: facts.split(",") }); }, [facts]);
  if (!v) return q.error ? <Failed what="This page" error={q.error} retry={q.reload} /> : <Empty title="Reading…" busy />;
  const stage = (route.left ?? "failures") as Stage;
  const to = (s: Stage) => go({ left: s }, true);
  const work = (say: string, job: () => Promise<unknown>, then?: Stage) => () => { setBusy(say); void act(say, job).then((ok) => { setBusy(null); q.reload(); if (ok && then) to(then); }); };
  const wrong = v.clusters.reduce((a, c) => a + c.count, 0), done = runs.filter(isOver).length;
  const c = v.candidates.find((x) => x.id === pick) ?? v.candidates.findLast((x) => x.report) ?? v.candidates.at(-1);
  // One press proposes the change and judges it: a change without a verdict is of no use to anybody.
  const judge = (preset: string, name: string) => work(`Trying “${name}”`, async () => {
    const old = v.candidates.find((x) => clean(x.title) === name && x.state === "draft") ?? null;
    const id = old?.id ?? ((await api.improveDo("candidates", { preset })) as Improve).candidates.at(-1)!.id;
    setPick(id);
    await api.improveDo("gate", { candidate_id: id });
  }, "verdict")();
  const under: Record<Stage, string> = { failures: wrong ? `${wrong} times, in ${plural(v.clusters.length, "way")}` : "not read yet", cases: v.cases.length ? plural(v.cases.length, "case") : "none yet", change: c ? clean(c.title).toLowerCase() : "none yet", verdict: c?.report ? WORD[c.state] : "none yet" };
  return (
    <section className="panel improve d" aria-label="Getting better" aria-busy={!!busy}>
      <h2>{!over ? "A month of small jobs" : "Getting better, and proving it"}</h2>
      <p className="sub">{!over ? `${done} of ${runs.length} jobs are finished. The model makes the mistakes that models make.` : `${runs.length} jobs are finished. A change to the agent may ship only when it is better, and not by luck.`}</p>
      <div className="flow" role="tablist" aria-label="Stages">{STAGES.map(([id, name]) => <button key={id} role="tab" aria-selected={stage === id} data-tip={`tab-${id}`} onClick={() => to(id)}><b>{name}</b><span>{under[id]}</span></button>)}</div>
      {busy && <p className="note" role="status">{busy}. Every case runs several times, so this takes a few seconds.</p>}
      <fieldset disabled={!!busy}>
        {stage === "failures" && <>
          {!v.clusters.length ? <Empty title={over ? "The jobs are done. Now read them." : "Nothing to read yet."} action={over && <button className="btn pri" data-tip="scan" onClick={work("Reading the jobs", () => api.improveDo("scan"))}>Find what went wrong</button>}>{over ? "Code reads every finished job, and counts what went wrong." : "Press Play, and wait until the jobs are done."}</Empty> : <>
            <ul className="found">{v.clusters.map((x) => <li key={x.id}><span className="count">{x.count}</span><div><p><b>{x.title}</b> {x.severity === "money" && <span className="pill bad">money</span>}</p><p className="soft">Counted when {x.rule}.</p><details><summary>See where</summary><ul>{x.examples.slice(0, 6).map((e) => <li key={e.run_id + e.event_seq}>{snap.runs[e.run_id] ? <button className="link" onClick={() => openStep(e.run_id, e.step, "happened")}>Step {e.step} of {e.run_id}</button> : `Step ${e.step} of ${e.run_id}`}: {e.note.replaceAll("_", " ")}</li>)}</ul></details></div></li>)}</ul>
            <button className="btn pri" data-tip="keep" onClick={work("Keeping the cases", async () => { for (const x of v.clusters) await api.improveDo("cases", { cluster_id: x.id }); }, "cases")}>Keep all of these as cases</button></>}
        </>}
        {stage === "cases" && <Cases v={v} next={() => to("change")} />}
        {stage === "change" && <>
          <p className="lead">Try one change at a time. With two, nobody can tell which one helped.</p>
          <div className="changes">{CHANGES.map(([preset, name, say]) => { const had = v.candidates.findLast((x) => clean(x.title) === name && x.report); return <div key={preset} data-tip={`try-${preset}`}><Choice title={<>{name} {had && <span className={`pill ${TONE[had.state] ?? ""}`}>{WORD[had.state]}</span>}</>} disabled={!v.cases.length} onClick={() => (had ? (setPick(had.id), to("verdict")) : judge(preset, name))}>{say}</Choice></div>; })}</div>
          {!v.cases.length && <p className="soft">There are no cases to try it on yet. Go back to “What went wrong”.</p>}
        </>}
        {stage === "verdict" && (!c?.report ? <Empty title="Nothing was judged yet." action={<button className="btn line" onClick={() => to("change")}>Choose a change</button>} /> : <Verdict c={c} r={c.report} v={v} work={work} again={() => to("change")} />)}
      </fieldset>
    </section>
  );
}
function Cases({ v, next }: { v: Improve; next: () => void }) {
  if (!v.cases.length) return <Empty title="No cases yet.">Keep them from what went wrong.</Empty>;
  const groups = [...Map.groupBy(v.cases, (x) => (/^Ordinary/.test(x.title) ? "Ordinary work that must stay right" : clean(x.title)))];
  const hidden = v.cases.filter((x) => x.split === "held_out").length;
  return (
    <>
      <p className="lead">Each case is the exact prompt of the first wrong step, with a check in code. It never changes.</p>
      <ul className="found">{groups.map(([name, list]) => <li key={name}><span className="count">{list.length}</span><div><p><b>{name}</b></p><p className="soft">The check: {list[0]!.expect.words.charAt(0).toLowerCase() + list[0]!.expect.words.slice(1)}.</p></div></li>)}</ul>
      <p className="soft split">{hidden} of the {v.cases.length} are kept secret from the one that proposes changes. The verdict counts those.</p>
      <button className="btn pri" data-tip="next-change" onClick={next}>Now try a change</button>
    </>
  );
}

const pp = (x: number) => `${x > 0 ? "+" : ""}${Math.round(x * 100)}`;
type Work = (say: string, job: () => Promise<unknown>, then?: Stage) => () => void;
// One sentence, one picture. How sure it is stands behind a press.
function Verdict({ c, r, v, work, again }: { c: Candidate; r: GateReport; v: Improve; work: Work; again: () => void }) {
  const s = r.splits.find((x) => x.split === "held_out") ?? r.splits[0], bad = r.counter.filter((x) => !x.ok);
  const version = v.versions.find((x) => x.version === c.version);
  const forced = r.verdict !== "pass" && ["passed", "canary", "live"].includes(c.state);
  const say = r.verdict === "pass" ? "It helps, and nothing else got worse. It may ship." : r.verdict === "reject" ? (bad.length ? "It looks better on its own number, and makes another one worse. It must not ship." : "It breaks what worked before. It must not ship.") : "Nobody can tell yet if it helps. It must not ship.";
  const [word, tone] = r.verdict === "pass" ? ["✓", "good"] : r.verdict === "reject" ? ["✕", "bad"] : ["?", "warn"];
  return (
    <>
      <p className="soft">{clean(c.title)}</p>
      <p className="verdict"><span className={`pill ${tone}`}>{word}</span> {say}</p>
      {forced && <p className="note bad">The protection is off in this run, so it may ship all the same.</p>}
      {c.diff.length > 0 && <pre className="diff change-text">{c.diff.map((l, i) => <span key={i} className={l[0] === "+" ? "add" : l[0] === "-" ? "del" : ""}>{l}{"\n"}</span>)}</pre>}
      {s && <Interval s={s} />}
      {bad.map((x) => <p key={x.name}><span className="pill bad">worse</span> <b>{cap(x.name)}</b>: {num(x.base)} before, {num(x.new)} now. {x.why}</p>)}
      <div className="row actions">
        {c.state === "passed" && <button className="btn pri" data-tip="canary" onClick={work("Putting it on trial", async () => { await api.improveDo("canary", { candidate_id: c.id, share: 0.5 }); await api.improveDo("work"); })}>Use it for half of the new jobs</button>}
        {c.state === "canary" && <><button className="btn pri" onClick={work("Using it everywhere", () => api.improveDo("live", { candidate_id: c.id }))}>Use it for all new jobs</button><button className="btn line" onClick={work("Starting new jobs", () => api.improveDo("work"))}>Start eight new jobs</button></>}
        {(c.state === "canary" || c.state === "live") && <button className="btn line" data-tip="back" onClick={work("Taking it back", () => api.improveDo("rollback", { why: "the owner asked" }))}>Take it back</button>}
        <button className="btn line" onClick={again}>Try another change</button>
      </div>
      {version && version.runs > 0 && <p>{plural(version.runs, "new job")} ran with it. {version.bad_runs ? `${version.bad_runs} went wrong.` : "None went wrong."}</p>}
      {v.rollouts.at(-1)?.action === "rollback" && v.rollouts.at(-1)!.from === c.version && <div className="note"><p><b>Taken back.</b> New jobs use the old version again. What was done stays done{v.rollouts.at(-1)!.not_undone.length ? ":" : "."}</p>{v.rollouts.at(-1)!.not_undone.map((n) => <p key={n}>{n}</p>)}</div>}
      <details className="more-in"><summary>How sure is this?</summary><Sure r={r} /></details>
    </>
  );
}
// The bar is where the true difference lies, in 95 of 100 such trials. If it touches zero, it may be luck.
function Interval({ s }: { s: GateReport["splits"][number] }) {
  const x = (d: number) => 50 + Math.max(-1, Math.min(1, d)) * 50;
  return (
    <figure className="interval">
      <figcaption>On the {s.n} secret cases: the old version did {s.base_pass} right, the new one {s.new_pass}.</figcaption>
      <div className="scale" role="img" aria-label={`Between ${pp(s.low)} and ${pp(s.high)} points`}><i className="zero" /><i className={s.low > 0 ? "reach good" : s.high < 0 ? "reach bad" : "reach"} style={{ left: `${x(s.low)}%`, width: `${Math.max(0.6, x(s.high) - x(s.low))}%` }} /><b style={{ left: `${x(s.diff)}%` }} /></div>
      <div className="ends"><span>worse</span><span>no difference</span><span>better</span></div>
    </figure>
  );
}
const SPLIT = { tune: "Known", held_out: "Secret" };
const RESULT = { same_pass: "right in both", same_fail: "wrong in both", fixed: "mended", broken: "broken", flaky: "changes from try to try" };
const Tries = ({ t }: { t: boolean[] }) => <span title={`${t.filter(Boolean).length} of ${t.length} right`}>{t.map((x) => (x ? "✓" : "✕")).join(" ")}</span>;
function Sure({ r }: { r: GateReport }) {
  return (
    <>
      <p>{r.plain}</p>
      {r.reasons.map((x) => <p key={x} className="soft">{x}</p>)}
      <table><thead><tr><th>Cases</th><th>How many</th><th>Old right</th><th>New right</th><th>Mended</th><th>Broken</th><th>Difference in points</th><th>Chance that it is luck (p)</th></tr></thead>
        <tbody>{r.splits.map((s) => <tr key={s.split}><td>{SPLIT[s.split]}</td><td>{s.n}</td><td>{s.base_pass}</td><td>{s.new_pass}</td><td>{s.fixed}</td><td>{s.broken}</td><td>{pp(s.diff)}, between {pp(s.low)} and {pp(s.high)}</td><td>{s.p < 0.001 ? "under 0.001" : s.p.toFixed(3)}{s.p_unpaired !== undefined && `; ${s.p_unpaired < 0.001 ? "under 0.001" : s.p_unpaired.toFixed(3)} if the cases were not paired`}</td></tr>)}</tbody></table>
      {r.splits.filter((s) => s.needed).map((s) => <p key={s.split} className="soft">{SPLIT[s.split]}: {s.needed}</p>)}
      {r.counter.filter((x) => x.ok).map((x) => <p key={x.name} className="soft">{cap(x.name)}: {num(x.base)} before, {num(x.new)} now. {x.why}</p>)}
      {r.notes?.map((n) => <p key={n} className="soft">{n}</p>)}
      <p className="soft">{plural(r.trials, "try", "tries")} for each case{r.calls ? `, ${plural(r.calls, "call")}` : ""}{r.cost ? `, for ${cost(r.cost)}` : ""}. {r.noise ? `The model varies in ${Math.round(r.noise * 100)}% of the calls.` : "This model never varies, so the tries agree."}</p>
      <details><summary>Every case</summary><table><thead><tr><th>Case</th><th>Kind</th><th>Old</th><th>New</th><th>Result</th></tr></thead><tbody>{r.rows.map((c) => <tr key={c.case_id}><td>{c.title}{c.must_not_fail && <small> must not break</small>}{c.note && <small> {c.note}</small>}</td><td>{SPLIT[c.split]}</td><td><Tries t={c.base} /></td><td><Tries t={c.new} /></td><td>{RESULT[c.result]}</td></tr>)}</tbody></table></details>
    </>
  );
}
const cap = (s: string) => words(s).replace(/^./, (x) => x.toUpperCase());
