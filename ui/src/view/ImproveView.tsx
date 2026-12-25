import { Fragment, useEffect, useState, type ReactNode } from "react";
import { api, ApiError } from "../api/client.ts";
import type { GateReport, ImproveView as Improve } from "../api/types.ts";
import { isOver } from "../lib/derive.ts";
import { differs, givenHere, missing, verdictSay, weakened, secretHelp } from "../lib/ends.ts";
import { cap as up, list } from "../lib/facts.ts";
import { cost, num, plural, words } from "../lib/format.ts";
import { useLoad } from "../lib/hooks.ts";
import { Chevron, Choice, Empty, Failed } from "./bits.tsx";
import { useLab, useTrace } from "./context.ts";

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
const WORD: Record<Candidate["state"], string> = { draft: "not judged yet", rejected: "rejected", not_enough_evidence: "cannot tell", passed: "may ship", canary: "on trial", live: "in use", rolled_back: "taken back", replaced: "replaced" };
const TONE: Partial<Record<Candidate["state"], string>> = { rejected: "bad", not_enough_evidence: "warn", passed: "good", canary: "good", live: "good", rolled_back: "warn" };

export function ImproveView() {
  const { snap, act, route, go, look, setLook } = useLab();
  const q = useLoad("improve", snap.events.length, api.improve);
  const [busy, setBusy] = useState<string | null>(null);
  const [left, setLeft] = useState<string[]>([]);
  const [stale, setStale] = useState<string | null>(null); // the lab said that this verdict is about an older version
  const [pick, setPick] = useState<string | null>(null);
  const runs = snap.session!.runs, over = runs.length > 0 && runs.every(isOver), playing = runs.some((r) => !isOver(r) && r.pause_mode === "play"), v = q.data;
  const c = v?.candidates.find((x) => x.id === pick) ?? v?.candidates.findLast((x) => x.report) ?? v?.candidates.at(-1);
  const shown = route.left === "verdict" && pick && c?.id === pick && c.report ? clean(c.title) : "";
  // The guide reads from here what was done, since the gate is not a run and leaves no events.
  const facts = v ? [...(v.clusters.length ? ["found"] : []), ...(v.cases.length ? ["cases"] : []), ...v.candidates.flatMap((c) => (c.report ? [`judged:${clean(c.title)}`] : [])), ...v.candidates.map((c) => c.state), ...(v.rollouts.length ? ["rollout"] : []), ...(shown ? [`shown:${shown}`] : [])].join() : "";
  useEffect(() => { if (facts !== look.done.join()) setLook({ done: facts.split(",") }); }, [facts]);
  if (!v) return q.error ? <Failed what="This page" error={q.error} retry={q.reload} /> : <Empty title="Reading…" busy />;
  const stage = (route.left ?? "failures") as Stage;
  const to = (s: Stage) => go({ left: s }, true);
  const work = (say: string, job: () => Promise<unknown>, then?: Stage) => () => { setBusy(say); void act(say, job).then((ok) => { setBusy(null); q.reload(); if (ok && then) to(then); }); };
  // The verdict compares with the version that was live then. When another one is live now, it must be asked again.
  const live = v.versions.find((x) => x.state === "live")?.version, moved = (x: Candidate) => x.state === "passed" && (x.id === stale || (!!live && x.base !== live));
  const again = (x: Candidate) => work(`Judging “${clean(x.title)}” again`, async () => { await api.improveDo("gate", { candidate_id: x.id }); setStale(null); });
  const trial = (x: Candidate) => work("Putting it on trial", async () => {
    try { await api.improveDo("canary", { candidate_id: x.id, share: 0.5 }); } catch (e) { if (e instanceof ApiError && e.status === 409 && /judge it again/.test(e.message)) return setStale(x.id); throw e; }
    await api.improveDo("work");
  });
  const wrong = v.clusters.reduce((a, c) => a + c.count, 0), done = runs.filter(isOver).length;
  // One press proposes the change and judges it: a change without a verdict is of no use to anybody.
  const judge = (preset: string, name: string) => work(`Trying “${name}”`, async () => {
    const old = v.candidates.find((x) => clean(x.title) === name && (["draft", "rejected", "not_enough_evidence"].includes(x.state) || moved(x))) ?? null;
    const id = old?.id ?? ((await api.improveDo("candidates", { preset })) as Improve).candidates.at(-1)!.id;
    setPick(id);
    await api.improveDo("gate", { candidate_id: id });
  }, "verdict")();
  // Some mistakes cannot be seen in one prompt, and the lab refuses those (409). The others are kept all the same.
  const keepAll = async () => {
    const no: string[] = [];
    for (const x of v.clusters) await api.improveDo("cases", { cluster_id: x.id }).catch((e: unknown) => { if (!(e instanceof ApiError && e.status === 409)) throw e; no.push(x.title); });
    setLeft(no);
  };
  const under: Record<Stage, string> = { failures: wrong ? `${wrong} times, in ${plural(v.clusters.length, "way")}` : "not read yet", cases: v.cases.length ? plural(v.cases.length, "case") : "none yet", change: c ? clean(c.title).toLowerCase() : "none yet", verdict: c?.report ? WORD[c.state] : "none yet" };
  return (
    <div className="improving">
    <section className="improve d" aria-label="Getting better" aria-busy={!!busy}>
      <h2>{!over ? "A month of small jobs" : "Getting better, and proving it"}</h2>
      <p className="sub">{!over ? `${done} of ${runs.length} jobs are finished. The model makes the mistakes that models make.` : `${plural(runs.length, "job")} of this lesson ${runs.length === 1 ? "is" : "are"} finished. A change to the agent may ship only when it is better, and not by luck.`}</p>
      <div className="flow" role="tablist" aria-label="Stages">{STAGES.map(([id, name]) => <button key={id} role="tab" aria-selected={stage === id} data-tip={`tab-${id}`} onClick={() => to(id)}><b>{name}</b><span>{under[id]}</span></button>)}</div>
      {busy && <p className="note" role="status">{busy}. Every case runs several times, so this takes a few seconds.</p>}
      <fieldset disabled={!!busy}>
        {stage === "failures" && <>
          {!v.clusters.length ? <Empty title={over ? "The jobs are done. Now read them." : (playing ? "The jobs are running." : "Nothing to read yet.")} action={over && <button className="btn pri" data-tip="scan" onClick={work("Reading the jobs", () => api.improveDo("scan"))}>Find what went wrong</button>}>{over ? "Code reads every finished job, and counts what went wrong." : (playing ? "A few at a time. This takes up to a minute." : "Press Play, and wait until the jobs are done.")}</Empty> : <>
            <ul className="found">{v.clusters.map((x) => <Failure key={x.id} x={x} />)}</ul>
            <p className="soft split">Each mark is one job that went wrong. {v.clusters.some((x) => x.secret > 0) && "An empty mark is kept secret: a change will be judged on it, so nobody who writes one may read it. "}Jobs of other lessons are read too.</p>
            <button className="btn pri" data-tip="keep" onClick={work("Keeping the cases", keepAll, "cases")}>Keep all of these as cases</button></>}
        </>}
        {stage === "cases" && !!left.length && <p className="note">Not kept: {left.join(", ")}. No single prompt shows that mistake, so there is nothing to ask the model again.</p>}
        {stage === "cases" && <Cases v={v} next={() => to("change")} />}
        {stage === "change" && <>
          <p className="lead">Try one change at a time. With two, nobody can tell which one helped.</p>
          <div className="changes">{CHANGES.map(([preset, name, say]) => { const had = v.candidates.findLast((x) => clean(x.title) === name && x.report && !moved(x) && givenHere(x.report, snap.session!)); return <div key={preset} data-tip={`try-${preset}`}><Choice title={<>{name} {had && <span className={`pill ${TONE[had.state] ?? ""}`}>{WORD[had.state]}</span>}</>} disabled={!v.cases.length} onClick={() => (had ? (setPick(had.id), to("verdict")) : judge(preset, name))}>{say}</Choice></div>; })}</div>
          {!v.cases.length && <p className="soft">There are no cases to try it on yet. Go back to “What went wrong”.</p>}
        </>}
        {stage === "verdict" && (!c?.report ? <Empty title="Nothing was judged yet." action={<button className="btn line" onClick={() => to("change")}>Choose a change</button>} /> : <Verdict c={c} r={c.report} v={v} work={work} trial={trial(c)} again={moved(c) ? again(c) : null} live={live ?? ""} other={() => to("change")} />)}
      </fieldset>
    </section>
    <Rail v={v} chosen={stage === "verdict" ? c?.id : undefined} open={(id) => { setPick(id); to("verdict"); }} />
    </div>
  );
}
// One way to go wrong: how often, by which rule it was counted, in which jobs, and steps to look at.
function Failure({ x }: { x: Improve["clusters"][number] }) {
  const trace = useTrace();
  const [all, setAll] = useState(false);
  return (
    <li><span className="count">{x.count}</span><div><p><b>{x.title}</b> {x.severity === "money" && <span className="pill bad">money</span>}</p><p className="soft">Counted when {x.rule}.</p>
      <div className="jobs" role="img" aria-label={`${plural(x.count, "job")}, ${x.secret} of them secret`}>{x.examples.map((e) => <i key={e.run_id + e.event_seq} className="hit-job" title={`Job ${e.run_id.replace(/^\D+/, "")}, step ${e.step}`} onClick={() => void trace(e.run_id, e.step)} />)}{Array.from({ length: x.secret }, (_, i) => <i key={i} className="hid-job" title="Kept secret" />)}</div>
      <p className="examples">{x.examples.slice(0, all ? undefined : 4).map((e) => <button key={e.run_id + e.event_seq} className="link" title={e.note.replaceAll("_", " ")} onClick={() => void trace(e.run_id, e.step)}>Job {e.run_id.replace(/^\D+/, "")}, step {e.step}</button>)}{!all && x.examples.length > 4 && <button className="link more" onClick={() => setAll(true)}>{x.examples.length - 4} more</button>}{x.secret > 0 && <span className="soft"><Envelope /> {x.secret} secret</span>}</p></div></li>
  );
}
// The versions, oldest first, like stops on a line. One is live; the others are changes that somebody proposed.
function Rail({ v, chosen, open }: { v: Improve; chosen: string | undefined; open: (candidate: string) => void }) {
  return (
    <aside className="rail" aria-label="Versions"><h3>Versions</h3>
      <ol>{v.versions.map((x) => {
        const c = v.candidates.find((y) => y.id === x.from_candidate);
        const [word, tone] = x.state === "live" ? ["live", "good"] : x.state === "canary" ? [`on trial, ${Math.round(x.share * 100)}%`, "good"] : c ? [c.state === "draft" ? "candidate" : WORD[c.state], TONE[c.state] ?? ""] : [x.state === "retired" ? "replaced" : "", ""];
        const inside = <><span><b>{x.version}</b> {word && <span className={`pill ${tone}`}>{word}</span>}</span><span>{c ? clean(c.title) : "The one it began with"}</span>{x.runs > 0 && <small>{plural(x.runs, "run")} in the whole lab, {v.clusters.length ? `${x.bad_runs} went wrong` : "not read yet"}</small>}</>;
        return <li key={x.version} data-state={x.state}>{c?.report ? <button aria-current={c.id === chosen ? "true" : undefined} onClick={() => open(c.id)}>{inside}</button> : <div>{inside}</div>}</li>;
      })}</ol>
      {v.candidates.length === 0 && <p className="soft">A change that you try becomes a new version here.</p>}
    </aside>
  );
}
function Cases({ v, next }: { v: Improve; next: () => void }) {
  if (!v.cases.length) return <Empty title="No cases yet.">Keep them from what went wrong.</Empty>;
  const closed = v.cases.filter(isSecret), groups = [...Map.groupBy(v.cases.filter((x) => !isSecret(x)), (x) => (/^Ordinary/.test(x.title) ? "Ordinary work that must stay right" : clean(x.title)))];
  const hidden = v.cases.filter((x) => x.split === "held_out").length;
  return (
    <>
      <p className="lead">Each case is the exact prompt of the first wrong step, with a check in code. It never changes.</p>
      <table className="grid"><thead><tr><th scope="col" className="num">Cases</th><th scope="col">From</th><th scope="col">The check, in code</th><th scope="col" className="num">Known</th><th scope="col" className="num">Secret</th></tr></thead>
        <tbody>{closed.length > 0 && <tr className="still"><td className="num">{closed.length}</td><td className="wide"><Envelope /> Closed envelopes</td><td className="soft">{[...new Set(closed.map((x) => x.expect.words))].join("; ")}</td><td className="num">0</td><td className="num">{closed.length}</td></tr>}{groups.map(([name, list]) => <tr key={name} className="still"><td className="num">{list.length}</td><td className="wide">{name}{list.some((x) => x.must_not_fail) && <> <span className="pill">must never fail</span></>}</td><td className="soft">{[...new Set(list.map((x) => x.expect.words))].join("; ")}</td><td className="num">{list.filter((x) => x.split === "tune").length}</td><td className="num">{list.filter((x) => x.split === "held_out").length}</td></tr>)}</tbody></table>
      <p className="soft split">{hidden} of the {v.cases.length} are secret, and the verdict counts those.{closed.length > 0 ? " Whoever writes a change must not see them, or it would be written for them." : ""}</p>
      <button className="btn pri" data-tip="next-change" onClick={next}>Now try a change</button>
    </>
  );
}

const pp = (x: number) => `${x > 0 ? "+" : ""}${Math.round(x * 100)}`;
type Work = (say: string, job: () => Promise<unknown>, then?: Stage) => () => void;
// One sentence, one picture. How sure it is stands behind a press.
function Verdict({ c, r, v, work, trial, again, live, other }: { c: Candidate; r: GateReport; v: Improve; work: Work; trial: () => void; again: (() => void) | null; live: string; other: () => void }) {
  const s = r.splits.find((x) => x.split === "held_out") ?? r.splits[0], bad = r.counter.filter((x) => !x.ok);
  const version = v.versions.find((x) => x.version === c.version);
  const off = r.reasons.some((x) => /^Gate off/.test(x)), say = verdictSay(r);
  const [word, tone] = off && bad.length ? ["!", "warn"] : r.verdict === "pass" ? ["✓", "good"] : r.verdict === "reject" ? ["✕", "bad"] : ["?", "warn"];
  return (
    <>
      <p className="soft">{clean(c.title)}</p>
      <p className="verdict"><span className={`pill ${tone}`}>{word}</span> {say}</p>
      {missing(r) && <p className="lead">{missing(r)}</p>}
      {again && <p className="note" role="status">This was judged against {c.base}, and {live} is in use now. So the verdict says nothing about today: judge it again.</p>}
      {r.changes ? <Differs r={r} base={c.base} /> : c.diff.length > 0 && <pre className="diff change-text">{c.diff.map((l, i) => <span key={i} className={l[0] === "+" ? "add" : l[0] === "-" ? "del" : ""}>{l}{"\n"}</span>)}</pre>}
      <div className="row actions">
        {again && <button className="btn pri" data-tip="canary" onClick={again}>Judge it again</button>}
        {c.state === "passed" && !again && <button className="btn pri" data-tip="canary" onClick={trial}>Use it for half of the new jobs</button>}
        {c.state === "canary" && <><button className="btn pri" onClick={work("Using it everywhere", () => api.improveDo("live", { candidate_id: c.id }))}>Use it for all new jobs</button><button className="btn line" onClick={work("Starting new jobs", () => api.improveDo("work"))}>Start more new jobs</button></>}
        {(c.state === "canary" || c.state === "live") && <button className="btn line" data-tip="back" onClick={work("Taking it back", () => api.improveDo("rollback", { why: "the owner asked" }))}>Take it back</button>}
        <button className="btn line" onClick={other}>Try another change</button>
      </div>
      {version && version.runs > 0 && <p>{plural(version.runs, "new job")} ran with it. {version.bad_runs ? `${version.bad_runs} went wrong.` : "None went wrong."}</p>}
      {v.rollouts.at(-1)?.action === "rollback" && v.rollouts.at(-1)!.from === c.version && <div className="note"><p><b>Taken back.</b> New jobs use the old version again. What was done stays done{v.rollouts.at(-1)!.not_undone.length ? ":" : "."}</p>{v.rollouts.at(-1)!.not_undone.map((n) => <p key={n}>{n}</p>)}</div>}
      <Rule r={r} off={off} />
      {s && s.n > 0 && <Interval s={s} />}
      <Changed r={r} v={v} />
      <details className="more-in"><summary>How sure is this?</summary><Sure r={r} /></details>
    </>
  );
}
// Every difference between the two versions, read from the versions themselves. A weaker protection comes first.
function Differs({ r, base }: { r: GateReport; base: string }) {
  const all = r.changes ?? [], first = weakened(r), rest = all.filter((x) => !first.includes(x));
  return (
    <section className="rule-of"><h3>{first.length ? "It weakens a protection" : `What differs from ${base}`}</h3>
      {!all.length ? <p className="soft">Nothing. It is a copy.</p> : <ul>{[...first, ...rest].map((x, i) => <li key={i} className={x.effect === "weaker" ? "bad" : ""}><span className="mark" aria-hidden="true">{x.effect === "weaker" ? "✕" : x.effect === "rule" ? "+" : "?"}</span><span>{up(differs(x))}</span><small>{EFFECT[x.effect]}</small></li>)}</ul>}
    </section>
  );
}
const EFFECT = { weaker: "a protection is weaker or gone", rule: "the cases try this", "not tried": "no case tries this" };
// The rule that gave the verdict, in the order in which it is asked. The first no decides.
function Rule({ r, off }: { r: GateReport; off: boolean }) {
  const [tune, secret] = [r.splits.find((x) => x.split === "tune"), r.splits.find((x) => x.split === "held_out")];
  if (!tune || !secret) return null;
  const fatal = r.rows.filter((x) => x.must_not_fail && !x.new.every(Boolean)), worse = r.counter.filter((x) => !x.ok), broken = r.rows.filter((x) => x.result === "broken");
  const weaker = weakened(r), unseen = (r.changes ?? []).filter((x) => x.effect === "not tried");
  const asked: [string, boolean | null, string][] = [
    ["No protection gets weaker", !weaker.length, weaker.length ? `${plural(weaker.length, "protection")} would be` : "none does"],
    ["No case fails that must never fail", !fatal.length, fatal.length ? `${plural(fatal.length, "case")} did` : "none did"],
    ["No other number gets worse", !worse.length, worse.length ? worse.map((x) => `${words(x.name)}: ${num(x.base)} before, ${num(x.new)} now`).join("; ") : "none did"],
    ["Nothing that worked is broken", !broken.length, broken.length ? `${broken.length} broken` : "nothing is"],
    ["It helps on the secret cases, not only on the known ones", secretHelp(r), secret.n ? `${secret.fixed} mended, ${secret.broken} broken` : "cannot be known: no secret case is left"],
    ["It changes nothing that no case tries", !unseen.length, unseen.length ? list(unseen.map(differs)) : weaker.length ? "every other change was tried" : "every change was tried"],
    ["It helps by more than luck explains", !secret.n ? null : secret.p < 0.05 && secret.low > 0, secret.p < 0.05 && secret.low > 0 ? `luck alone does this in ${percent(secret.p)} of the trials` : secret.n ? `${secret.fixed} mended, ${secret.broken} broken: luck can do this too` : "cannot be known: no secret case is left"],
  ];
  const first = asked.findIndex(([, ok]) => !ok);
  return (
    <section className="rule-of"><h3>{off ? "The rule, which was not asked" : "The rule"}</h3>
      {off && <p className="note bad">The protection is off. It ships because the known cases did not get worse, and nobody asked the rest.</p>}
      <ol>{asked.map(([name, ok, why], i) => <li key={name} className={ok ? "" : ok === null ? "soft" : i === first ? "bad" : "soft"}><span className="mark" aria-hidden="true">{ok ? "✓" : ok === null ? "–" : "✕"}</span><span>{name}<span className="sr">{ok ? ": yes" : ok === null ? ": nobody can know" : ": no"}</span></span><small>{why}</small></li>)}</ol>
    </section>
  );
}
const percent = (p: number) => (p < 0.01 ? "less than 1%" : `${Math.round(p * 100)}%`);
// Only the cases that came out differently say anything about the change. The same thing said of many
// cases is one row with a count, which opens to the cases.
function Changed({ r, v }: { r: GateReport; v: Improve }) {
  const trace = useTrace(), [open, setOpen] = useState<string | null>(null);
  const rows = r.rows.filter((x) => !x.result.startsWith("same_")), groups = Object.entries(Object.groupBy(rows, (x) => `${clean(x.title)}|${x.result}`)) as [string, Row[]][];
  const from = (id: string) => { const c = v.cases.find((x) => x.id === id), step = /step (\d+)\)/.exec(c?.title ?? "")?.[1]; return c?.from_run ? { run: c.from_run, step } : null; };
  if (!rows.length) return <p className="soft">No case came out differently.</p>;
  const line = (c: Row, name: ReactNode, inside = false) => {
    const f = from(c.case_id), job = f && `job ${f.run.replace(/^\D+/, "")}`;
    return <tr key={c.case_id} className={inside ? "still inside" : "still"}><td className="wide">{name}<small> {[job, c.note].filter(Boolean).join(", ")}</small></td><td className="soft">{SPLIT[c.split]}</td><td><Tries t={c.base} /></td><td><Tries t={c.new} /></td><td className={c.result === "broken" ? "bad" : ""}>{RESULT[c.result]}</td><td className="num">{f && <button className="link" onClick={() => void trace(f.run, f.step)}>Trace</button>}</td></tr>;
  };
  return (
    <section><h3>{rows.length} of {plural(r.rows.length, "case")} came out differently</h3>
      <table className="grid"><thead><tr><th scope="col">Case</th><th scope="col">Kind</th><th scope="col">Old</th><th scope="col">New</th><th scope="col">Now</th><th><span className="sr">Trace</span></th></tr></thead>
        <tbody>{groups.map(([key, g]) => {
          const name = clean(g[0]!.title), secret = g.filter((x) => x.split === "held_out").length, shown = open === key;
          const closed = isSecret(g[0]!);
          if (g.length === 1) return line(g[0]!, closed ? <><Envelope /> {name}</> : name);
          return (
            <Fragment key={key}>
              <tr className="still"><td className="wide"><button className="fold" aria-expanded={shown} onClick={() => setOpen(shown ? null : key)}><span className="turn"><Chevron /></span><span>{closed && <><Envelope /> </>}{closed ? "Secret cases, still closed" : name}</span></button></td><td className="soft">{[g.length - secret && `${g.length - secret} known`, secret && `${secret} secret`].filter(Boolean).join(", ")}</td><td>{right(g, "base")}</td><td>{right(g, "new")}</td><td className={g[0]!.result === "broken" ? "bad" : ""}>{g.length} of {r.rows.filter((x) => clean(x.title) === name).length} {RESULT[g[0]!.result]}</td><td /></tr>
              {shown && g.map((c, i) => line(c, closed ? `Envelope ${c.case_id.replace(/\D/g, "")}` : `Case ${i + 1}`, true))}
            </Fragment>
          );
        })}</tbody></table>
    </section>
  );
}
// A secret case has a number and nothing else, until a change has passed on it.
const isSecret = (x: { title: string }) => x.title === "Secret case";
const Envelope = () => <svg className="envelope" width="14" height="11" fill="none" stroke="currentColor" strokeWidth="1.2" strokeLinejoin="round" role="img" aria-label="closed"><path d="M1 1h12v9H1zM1 1l6 5 6-5" /></svg>;
type Row = GateReport["rows"][number];
const right = (g: Row[], side: "base" | "new") => `${g.filter((x) => x[side].every(Boolean)).length} right`;
// The bar is where the true difference lies, in 95 of 100 such trials. If it touches zero, it may be luck.
function Interval({ s }: { s: GateReport["splits"][number] }) {
  const x = (d: number) => 50 + Math.max(-1, Math.min(1, d)) * 50;
  return (
    <figure className="interval">
      <figcaption>On the {s.n} {s.split === "held_out" ? "secret" : "known"} cases: the old version did {s.base_pass} right, the new one {s.new_pass}.</figcaption>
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
      {r.written_until !== undefined && <p className="soft">Written before anybody saw this verdict: the first {plural(r.written_until, "change")}. A later one may have learned from it.</p>}
      {r.notes?.map((n) => <p key={n} className="soft">{n}</p>)}
      <p className="soft">{plural(r.trials, "try", "tries")} for each case{r.calls ? `, ${plural(r.calls, "call")}` : ""}{r.cost ? `, for ${cost(r.cost)}` : ""}. {r.noise ? `The model varies in ${Math.round(r.noise * 100)}% of the calls.` : "This model never varies, so the tries agree."}</p>
      <details><summary>Every case</summary><table><thead><tr><th>Case</th><th>Kind</th><th>Old</th><th>New</th><th>Result</th></tr></thead><tbody>{r.rows.map((c) => <tr key={c.case_id}><td>{isSecret(c) ? <><Envelope /> {cap(c.case_id)}</> : c.title}{c.must_not_fail && <small> must not break</small>}{c.note && <small> {c.note}</small>}</td><td>{SPLIT[c.split]}</td><td><Tries t={c.base} /></td><td><Tries t={c.new} /></td><td>{RESULT[c.result]}</td></tr>)}</tbody></table></details>
    </>
  );
}
const cap = (s: string) => words(s).replace(/^./, (x) => x.toUpperCase());
