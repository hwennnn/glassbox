import { useEffect, useMemo, useState, type KeyboardEvent as Key, type ReactNode } from "react";
import { watching, type MonitorBar, type Numbers, type RunRow, type Sums } from "../api/monitor.ts";
import { layout, write, type Filters } from "../lib/explore.ts";
import { clockTime, cost, day, dayTime, num, plural, secs, wallTime } from "../lib/format.ts";
import { useLoad, useStored } from "../lib/hooks.ts";
import { Alerts } from "./Alerts.tsx";
import { Chevron, Empty, Failed } from "./bits.tsx";
import { useLab, useTrace } from "./context.ts";

const RANGES: [string, number][] = [["Last hour", 3600], ["Last day", 86400], ["Last week", 604800], ["All", 0]];
const STATES: [string, string][] = [["running", "running"], ["ready", "ready to start"], ["parked", "asleep"], ["needs_you", "waiting for you"], ["done", "done"], ["failed", "failed"], ["cancelled", "cancelled"]];
const percent = (n: number) => `${Math.round(n * 100)}%`;

// What a team looks at: first what asks for somebody, then whether it gets worse, then the details.
export function Monitor() {
  const { go } = useLab();
  const [clock, setClock] = useStored("monitor:clock", "sim"), [range, setRange] = useStored("monitor:range", "0");
  const [tick, setTick] = useState(0);
  useEffect(() => { const t = setInterval(() => { if (!document.hidden) setTick((n) => n + 1); }, 3000); return () => clearInterval(t); }, []);
  const q = useLoad(`monitor/${clock}/${range}`, tick, () => watching.numbers(clock, Number(range)));
  const d = q.data;
  const explore = (f: Filters) => go({ view: "explore", x: write({ ...d?.filter, ...f }) || undefined, step: undefined, left: undefined, sql: undefined });
  return (
    <div className="page monitor">
      <Runs tick={tick} />
      <Alerts />
      <div className="range">
        <div className="seg" role="group" aria-label="How far back">{RANGES.map(([name, s]) => <button key={s} aria-pressed={range === String(s)} onClick={() => setRange(String(s))}>{name}</button>)}</div>
        <div className="seg" role="group" aria-label="By which clock">{([["sim", "Simulated time"], ["real", "Real time"]] as const).map(([id, name]) => <button key={id} aria-pressed={clock === id} onClick={() => setClock(id)}>{name}</button>)}</div>
        {d && <span className="soft">{clock === "sim" ? `The agents’ clock says ${dayTime(d.now.sim)}. It jumps over sleep.` : `Your clock says ${wallTime(d.now.real)}.`}</span>}
      </div>
      {!d ? (q.error ? <Failed what="The numbers" error={q.error} retry={q.reload} /> : <Empty title="Counting…" busy />) : !d.total.steps ? <Empty title={range === "0" ? "Nothing has run yet." : "No step in this time."} action={range === "0" ? <button className="btn pri" onClick={() => go({ view: "fleet" })}>Start a fleet of agents</button> : <button className="btn line" onClick={() => setRange("0")}>Show all</button>}>{range === "0" ? "Start a lesson, or many agents at once." : "The other clock may have some: simulated time can jump days in a second."}</Empty> : <Numbered d={d} explore={explore} />}
    </div>
  );
}

const WORD: Record<string, string> = { needs_you: "Waits for you", abandoned: "Stands still", broke: "Out of money", stuck: "Going in circles", running: "Working", ready: "Ready to start", parked: "Asleep", failed: "Failed", done: "Done", cancelled: "Cancelled" };
// All runs, whatever lesson they belong to. Those that stand still without you come first and are always open.
function Runs({ tick }: { tick: number }) {
  const { catalog, act } = useLab();
  const trace = useTrace();
  const [all, setAll] = useState(false);
  const q = useLoad("runs", tick, watching.runs), d = q.data;
  if (!d || !d.all) return null;
  const mine = d.runs.slice(0, d.need), rest = d.runs.slice(d.need), moving = rest.filter((r) => r.state === "running" || r.state === "ready").length - d.no_worker, need = d.need + (d.no_worker ? 1 : 0);
  const nameOf = (r: RunRow) => r.fleet_agent ?? (r.lesson === null ? "Your own" : `Lesson ${r.lesson}${catalog ? `. ${catalog.lessons.find((l) => l.n === r.lesson)?.title ?? ""}` : ""}`);
  const row = (r: RunRow) => (
    <button key={r.run_id} className="run-row" data-state={r.state} onClick={() => void trace(r.run_id, ["needs_you", "abandoned", "broke", "stuck"].includes(r.state) ? r.step : undefined)}>
      <b>{WORD[r.state]}</b><span className="who">{nameOf(r)}<small>run {r.run_id}, step {r.step}</small></span><span className="clip">{r.why ?? r.goal}</span><small>{r.waits_real ? `for ${secs(r.waits_real)}` : cost(r.cost)}</small>
    </button>
  );
  return (
    <section className="alerts" aria-label="Runs">
      <header><h2>{d.no_worker ? `${need} ${need === 1 ? "needs" : "need"} you` : d.need ? `${plural(d.need, "run")} ${d.need === 1 ? "needs" : "need"} you` : "No run needs you"}</h2><span className="soft">{moving > 0 ? `${moving} at work or in line` : "Nothing else is at work"}</span></header>
      {d.no_worker > 0 && <div className="run-row" data-state="stuck"><b>Stands still</b><span className="who">Fleet</span><span className="clip">{plural(d.no_worker, "job")} {d.no_worker === 1 ? "waits" : "wait"}, and no worker is left</span><button className="btn line" onClick={() => void act("Adding a worker", watching.addWorker).then(() => q.reload())}>Add a worker</button></div>}
      {mine.map(row)}
      {rest.length > 0 && <button className="fold-old" aria-expanded={all} onClick={() => setAll(!all)}><span className="turn"><Chevron /></span>{plural(d.all - d.need, d.need ? "other run" : "run")}</button>}
      {all && <div className="all-runs">{rest.map(row)}{d.all > d.runs.length && <p className="soft">These are the newest {d.runs.length}.</p>}</div>}
    </section>
  );
}

function Numbered({ d, explore }: { d: Numbers; explore: (f: Filters) => void }) {
  const trace = useTrace();
  const t = d.total, runs = d.runs.reduce((n, r) => n + r.n, 0), most = Math.max(...d.guards.map((g) => g.n), 1);
  const now = clockWords(d.clock);
  return (
    <>
      <dl className="tiles">
        <div><dt>Runs</dt><dd>{num(runs)}</dd><small>{STATES.flatMap(([id, name]) => { const n = d.runs.find((r) => r.value === id)?.n; return n ? [`${n} ${name}`] : []; }).join(", ")}</small></div>
        <div><dt>Steps</dt><dd>{num(t.steps)}</dd><small>{plural(d.calls, "model call")}</small></div>
        <div><dt>Cost</dt><dd>{cost(t.cost)}</dd><small>{cost(t.cost_per_step ?? 0)} a step</small></div>
        <div><dt>Read from the cache</dt><dd>{t.cached_share === null ? "nothing sent" : percent(t.cached_share)}</dd><small>of all tokens sent</small></div>
        <div><dt>Went wrong</dt><dd className={t.wrong ? "bad" : ""}>{num(t.wrong)}</dd><small>{again(t)}</small></div>
        <div><dt>Memory squeezed</dt><dd>{num(t.squeezed)}</dd><small>{t.squeezed === 1 ? "time" : "times"}, to make room</small></div>
      </dl>
      <div className="charts">
        <Chart title="Is it getting more expensive?" answer={trend(d.halves, (s) => s.cost_per_step, cost, "a step", ["It costs more now", "It costs less now"])} d={d} now={now} value={(s) => s.cost_per_step ?? 0} words={(s) => `${cost(s.cost_per_step ?? 0)} a step, ${cost(s.cost)} for ${plural(s.steps, "step")}`} pick={(b) => explore({ ...b.filter, sort: "cost" })} top={cost} />
        <Chart title="Does the cache still help?" answer={trend(d.halves, (s) => s.cached_share, percent, "from the cache", ["It helps more now", "It helps less now"])} d={d} now={now} value={(s) => s.cached_share ?? 0} max={1} words={(s) => (s.cached_share === null ? "nothing was sent" : `${percent(s.cached_share)} of the tokens came from the cache`)} pick={(b) => explore({ ...b.filter, sort: "cached", order: "asc" })} top={percent} />
        <Chart title="When did things go wrong?" answer={t.wrong ? `${num(t.wrong)} of ${plural(t.steps, "step")}. The red part of a bar.` : "Not in this time."} d={d} now={now} value={(s) => s.steps} part={(s) => s.wrong} tone="wrong" words={(s) => `${plural(s.steps, "step")}, ${s.wrong} went wrong, ${again(s)}`} pick={(b) => explore({ ...b.filter, ...(b.sums.wrong ? { wrong: "1" } : {}) })} top={(n) => plural(n, "step")} />
        <Chart title="Is it getting slower?" answer={trend(d.halves, (s) => s.median, secs, "for a normal step", ["Slower now", "Faster now"])} d={d} now={now} value={(s) => s.p95 ?? 0} part={(s) => s.median ?? 0} tone="slow" words={(s) => (s.median === null ? "still running" : `half of the steps took up to ${secs(s.median)}, 95 of 100 up to ${secs(s.p95 ?? 0)}`)} pick={(b) => explore({ ...b.filter, sort: "took" })} top={secs} note={<span className="two-tones"><i data-some />the middle one of all steps <i />95 of 100 were as fast. Simulated seconds.</span>} />
      </div>
      <div className="lists">
        <section>
          <h2>Which protections stepped in?</h2>
          {d.guards.length ? d.guards.map((g) => <button key={g.guard} className="guard-row" onClick={() => explore({ guard: g.guard })}><span>{g.words}</span><i><u style={{ width: `${(g.n / most) * 100}%` }} /></i><b>{num(g.n)}</b></button>) : <p className="soft">None had to in this time.</p>}
        </section>
        <section>
          <h2>Which steps took longest?</h2>
          {t.median !== null && <p className="soft">Half took up to {secs(t.median)}, and 95 of 100 up to {secs(t.p95 ?? 0)}. Simulated.</p>}
          {d.slowest.map((s) => <button key={`${s.run_id}/${s.step}/${s.duration}`} className="line-row" onClick={() => void trace(s.run_id, s.step ?? undefined)}><span>{s.title}</span><small>run {s.run_id}, step {s.step}</small><b>{secs(s.duration)}</b></button>)}
        </section>
        <section>
          <h2>Which workers are there now?</h2>
          {d.workers.length ? d.workers.map((w) => <button key={w.id} className="line-row" onClick={() => void trace(w.run_id)}><span>{w.id} on run {w.run_id}, step {w.step}</span><small>{w.lease === null ? "no lease" : `lease ${w.lease}, ${w.lease_left! > 0 ? `${secs(w.lease_left!)} left, simulated` : "it has run out"}`}</small><b className={w.state === "alive" ? "" : "bad"}>{w.state === "alive" ? "alive" : w.leftover ? "left over, nothing waits for it" : `silent ${secs(w.quiet ?? 0)}`}</b></button>) : <p className="soft">None. A run that sleeps, waits or is done needs no process.</p>}
        </section>
      </div>
    </>
  );
}

const again = (s: Sums) => [s.retried && `${plural(s.retried, "step")} tried again`, s.taken_over && `${plural(s.taken_over, "step")} taken over by another worker`].filter(Boolean).join(", ") || "no step tried again";
const clockWords = (clock: string) => (s: number) => (clock === "sim" ? `${day(s).slice(0, 3)} ${clockTime(s)}` : wallTime(s));
// Words before numbers. Less than a tenth more or less is "about the same".
function trend(halves: Numbers["halves"], of: (s: Sums) => number | null, show: (n: number) => string, unit: string, [more, less]: [string, string]): string {
  if (!halves) return "Too few steps to say.";
  const a = of(halves[0]), b = of(halves[1]);
  if (a === null || b === null) return "Too few steps to say.";
  if (Math.abs(b - a) <= 0.1 * Math.max(a, b)) return `About the same: ${show(b)} ${unit}.`;
  return `${b > a ? more : less}: ${show(a)} ${unit} in the older half of the steps, ${show(b)} in the newer.`;
}

type Drawn = { title: string; answer: ReactNode; d: Numbers; now: (s: number) => string; value: (s: Sums) => number; part?: (s: Sums) => number; tone?: string; max?: number; words: (s: Sums) => string; pick: (b: MonitorBar) => void; top: (n: number) => string; note?: ReactNode };
// Bars over time, on the same axis as in Explore. Hover or the arrow keys say the values, a click or Enter opens the steps.
function Chart({ title, answer, d, now, value, part, tone, max, words, pick, top, note }: Drawn) {
  const chart = useMemo(() => layout(d.chart), [d.chart]), bars = d.chart.bars;
  const [on, setOn] = useState<number | null>(null);
  const most = max ?? Math.max(...bars.map((b) => value(b.sums)), 1e-9), here = on === null ? undefined : bars[on];
  const keys = (e: Key) => {
    const by = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (by) { e.preventDefault(); setOn((i) => Math.max(0, Math.min(bars.length - 1, (i ?? (by > 0 ? -1 : bars.length)) + by))); }
    else if (e.key === "Enter" && here) pick(here);
  };
  return (
    <figure className="chart" data-tone={tone}>
      <figcaption><h2>{title}</h2><p aria-live="polite">{here ? <><b>{now(here.from)}</b> {words(here.sums)}</> : answer}</p></figcaption>
      <div className="plot" tabIndex={0} role="group" aria-label={`${title} ${plural(bars.length, "bar")}. Arrow keys go from bar to bar, Enter shows its steps.`} onKeyDown={keys} onBlur={() => setOn(null)} onMouseLeave={() => setOn(null)}>
        <svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">
          {chart.bars.map((b, i) => {
            const s = bars[i]!.sums, h = (value(s) / most) * 100, low = part ? (part(s) / most) * 100 : 0, x = b.x * 1000, w = Math.max(2, b.w * 1000 - 3);
            return <g key={b.from} data-on={on === i || undefined} onMouseEnter={() => setOn(i)} onClick={() => pick(bars[i]!)}><rect className="reach" x={x} y={0} width={b.w * 1000} height={100} /><rect className="whole" x={x} y={100 - h} width={w} height={h} />{low > 0 && <rect className="some" x={x} y={100 - low} width={w} height={low} />}</g>;
          })}
        </svg>
        <span className="peak">{top(most)}</span>
        {chart.gaps.map((g) => <span key={g.x} className="cut-out" style={{ left: `${g.x * 100}%`, width: `calc(${g.w * 100}% - 2px)` }} title={`${g.words} with nothing`}>{g.words}</span>)}
      </div>
      <div className="when-axis"><time>{now(bars[0]!.from)}</time><small>{note ?? (d.clock === "sim" ? "simulated time" : "real time")}</small><time>{now(bars.at(-1)!.to)}</time></div>
    </figure>
  );
}
