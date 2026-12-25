import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client.ts";
import type { StepSummary } from "../api/types.ts";
import { buildAxis, buildBars, buildItems, MARKS, runWord, seqAt, tokensSent, xOf, kindOf, GAP, type Filter, type Item } from "../lib/derive.ts";
import { clockTime, cost, day, dayTime, num, plural, span } from "../lib/format.ts";
import { Empty } from "./bits.tsx";
import { useLab } from "./context.ts";
import { StepView } from "./StepView.tsx";

export function Trace() {
  const { snap, route, run, go } = useLab();
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const [only, setOnly] = useState(false);
  const steps = useMemo(() => Object.fromEntries(Object.entries(snap.runs).map(([id, r]) => [id, r.steps])), [snap.runs]);
  const runs = snap.session!.runs;
  const focus = only && runs.length > 1 ? (run?.run.id ?? null) : null;
  const items = useMemo(() => buildItems(snap.events, steps, focus, filter, search), [snap.events, steps, focus, filter, search]);
  const tokens = useMemo(() => tokensSent(snap.events), [snap.events]);
  const open = route.step && run ? Number(route.step) : null;
  const parent = run?.run.parent_run_id;
  return (
    <div className="trace">
      <Overview steps={steps} />
      <div className="bar">
        <label><span className="sr">Search the trace</span><input id="search" type="search" placeholder="Search" value={search} onChange={(e) => setSearch(e.target.value)} /></label>
        <label><span className="sr">Show</span>
          <select value={filter} onChange={(e) => setFilter(e.target.value as Filter)}>
            <option value="all">Everything</option><option value="trouble">Trouble</option><option value="waits">Waits and sleep</option><option value="compaction">Compaction</option><option value="world">Changed or asked the world</option><option value="raw">Raw events</option>
          </select>
        </label>
        {runs.length > 1 && (
          <label><span className="sr">Run</span>
            <select value={only ? run?.run.id : ""} onChange={(e) => { setOnly(!!e.target.value); if (e.target.value) go({ run: e.target.value, step: undefined }); }}>
              <option value="">All {runs.length} runs</option>
              {runs.map((r) => <option key={r.id} value={r.id}>{r.id}{r.parent_run_id ? `, fork at step ${r.forked_at_step}` : ""}, {runWord(r).toLowerCase()}</option>)}
            </select>
          </label>
        )}
        <Replay />
        {parent && <button onClick={() => go({ cmp: parent, step: undefined })}>Compare with {parent}</button>}
        <span className="grow" />
        <Live shown={items.length} />
      </div>
      <div className={open ? "split" : "split closed"}>
        <List items={items} tokens={tokens} slim={!!open} many={!focus && runs.length > 1} filtered={filter !== "all" || !!search} />
        {open && run && <StepView key={run.run.id} runId={run.run.id} step={open} />}
      </div>
    </div>
  );
}

// Replay reads the journal and checks it. It is not a second run.
function Replay() {
  const { run, act } = useLab();
  const [said, setSaid] = useState<{ run: string; text: string; ok: boolean } | null>(null);
  const id = run?.run.id;
  if (!id || !run.steps.length) return null;
  const go = () => void act("The replay", async () => { const r = await api.replay(id); setSaid({ run: id, ok: r.ok, text: r.ok ? `Same state at ${r.checkpoints.same} of ${r.checkpoints.of} checkpoints, same bytes in ${r.prompts.same} of ${r.prompts.of} prompts. No call was made.` : r.differences.join(" ") }); });
  return <><button title="Read the journal again and check that it gives the same state and the same prompts. Calls no model and no service." onClick={go}>Check by replay</button>{said?.run === id && <span role="status" className={said.ok ? "dim" : "warnt"}>{said.ok ? "✓" : "✕"} {said.text}</span>}</>;
}

function Live({ shown }: { shown: number }) {
  const { at, atSim, setAt, snap } = useLab();
  if (at === null) return <span className="dim">{plural(shown, "row")}, following live</span>;
  return <><span className="tag warn">Looking back: {dayTime(atSim ?? 0)}, event {at} of {snap.events.at(-1)?.seq}</span> <button className="main" onClick={() => setAt(null)}>Follow live</button></>;
}

// The whole session on one line per worker. The pointer or the arrow keys move the point in time you look at.
function Overview({ steps }: { steps: Record<string, StepSummary[]> }) {
  const { snap, at, setAt, run, route, openStep } = useLab();
  const { events } = snap;
  const axis = useMemo(() => buildAxis(events), [events]);
  const bars = useMemo(() => buildBars(events), [events]);
  const box = useRef<HTMLDivElement>(null);
  const forks = snap.session!.runs.length > 1;
  const lanes = useMemo(() => { const m = new Map<string, { run: string; worker: string }>(); for (const b of bars) m.set(`${b.run_id}/${b.worker}`, { run: b.run_id, worker: b.worker }); return [...m.values()]; }, [bars]);
  const gaps = useMemo(() => events.flatMap((e, i) => { const p = events[i - 1]; return p && e.at_sim - p.at_sim >= GAP ? [{ from: p, to: e }] : []; }), [events]);
  const signs = useMemo(() => events.flatMap((e, i) => { const k = kindOf(e); if (k === "compaction" && kindOf(events[i + 1] ?? e) === k) return []; return ["crash", "frozen", "compaction", "approval", "unknown", "refused", "stop"].includes(k) ? [{ e, k }] : []; }).slice(-200), [events]);
  if (!events.length) return null;
  const first = events[0]!, last = events.at(-1)!;
  const pct = (seq: number) => `${(xOf(axis, seq) * 100).toFixed(3)}%`;
  const move = (e: React.PointerEvent) => { const r = box.current!.getBoundingClientRect(); const x = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)); setAt(x > 0.995 ? null : seqAt(axis, x)); };
  const badOf = (b: { run_id: string; step: number }) => steps[b.run_id]?.find((s) => s.step === b.step)?.badges.some((b) => badgeTone(b) === "bad");
  const key = (e: React.KeyboardEvent) => {
    const stops = (run?.steps ?? []).map((s) => s.last_seq);
    const now = at ?? last.seq;
    if (e.key === "ArrowLeft") { e.preventDefault(); setAt(stops.findLast((s) => s < now) ?? first.seq); }
    if (e.key === "ArrowRight") { e.preventDefault(); setAt(stops.find((s) => s > now) ?? null); }
    if (e.key === "Home") setAt(first.seq);
    if (e.key === "End") setAt(null);
  };
  const shown = lanes.slice(0, 6);
  return (
    <div className="overview">
      <div className="lane-names" aria-hidden="true">{shown.map((l) => <span key={l.run + l.worker} title={`${l.run}, ${l.worker}`}>{forks && <i>{l.run.replace(/^run[-_]/, "")} </i>}{l.worker}</span>)}{!shown.length && <span>no worker</span>}</div>
      <div className="track" ref={box} role="slider" tabIndex={0} aria-label="Point in time" aria-valuemin={first.seq} aria-valuemax={last.seq} aria-valuenow={at ?? last.seq} aria-valuetext={at === null ? "live" : dayTime(events.findLast((e) => e.seq <= at)!.at_sim)}
        onKeyDown={key} onPointerDown={(e) => { if ((e.target as HTMLElement).closest("button")) return; e.currentTarget.setPointerCapture(e.pointerId); move(e); }} onPointerMove={(e) => { if (e.currentTarget.hasPointerCapture(e.pointerId)) move(e); }}>
        {gaps.map(({ from, to }) => { const w = xOf(axis, to.seq) - xOf(axis, from.seq); return <div key={to.seq} className="gap" style={{ left: pct(from.seq), width: `${w * 100}%` }} title={`${span(to.at_sim - from.at_sim)} with nothing running`}>{w > 0.05 && <span>{span(to.at_sim - from.at_sim)}</span>}</div>; })}
        <div className="lanes">
          {shown.map((l) => (
            <div key={l.run + l.worker} className="lane">
              {bars.filter((b) => b.run_id === l.run && b.worker === l.worker).map((b) => (
                <button key={b.from} tabIndex={-1} aria-hidden="true" className={`${badOf(b) ? "bad" : ""} ${route.step === String(b.step) && run?.run.id === b.run_id ? "on" : ""}`} title={`${b.worker}, step ${b.step}: ${steps[b.run_id]?.find((s) => s.step === b.step)?.title ?? ""}`}
                  style={{ left: pct(b.from), width: `max(2px, calc(${((xOf(axis, b.to) - xOf(axis, b.from)) * 100).toFixed(3)}% - 1px))` }} onClick={() => openStep(b.run_id, b.step)} />
              ))}
            </div>
          ))}
          {!shown.length && <div className="lane" />}
        </div>
        <div className="signs" aria-hidden="true">{signs.map(({ e, k }) => <span key={e.seq} className={MARKS[k].tone} style={{ left: pct(e.seq) }} title={`${MARKS[k].word}: ${e.summary}`}>{MARKS[k].sign}</span>)}</div>
        {at !== null && <div className="head" style={{ left: pct(at) }} />}
      </div>
      <div className="ends"><span>{dayTime(first.at_sim)}</span><span className="dim">{lanes.length > 6 ? `${lanes.length - 6} more lanes. ` : ""}Long gaps are drawn shorter than they were</span><span>{day(first.at_sim) === day(last.at_sim) ? clockTime(last.at_sim) : dayTime(last.at_sim)}</span></div>
    </div>
  );
}

const ROW = 30;
// Only the rows in view are in the page, so 5,000 events scroll as smoothly as 50.
function List({ items, tokens, slim, many, filtered }: { items: Item[]; tokens: Map<string, number>; slim: boolean; many: boolean; filtered: boolean }) {
  const { route, run, at } = useLab();
  const box = useRef<HTMLDivElement>(null);
  const [view, setView] = useState({ top: 0, h: 800 });
  const stick = useRef(true);
  useEffect(() => {
    const el = box.current!;
    const seen = () => setView({ top: el.scrollTop, h: el.clientHeight });
    const ro = new ResizeObserver(seen);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const openKey = route.step && run ? `${run.run.id}/${route.step}` : null;
  // Follow the newest row while live, but only if the reader has not scrolled away.
  useEffect(() => { if (at === null && !openKey && stick.current) box.current!.scrollTop = items.length * ROW; }, [items.length, at, openKey]);
  useEffect(() => {
    const i = items.findIndex((x) => x.key === openKey);
    const el = box.current!;
    if (i < 0) return;
    if (i * ROW < el.scrollTop + ROW || (i + 2) * ROW > el.scrollTop + el.clientHeight) el.scrollTop = i * ROW - el.clientHeight / 3;
    // Only when another step is opened: new rows must not move the list under the reader.
  }, [openKey]);
  const from = Math.max(0, Math.floor(view.top / ROW) - 12), to = Math.min(items.length, Math.ceil((view.top + view.h) / ROW) + 12);
  return (
    <div className={slim ? "list-box slim" : "list-box"}>
      {!slim && <div className="cols" aria-hidden="true"><span>Step</span><span>Time</span><span>What it did</span><span>Phases</span><span className="r">Tokens in</span><span className="r">Cost</span></div>}
      <div className="scroll" ref={box} tabIndex={0} role="list" aria-label="Steps and events" onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollTop + el.clientHeight > el.scrollHeight - ROW * 2; setView({ top: el.scrollTop, h: el.clientHeight }); }}>
        {!items.length && (filtered ? <Empty title="Nothing matches.">Clear the search or show everything.</Empty> : <Empty title="No step yet.">Press Next step. The agent will read its goal and call the model once.</Empty>)}
        <div style={{ height: items.length * ROW, position: "relative" }}>
          {items.slice(from, to).map((item, i) => (
            <div key={item.key} role="listitem" aria-setsize={items.length} aria-posinset={from + i + 1} className="at" style={{ top: (from + i) * ROW, height: ROW }}>
              <ItemRow item={item} tokens={item.kind === "step" ? tokens.get(item.key) : undefined} slim={slim} many={many} open={item.key === openKey} later={at !== null && item.seq > at} />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function ItemRow({ item, tokens, slim, many, open, later }: { item: Item; tokens?: number; slim: boolean; many: boolean; open: boolean; later: boolean }) {
  const { openStep, setAt } = useLab();
  const dimmed = later ? " later" : "";
  if (item.kind === "step") {
    const s = item.step;
    return (
      <button className={`step${dimmed}`} aria-current={open ? "true" : undefined} onClick={() => openStep(item.run_id, s.step)}>
        <span className="n mono">{s.step}</span>
        {!slim && <span className="time mono">{clockTime(s.at_sim)}</span>}
        <span className="title">{many && <i className="mono">{item.run_id} </i>}{s.inherited_from && <i title={`This step was run by ${s.inherited_from}, before the fork`}>from {s.inherited_from}: </i>}{s.title}{!slim && s.badges.map((b) => <Badge key={b} b={b} />)}</span>
        {!slim && <><span className="phases" aria-label={plural(s.phases.length, "phase")}>{s.phases.map((p, i) => <i key={i} className={p.status} title={`${p.name}: ${p.status}`} />)}</span>
          <span className="r mono">{tokens ? num(tokens) : "–"}</span><span className="r mono">{cost(s.cost)}</span></>}
        {slim && s.badges.length > 0 && <Badge b={s.badges[0]!} />}
      </button>
    );
  }
  if (item.kind === "gap") return <div className={`gaprow${dimmed}`}><span>{span(item.seconds)} {item.why}{!slim && ", no worker, no tokens"}</span></div>;
  const e = item.event;
  if (item.kind === "event") return <button className={`ev${dimmed}`} onClick={() => (e.step && e.run_id ? openStep(e.run_id, e.step, "phases") : setAt(e.seq))}><span className="n mono">{e.seq}</span>{!slim && <span className="time mono">{clockTime(e.at_sim)}</span>}<span className="title"><b className="mono">{e.type}</b>{!slim && ` ${e.summary}`}</span>{!slim && <span className="r dim">{e.actor}</span>}</button>;
  const m = MARKS[item.mark];
  return (
    <button className={`mark ${m.tone}${dimmed}`} title={e.summary} onClick={() => (e.step && e.run_id ? openStep(e.run_id, e.step) : setAt(e.seq))}>
      <span className="n" aria-hidden="true">{m.sign}</span>{!slim && <span className="time mono">{clockTime(e.at_sim)}</span>}<span className="title">{many && e.run_id && <i className="mono">{e.run_id} </i>}<b>{m.word}</b>{!slim && ` ${e.summary}`}</span>
    </button>
  );
}
const TONE: [RegExp, string][] = [[/crash|kill|refus|fail|denied|twice|stuck|fenced/, "bad"], [/unknown|approval|wait|fault/, "warn"]];
const badgeTone = (b: string) => TONE.find(([re]) => re.test(b.toLowerCase()))?.[1] ?? "";
export const Badge = ({ b }: { b: string }) => <span className={`tag ${badgeTone(b)}`}>{b.replaceAll("_", " ")}</span>;
