import { useEffect, useState } from "react";
import { watching, type Block, type FleetPage } from "../api/monitor.ts";
import { plural, secs, wallTime } from "../lib/format.ts";
import { useLoad } from "../lib/hooks.ts";
import { Empty, Failed, Switch } from "./bits.tsx";
import { useLab, useTrace } from "./context.ts";

type Running = Extract<FleetPage, { places: unknown }>;
const GREEDY = "Greedy";
const greedyJobs = (agents: number) => Math.max(6, Math.floor((agents * 2) / 3)); // as in lab/monitor/fleet.py
const short = (agent: string) => (agent === GREEDY ? "G" : agent.replace("Agent ", ""));

// Many agents on a few workers. One lane for each worker, one block for each job it had in its hands.
export function Fleet() {
  const { act } = useLab();
  const [tick, setTick] = useState(0);
  const q = useLoad("fleet", tick, watching.fleet);
  const d = q.data, busy = !!d?.fleet && d.busy;
  useEffect(() => { const t = setInterval(() => { if (!document.hidden) setTick((n) => n + 1); }, busy ? 500 : 3000); return () => clearInterval(t); }, [busy]);
  const does = (say: string, work: () => Promise<unknown>) => void act(say, work).then(() => q.reload());
  if (!d) return q.error ? <Failed what="The fleet" error={q.error} retry={q.reload} /> : <Empty title="Reading the fleet…" busy />;
  return (
    <div className="page fleet">
      <Start d={d} busy={busy} does={does} />
      {!d.fleet ? <Empty title="No fleet has run yet.">A job is four small payments. There are fewer workers than jobs, so somebody has to wait. Press Start, and then kill a worker.</Empty> : <Now d={d} does={does} />}
    </div>
  );
}

function Start({ d, busy, does }: { d: FleetPage; busy: boolean; does: (say: string, work: () => Promise<unknown>) => void }) {
  const [agents, setAgents] = useState(d.fleet?.agents ?? 12), [workers, setWorkers] = useState(3), [greedy, setGreedy] = useState(d.fleet ? !!d.fleet.greedy : true), [limit, setLimit] = useState(d.fleet ? !!d.fleet.at_most : false);
  const flip = (on: boolean) => { setLimit(on); if (busy) does("Changing the limit", () => watching.limit(on ? 1 : 0)); };
  return (
    <div className="fleet-bar">
      <label>Agents <input type="range" min={5} max={30} value={agents} disabled={busy} onChange={(e) => setAgents(Number(e.target.value))} /><b>{agents}</b></label>
      <label>Workers <input type="range" min={1} max={d.most} value={workers} disabled={busy} onChange={(e) => setWorkers(Number(e.target.value))} /><b>{workers}</b></label>
      {!busy && <Switch on={greedy} set={setGreedy}>One is greedy</Switch>}
      <Switch on={limit} set={flip}>One job of an agent at a time</Switch>
      {!busy && <span className="soft">{greedy ? `${plural(agents - 1, "agent")} with one job each, and one greedy agent with ${greedyJobs(agents)}: ${agents - 1 + greedyJobs(agents)} jobs.` : `${plural(agents, "agent")} with one job each.`}</span>}
      <span className="grow" />
      {busy ? <button className="btn line" onClick={() => does("Stopping the fleet", watching.stopFleet)}>Stop</button> : <button className="btn pri" onClick={() => does("Starting the fleet", () => watching.startFleet(agents, workers, greedy, limit ? 1 : 0))}>Start {agents} agents</button>}
    </div>
  );
}

function Now({ d, does }: { d: Running; does: (say: string, work: () => Promise<unknown>) => void }) {
  const over = d.jobs.filter((j) => ["done", "failed", "cancelled"].includes(j.state)).length, done = d.jobs.filter((j) => j.state === "done").length;
  const others = d.agents.filter((a) => a.agent !== GREEDY && a.wait !== null), waits = others.map((a) => a.wait!);
  const mean = waits.reduce((n, w) => n + w, 0) / (waits.length || 1), most = Math.max(...waits, 0), longest = Math.max(...d.agents.map((a) => a.wait ?? 0), 1);
  const stopped = !d.busy && d.jobs.some((j) => j.state === "cancelled");
  const up = d.places.filter((p) => !p.to_real).length;
  return (
    <>
      <p className="fleet-says" role="status"><b>{d.busy ? (up ? `${plural(d.jobs.length - over, "job")} to go, ${plural(up, "worker")}` : "No worker is left, so nothing moves. Add one") : `${stopped ? "Stopped" : "Done"}: ${done} of ${plural(d.jobs.length, "job")}`}</b><span>{stopped ? `${plural(d.agents.filter((a) => a.wait === null).length, "agent")} never began, so this run says nothing about waiting.` : <>{d.fleet.greedy ? "The others" : "The agents"} waited {secs(mean)} on average and {secs(most)} at most, in real time.</>}</span></p>
      <Lanes d={d} does={does} />
      <div className="lists">
        <section>
          <h2>Who had to wait?</h2>
          <p className="soft">Real time until the first job of each agent began, in the order they came.</p>
          {d.agents.map((a) => <div key={a.agent} className="wait-row" data-greedy={a.agent === GREEDY || undefined}><span>{a.agent}{a.jobs > 1 && <small> {a.done} of {a.jobs} jobs done</small>}</span><i><u style={{ width: `${((a.wait ?? 0) / longest) * 100}%` }} /></i><b>{a.wait === null ? "never began" : `${secs(a.wait)}${a.waits ? "…" : ""}`}</b></div>)}
        </section>
        <section>
          <h2>Does the limit help?</h2>
          <p className="soft">Your last fleets. Start the same one with the limit and without it, and kill nobody: fewer workers make everybody wait.</p>
          <table className="grid"><thead><tr><th scope="col">Started</th><th scope="col">Limit</th><th scope="col" className="num">Agents</th><th scope="col" className="num">Workers at once</th><th scope="col" className="num">Others waited</th><th scope="col" className="num">At most</th></tr></thead>
            <tbody>{d.earlier.map((e) => <tr key={e.session_id}><td className="when">{wallTime(e.at_real)}</td><td>{e.at_most ? "one job each" : "none"}{e.greedy ? "" : ", nobody greedy"}</td><td className="num">{e.agents}</td><td className="num">{e.workers}{e.killed ? `, ${e.killed} killed` : ""}{e.added ? `, ${e.added} added` : ""}</td><td className="num">{e.mean === null ? (e.stopped ? "stopped early" : "") : secs(e.mean)}</td><td className="num">{e.longest === null ? "" : secs(e.longest)}{e.whole || e.stopped ? "" : ", not all done"}</td></tr>)}</tbody>
          </table>
        </section>
      </div>
    </>
  );
}

function Lanes({ d, does }: { d: Running; does: (say: string, work: () => Promise<unknown>) => void }) {
  const trace = useTrace();
  const [on, setOn] = useState<Block | null>(null);
  const agentOf = new Map(d.jobs.map((j) => [j.id, j.agent]));
  const from = d.fleet.at_real, long = Math.max(d.until - from, 10), x = (t: number) => ((t - from) / long) * 100;
  const blocks = d.blocks.filter((b) => b.begin !== null), lane = (b: Block) => d.places.findIndex((p) => p.n === b.place);
  const killed = (b: Block) => /killed/.test(b.note ?? ""), n = d.places.length;
  // A job that lost its worker goes on in another lane. The line between the two blocks is the lease on its way.
  const moves = blocks.filter((b) => killed(b) && b.end).flatMap((a) => { const b = blocks.find((c) => c.run_id === a.run_id && c.begin! > a.begin!); return b ? [{ a, b }] : []; });
  const say = (b: Block) => `${agentOf.get(b.run_id)}, run ${b.run_id}, in the hands of worker ${b.place} for ${secs((b.end ?? d.until) - b.begin!)}${killed(b) ? ". Then the worker was killed" : b.end ? "" : ", still at work"}`;
  const step = [1, 2, 5, 10, 20, 30, 60, 120, 300, 600].find((s) => long / s <= 8) ?? 1200;
  return (
    <figure className="fleet-lanes">
      <figcaption><h2>Who works for whom?</h2><p aria-live="polite">{on ? say(on) : moves.length ? "A line shows a job that lost its worker, and who took it over once the lease had run out." : "Each block is one job. Kill a worker and watch its job move."}</p>{d.busy && d.places.filter((p) => !p.to_real).length < d.most && <button className="btn line" onClick={() => does("Adding a worker", watching.addWorker)}>Add a worker</button>}</figcaption>
      <div className="lane-names">{d.places.map((p) => <div key={p.n} data-dead={p.to_real ? "" : undefined}><span>Worker {p.n}</span>{p.to_real ? <small className="bad">killed</small> : d.busy && <button className="btn line" onClick={() => does("Killing the worker", () => watching.killWorker(p.n))} aria-label={`Kill worker ${p.n}`}>Kill</button>}</div>)}</div>
      <div className="lane-box" onMouseLeave={() => setOn(null)}>
        {d.places.map((p) => <div key={p.n} className="place"><i style={{ left: `${x(p.from_real)}%`, right: `${100 - x(Math.min(p.to_real ?? d.until, d.until))}%` }} /></div>)}
        {blocks.map((b) => <button key={b.worker} className="job" data-greedy={agentOf.get(b.run_id) === GREEDY || undefined} data-killed={killed(b) || undefined} data-dim={(on && on.run_id !== b.run_id) || undefined} aria-label={say(b)} onMouseEnter={() => setOn(b)} onFocus={() => setOn(b)} onClick={() => void trace(b.run_id)} style={{ top: lane(b) * 38 + 6, left: `${x(b.begin!)}%`, width: `max(3px, calc(${x(b.end ?? d.until) - x(b.begin!)}% - 2px))` }}>{short(agentOf.get(b.run_id) ?? "")}</button>)}
        <svg viewBox={`0 0 100 ${n * 38}`} preserveAspectRatio="none" aria-hidden="true">{moves.map(({ a, b }) => <path key={b.worker} d={`M${x(a.end!)} ${lane(a) * 38 + 19}L${x(b.begin!)} ${lane(b) * 38 + 19}`} />)}</svg>
        <div className="when-axis">{Array.from({ length: Math.floor(long / step) + 1 }, (_, i) => <time key={i} style={{ left: `${((i * step) / long) * 100}%` }}>{secs(i * step)}</time>)}</div>
      </div>
      <p className="keys-of"><span><i data-greedy />the greedy agent</span><span><i />all others, by number</span><span><i data-killed />its worker was killed</span><span>Real time</span></p>
    </figure>
  );
}
