import { Fragment, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { RunRow } from "../api/types.ts";
import { isOver, runWord } from "../lib/derive.ts";
import { wayOf } from "../lib/guides.ts";
import { differsBy } from "../lib/ways.ts";
import { cost, hour, day, num, plural, secs, span } from "../lib/format.ts";
import { damageIn, whoGot } from "../lib/facts.ts";
import { useStored } from "../lib/hooks.ts";
import { sum } from "../lib/layers.ts";
import { brokenSay, glanceOf, isBroken, type Purse } from "../lib/glance.ts";
import { buildLine } from "../lib/story.ts";
import { axisOf, buildTrace, cacheShare, KINDS, spansIn, worked, type Axis, type Happening, type Item, type Kind, type Many, type Piece, type Span } from "../lib/trace.ts";
import { Chevron, Switch } from "./bits.tsx";
import { Own, OWN } from "./Own.tsx";
import { useLab } from "./context.ts";

// Time and cost stand right of the bar, or left of it near the edge, and on it when it fills the row. They are never cut.
const beside = (axis: Axis, a: number, b: number): { className?: string; style: Record<string, string> } => (axis.x(b) < 0.54 ? { style: { left: `calc(${at(axis, b)} + 8px)` } } : axis.x(a) > 0.46 ? { style: { right: `calc(100% - ${at(axis, a)} + 8px)` } } : { className: "over", style: { right: "14px" } });
type Mode = "steps" | "timeline" | "workers";
const MODES: [Mode, string][] = [["steps", "Steps"], ["timeline", "Timeline"], ["workers", "Workers"]];
const at = (axis: Axis, t: number) => `calc((100% - var(--room)) * ${axis.x(t).toFixed(5)})`;
const wide = (axis: Axis, a: number, b: number) => `max(3px, calc((100% - var(--room)) * ${(axis.x(b) - axis.x(a)).toFixed(5)}))`;

// The run: totals, how full the memory was, and the tree of steps with their time and cost.
export function Trace({ chat }: { chat: ReactNode }) {
  const { items, run, details, snap, lesson, go, look, setLook, recorded, route } = useLab();
  const [savedMode, saveMode] = useStored(recorded ? null : "trace:mode", "steps");
  const mode = MODES.find(([id]) => id === (recorded ? route.mode : savedMode))?.[0] ?? "steps";
  const setMode = (id: Mode) => recorded ? go({ mode: id }) : saveMode(id);
  // Three lessons have a view of their own. It is not remembered: the next run begins with its steps.
  const own = !recorded && OWN[lesson?.n ?? 0], [ownOpen, setOwn] = useState(false), special = !!own && ownOpen;
  const [words, setWords] = useStored(recorded ? null : "trace:words", "");
  const spans = useMemo(() => spansIn(items), [items]);
  const axis = useMemo(() => axisOf(spans.flatMap((s) => (s.pieces.length ? s.pieces : [s]))), [spans]);
  const runs = snap.session!.runs, names = runNames(runs, lesson?.view === "bot");
  const share = cacheShare([...details.values()]);
  const first = spans[0]?.from ?? 0, last = spans.reduce((a, s) => Math.max(a, s.to), 0);
  return (
    <section className="run" aria-label="The run"><h1 className="sr">Trace: what the run did, step by step</h1>
      <div className="strip-bar">
        {chat}
        {runs.length > 1 && (runs.length < 4
          ? <div className="seg" role="group" aria-label="Which run">{runs.map((r, i) => <button key={r.id} data-tip={`run-${i}`} aria-pressed={run?.run.id === r.id} onClick={() => go({ run: r.id, step: undefined })}>{names[i]}</button>)}</div>
          : <label data-tip={runs.map((_, i) => `run-${i}`).join(" ")}><span className="sr">Which run</span><select value={run?.run.id} onChange={(e) => go({ run: e.target.value, step: undefined })}>{runs.map((r, i) => <option key={r.id} value={r.id}>{names[i]}, {runWord(r).toLowerCase()}</option>)}</select></label>)}
        {spans.length > 0 && <p className="totals"><span><b>{num(run!.steps.length)}</b> {run!.steps.length === 1 ? "step" : "steps"}</span><span><b>{secs(worked(spans))}</b> working</span>{last - first > worked(spans) * 1.2 && <span className="in-all"><b>{span(last - first)}</b> in all</span>}<span><b>{cost(run!.steps.reduce((a, s) => a + s.cost, 0))}</b></span>{share !== null && <span><b>{Math.round(share * 100)}%</b> cached</span>}</p>}
        <span className="grow" />
        {mode === "steps" && !special && spans.length > 0 && <span className="words"><Switch on={!!words} set={(v) => setWords(v ? "yes" : "")}>The agent’s words</Switch></span>}
        <div className="seg" role="group" aria-label="View">{MODES.map(([id, name]) => <button key={id} aria-pressed={!special && mode === id} data-tip={id === "steps" && special ? "steps" : undefined} onClick={() => { setMode(id); setOwn(false); }}>{name}</button>)}{own && <button data-tip="own" aria-pressed={special} onClick={() => { setOwn(true); setLook({ done: [...look.done, "own"] }); }}>{own}</button>}</div>
      </div>
      {special ? <Own names={names} /> : !items.length ? <Before /> : mode === "steps" ? <><Story /><Lane axis={axis} spans={spans} /><Tree axis={axis} items={items} words={!!words} /></> : <Lanes mode={mode} names={names} />}
    </section>
  );
}
// First of all: how it stands, and where something cut in or put it right. Each mark leads to its step.
const SIGN: Record<string, string> = { bad: "✕", ok: "✓", ask: "?", warn: "!", sleep: "z", "": "·" };
function usePurse(): Purse | null {
  const { snap } = useLab(), limit = snap.session?.budget_limit;
  return limit ? { limit, used: snap.session!.runs.reduce((a, r) => a + r.budget_used, 0), runs: snap.session!.runs.length } : null;
}
function Story() {
  const { run, items, snap, openStep, route } = useLab();
  const purse = usePurse();
  const g = useMemo(() => glanceOf(run!, items, snap.world, 7, purse, !!snap.session?.stopped), [run, items, snap.world, purse?.used, snap.session?.stopped]);
  const quiet = (n: number) => n > 0 && <li className="quiet">{plural(n, "step")}</li>;
  return (
    <div className="story">
      <p className={g.tone}>{g.head}</p>
      {g.marks.length > 0 && <ol aria-label="What cut in, and what put it right">{g.marks.map((m) => <Fragment key={m.key}>{quiet(m.steps)}<li><button className={m.look || "plain"} disabled={!m.to} aria-current={m.to && route.step === String(m.to.step) ? "true" : undefined} title={m.small || undefined} onClick={() => m.to && openStep(run!.run.id, m.to.step, m.to.part)}><i aria-hidden="true">{SIGN[m.look]}</i>{m.text}</button></li></Fragment>)}{quiet(g.after)}{g.more > 0 && <li className="quiet">and {g.more} more below</li>}</ol>}
    </div>
  );
}
const HANDS: Record<string, string> = { tidy: "Nightly tidy-up", pip: "Pip", pip_alone: "Pip", lead: "Lead", reader: "Helper", reader_writer: "Helper", planner: "Planner", checker: "Checker" };
// Pip, its workers and its nightly tidy-up are runs like any other. A person needs to tell them apart.
export function runNames(runs: RunRow[], bots: boolean): string[] {
  const shifts = !bots && runs.some((r) => r.agent === "worker"), kind = (r: RunRow) => HANDS[r.agent] ?? (shifts ? "Shift" : "Worker");
  return runs.map((r, i) => {
    if (!bots && !shifts && !runs.some((x) => HANDS[x.agent])) return runs.length < 4 ? `${["First", "Second", "Third"][i]} run` : `Run ${i + 1}`;
    const same = runs.filter((x) => kind(x) === kind(r));
    return same.length > 1 ? `${kind(r)} ${same.indexOf(r) + 1}` : kind(r);
  });
}

// One bar for each call of the model, above the time in which it was made. Zero is at the bottom, so a bar
// twice as high is a prompt twice as long.
function Lane({ axis, spans }: { axis: Axis; spans: Span[] }) {
  const { details, route, openStep } = useLab();
  const calls = spans.flatMap((s) => s.pieces.flatMap((p) => {
    if (!p.asked || p.text !== "Asked the model") return [];
    const d = details.get(s.step.step), c = d?.context, total = c && d?.call ? sum(c.blocks) : Number(p.small.replace(/\D/g, ""));
    return [{ s, p, total, cached: c ? sum(c.blocks.filter((b) => b.cache === "read")) : 0, window: c?.window ?? 0, squeezed: s.step.badges.includes("compacted") }];
  }));
  if (!calls.length) return null; // no call, no chart
  const top = calls.reduce((a, c) => Math.max(a, c.total), 1);
  return (
    <div className="lane">
      <span>Context per step<small>up to {num(top)} tokens. Striped: cached</small></span>
      <div className="bars">
        {axis.gaps.map((g) => <i key={g.from} className="gap" style={{ left: at(axis, g.from), width: wide(axis, g.from, g.to) }} />)}
        {calls.map(({ s, p, total, cached, squeezed }) => (
          <button key={p.key} tabIndex={-1} className="col" aria-current={route.step === String(s.step.step) ? "true" : undefined} style={{ left: at(axis, p.from), width: wide(axis, p.from, p.to) }}
            aria-label={`Step ${s.step.step}: ${num(total)} tokens, ${num(cached)} from the cache`} title={`Step ${s.step.step}: ${num(total)} tokens, ${total ? Math.round((cached / total) * 100) : 0}% from the cache${squeezed ? ". Memory was squeezed here" : ""}`} onClick={() => openStep(s.run, s.step.step, "saw")}>
            <u style={{ height: `${((total - cached) / top) * 100}%` }} /><u className="c" style={{ height: `${(cached / top) * 100}%` }} />
          </button>
        ))}
      </div>
    </div>
  );
}

// The clock over the bars. After each cut it says the time again, because the bars alone would hide the gap.
function Clock({ axis }: { axis: Axis }) {
  let last = -1;
  return <div className="axis"><span>Time, without the waiting</span><div>{axis.stretches.map((s, i) => { if (last >= 0 && s.at - last < 0.26) return null; last = s.at; const same = i > 0 && day(axis.stretches[0]!.from) === day(s.from); return <time key={s.from} style={{ left: `calc((100% - var(--room)) * ${s.at.toFixed(5)})` }}>{same ? "" : `${day(s.from).slice(0, 3)} `}{hour(s.from)}</time>; })}</div></div>;
}

const opens = (s: Span) => s.tries > 1 || s.pieces.some((p) => p.bad);
type Line = { key: string; el: ReactNode };
function Tree({ axis, items, words }: { axis: Axis; items: Item[]; words: boolean }) {
  const { route, openStep, run, view, snap } = useLab(), purse = usePurse();
  const [turned, setTurned] = useState<Record<string, boolean>>({}); // rows a person has opened or closed
  const box = useRef<HTMLDivElement>(null);
  const step = route.step ? Number(route.step) : null;
  const isOpen = (i: Span | Many) => turned[i.key] ?? (i.type === "many" ? i.spans.some((s) => s.step.step === step) : opens(i));
  // A step that two workers had a hand in has two rows. The pressed one is lit, or else the last; the other is only tinted.
  const [picked, setPicked] = useState("");
  const halves = useMemo(() => (step === null ? [] : spansIn(items).filter((s) => s.step.step === step)), [items, step]);
  const lit = halves.find((s) => s.key === picked) ?? halves.at(-1);
  const flip = (key: string, to: boolean) => setTurned((old) => ({ ...old, [key]: to }));
  useEffect(() => { const el = box.current?.querySelector('[aria-current="true"]'); el?.scrollIntoView({ block: "nearest" }); }, [step, route.run]);
  // Follow the newest row, unless a step is open: then nothing may move under the reader. A run that was over
  // when it was opened is read from its beginning.
  const over = !!run && isOver(run.run), live = useRef(!over);
  useEffect(() => { live.current ||= !over; const el = box.current; if (el && step === null && live.current) el.scrollTo({ top: el.scrollHeight }); }, [items.length, step]);
  // The keys move between steps, and the frame of the keyboard goes along. After Escape it stays where it was.
  const been = useRef(step);
  useEffect(() => {
    const el = box.current, to = step ?? been.current;
    if (step === been.current) return;
    been.current = step;
    const has = document.activeElement;
    if (to !== null && (has === document.body || el?.contains(has))) el?.querySelector<HTMLElement>(`[data-step="${to}"]`)?.focus({ preventScroll: true });
  }, [step]);
  // Right opens the parts of the chosen step and left closes them, as in a file list.
  const now = useRef({ items, step, isOpen, flip });
  now.current = { items, step, isOpen, flip };
  useEffect(() => {
    if (view !== "trace") return;
    const on = (e: KeyboardEvent) => {
      if ((e.key !== "ArrowRight" && e.key !== "ArrowLeft") || e.metaKey || e.ctrlKey || e.altKey || (e.target as HTMLElement).matches("input, textarea, select, [role=tab], [role=separator]") || document.querySelector("dialog[open]")) return;
      const n = now.current, open = e.key === "ArrowRight";
      const many = n.items.find((i): i is Many => i.type === "many" && i.spans.some((s) => s.step.step === n.step)), one = spansIn(n.items).filter((s) => s.step.step === n.step);
      if (!one.length) return;
      e.preventDefault();
      if (!open && many && !one.some(n.isOpen)) n.flip(many.key, false);
      else for (const s of one) n.flip(s.key, open);
    };
    addEventListener("keydown", on);
    return () => removeEventListener("keydown", on);
  }, [view]);

  const lines: Line[] = [];
  const span_ = (s: Span, inside: boolean) => {
    const open = isOpen(s), left = s.step.inherited_from;
    lines.push({ key: s.key, el: <Row key={s.key} s={s} axis={axis} inside={inside} open={open} here={s === lit ? "true" : s.step.step === step ? "half" : undefined} flip={() => flip(s.key, !open)} press={() => { setPicked(s.key); openStep(s.run, s.step.step, s.tries > 1 || s.step.badges.includes("out of money") ? "happened" : "saw"); }} /> });
    if (words && !s.back && s.last && !left) lines.push({ key: `${s.key}w`, el: <button key={`${s.key}w`} className="say" tabIndex={-1} onClick={() => openStep(s.run, s.step.step, "chose")}>“{s.said.replace(/\.$/, "")}”</button> });
    if (open) for (const p of s.pieces) lines.push({ key: p.key, el: <Bit key={`${s.key}${p.key}`} p={p} s={s} axis={axis} press={() => openStep(s.run, s.step.step, p.asked || p.kind === "model" ? "saw" : p.text === "Saved the step" ? "saved" : /rule/.test(p.text) ? "chose" : "happened")} /> });
  };
  for (const i of items) {
    if (i.type === "event") lines.push({ key: i.key, el: <Event key={i.key} e={i} run={run!.run.id} /> });
    else if (i.type === "step") span_(i, false);
    else { const open = isOpen(i); lines.push({ key: i.key, el: <Group key={i.key} m={i} axis={axis} open={open} flip={() => flip(i.key, !open)} /> }); if (open) i.spans.forEach((s) => span_(s, true)); }
  }
  return <><Clock axis={axis} /><div className="tree" ref={box} role="list" aria-label="Steps">{lines.map((l) => l.el)}{damageIn(snap.world, run!.run.id).map((h) => <div key={h.key} role="listitem" className="ev bad"><button disabled={!h.step} onClick={() => openStep(run!.run.id, h.step!, "happened")}><b>{h.text}</b><small>{h.small}</small></button></div>)}{isBroken(purse) && <div role="listitem" className="ev bad"><span><b>The limit is broken</b><small>{brokenSay(purse!).replace("The limit is broken: ", "").replace(/\.$/, "")}. Nobody stopped it</small></span></div>}</div></>;
}
const Price = ({ time, price }: { time: number; price: number | null }) => <>{secs(time)}{price !== null && <span>{price === 0 ? "$0" : cost(price)}</span>}</>;
// The bar of a step is made of its parts, so its colours say where the time went.
function Bars({ axis, from, to, pieces, faint }: { axis: Axis; from: number; to: number; pieces: Piece[]; faint?: boolean }) {
  const real = pieces.filter((p) => p.to > p.from), hits = pieces.filter((p) => p.to <= p.from && (p.kind === "tool" || p.kind === "person") && !p.back);
  return (
    <>
      {!real.length && <i className={`k-system ${pieces.every((p) => p.back || p.kind === "system") && pieces.length ? "back" : ""}`} style={{ left: at(axis, from), width: wide(axis, from, to) }} />}
      {real.map((p) => <i key={p.key} className={`k-${p.kind} ${p.wait ? "wait" : ""} ${p.bad ? "bad" : ""} ${p.to - p.from > 60 ? "cut" : ""} ${faint ? "faint" : ""}`} style={{ left: at(axis, p.from), width: wide(axis, p.from, p.to) }} />)}
      {hits.length > 0 && real.length > 0 && <i className={`k-${hits[0]!.kind} hit ${hits.some((h) => h.bad) ? "bad" : ""}`} style={{ left: `calc(${at(axis, to)} - 4px)` }} />}
    </>
  );
}
function Row({ s, axis, inside, open, here, flip, press }: { s: Span; axis: Axis; inside: boolean; open: boolean; here: "true" | "half" | undefined; flip: () => void; press: () => void }) {
  const { snap } = useLab();
  return (
    <div role="listitem" className={`r ${inside ? "deep" : ""} ${s.back ? "back" : ""} t-${s.tone || "none"}`} data-worker={s.worker % 5} data-here={here}>
      <button className="chev" tabIndex={-1} aria-label={`${open ? "Close" : "Open"} the parts of step ${s.step.step}`} aria-expanded={open} onClick={flip} disabled={!s.pieces.length}>{s.pieces.length > 0 && <Chevron />}</button>
      <button className="go" data-step={s.last ? s.step.step : undefined} aria-current={here === "true" ? "true" : undefined} data-tip={s.last ? `step-${s.step.step}` : undefined} title={s.worker ? `Worker ${s.worker}` : undefined} onClick={press}>
        <span className="n"><em>{s.step.step}</em><span className={`dot k-${s.kind}`} /><span className="t">{whoGot(s.text, snap.world, s.run, s.step.step)}{s.small && <small>{s.small}</small>}</span></span>
        <span className="w"><Bars axis={axis} from={s.from} to={s.to} pieces={s.pieces} /><s {...beside(axis, s.from, s.to)}>{s.step.inherited_from ? "copied" : <Price time={worked([s])} price={s.cost} />}</s></span>
      </button>
    </div>
  );
}
function Group({ m, axis, open, flip }: { m: Many; axis: Axis; open: boolean; flip: () => void }) {
  const a = m.spans[0]!, b = m.spans.at(-1)!;
  return (
    <div role="listitem" className="r" data-worker={a.worker % 5}>
      <button className="chev" tabIndex={-1} aria-label={`${open ? "Close" : "Open"} these steps`} aria-expanded={open} onClick={flip}><Chevron /></button>
      <button className="go" aria-expanded={open} onClick={flip} data-tip={open ? undefined : m.spans.map((s) => `step-${s.step.step}`).join(" ")}>
        <span className="n"><em>{a.step.step}</em><span className={`dot k-${m.kind}`} /><span className="t">{m.text}<small>{m.small}</small></span></span>
        <span className="w">{m.spans.map((s) => <Bars key={s.key} axis={axis} from={s.from} to={s.to} pieces={s.pieces} />)}<s {...beside(axis, a.from, b.to)}><Price time={worked(m.spans)} price={m.spans.reduce((x, s) => x + (s.cost ?? 0), 0)} /></s></span>
      </button>
    </div>
  );
}
function Bit({ p, s, axis, press }: { p: Piece; s: Span; axis: Axis; press: () => void }) {
  const brief = p.small.length < 24; // short words stand with the numbers, long ones under the name
  return (
    <div role="listitem" className={`r bit ${p.back ? "back" : ""} ${p.bad ? "failed" : ""}`} data-worker={s.worker % 5}>
      <span /><button className="go" tabIndex={-1} onClick={press}>
        <span className="n"><span className={`dot k-${p.kind} ${p.back ? "hollow" : ""}`} /><span className="t">{p.text}{p.small && !brief && <small>{p.small}</small>}</span></span>
        <span className="w"><i className={`k-${p.kind} faint ${p.back ? "back" : ""} ${p.wait ? "wait" : ""} ${p.bad ? "bad" : ""} ${p.to - p.from > 60 ? "cut" : ""}`} style={{ left: at(axis, p.from), width: wide(axis, p.from, p.to) }} /><s {...beside(axis, p.from, p.to)}>{[p.to - p.from >= 0.05 && !p.wait ? secs(p.to - p.from) : "", brief ? p.small : ""].filter(Boolean).join(", ")}</s></span>
      </button>
    </div>
  );
}
// What happened around the steps goes over the full width: it is not a piece of work, it is a break in it.
function Event({ e, run }: { e: Happening; run: string }) {
  const { openStep } = useLab();
  const inside = <><b>{e.text}</b>{e.small && <small>{e.small}</small>}</>;
  return <div role="listitem" className={`ev ${e.look}`}>{e.to ? <button onClick={() => openStep(run, e.to!.step, e.to!.part)}>{inside}</button> : <span>{inside}</span>}</div>;
}

// Lanes over one line of time: for each kind of work, or for each worker of every run.
function Lanes({ mode, names }: { mode: "timeline" | "workers"; names: string[] }) {
  const { snap, told, items, run, route, openStep } = useLab();
  const guards = snap.session!.guards, runs = snap.session!.runs;
  const every = useMemo(() => (mode === "timeline" ? [{ name: "", items }] : runs.flatMap((r, i) => { const d = snap.runs[r.id]; return d ? [{ name: runs.length > 1 ? names[i]! : "", items: d === run ? items : buildTrace(d, snap.events, buildLine(d, snap.events, guards, told), guards) }] : []; })), [mode, snap.runs, snap.events, items]);
  const spans = every.flatMap((x) => spansIn(x.items)), axis = axisOf(spans.flatMap((s) => s.pieces));
  type Block = { key: string; s: Span; from: number; to: number; kind: Kind; text: string; back?: boolean; bad?: boolean };
  const rows: { name: string; small: string; worker?: number; blocks: Block[]; ends: Happening[] }[] = mode === "timeline"
    ? (Object.keys(KINDS) as Kind[]).map((k) => ({ name: KINDS[k], small: "", blocks: spans.flatMap((s) => s.pieces.filter((p) => p.kind === k && p.text !== "Saved the step").map((p) => ({ key: s.key + p.key, s, from: p.from, to: p.to, kind: k, text: p.text, back: p.back, bad: p.bad }))), ends: [] })).filter((r) => r.blocks.length)
    : every.flatMap((x) => { const own = spansIn(x.items); return [...new Set(own.map((s) => s.worker))].sort((a, b) => a - b).map((w) => ({ name: `Worker ${w}`, small: x.name, worker: w, blocks: own.filter((s) => s.worker === w).map((s) => ({ key: s.key, s, from: s.from, to: s.to, kind: s.kind, text: s.text, back: s.back })), ends: x.items.filter((i): i is Happening => i.type === "event" && i.look === "bad" && i.text.startsWith(`Worker ${w} `)) })); });
  return (
    <div className="lanes" data-few={rows.length < 6 || undefined}>
      <Clock axis={axis} />
      {rows.map((r, i) => (
        <div key={i} className="swim" data-worker={r.worker === undefined ? undefined : r.worker % 5}>
          <span><b>{r.name}</b>{r.small && <small>{r.small}</small>}</span>
          <div>
            {axis.gaps.map((g) => <i key={g.from} className="gap" style={{ left: at(axis, g.from), width: wide(axis, g.from, g.to) }} />)}
            {r.blocks.map((b) => <button key={b.key} className={`k-${b.kind} ${b.back ? "back" : ""} ${b.bad ? "bad" : ""}`} aria-current={route.step === String(b.s.step.step) && route.run === b.s.run ? "true" : undefined} style={{ left: at(axis, b.from), width: b.to > b.from ? wide(axis, b.from, b.to) : 7 }} title={`Step ${b.s.step.step}: ${b.text}, ${secs(b.to - b.from)}`} aria-label={`Step ${b.s.step.step}: ${b.text}`} onClick={() => openStep(b.s.run, b.s.step.step)}>{b.to - b.from > 1 && axis.x(b.to) - axis.x(b.from) > 0.03 ? b.s.step.step : ""}</button>)}
            {r.ends.map((e) => <b key={e.key} className="died" style={{ left: at(axis, e.at) }} title={`${e.text} ${e.small}`}>✕</b>)}
          </div>
        </div>
      ))}
      <p className="soft">{mode === "timeline" ? "One lane for each kind of work. The numbers are steps." : `One lane for each worker${runs.length > 1 ? ` of ${plural(runs.length, "run")}` : ""}. A dead worker leaves its lane, and the next one goes on from the journal.`}</p>
      {mode === "workers" ? (
        <div className="hands">{rows.map((r, i) => <section key={i} data-worker={r.worker! % 5}><h3>{r.name}{r.small && <small> {r.small}</small>}</h3>{r.blocks.map(({ s }) => <Hand key={s.key} s={s} />)}{r.ends.map((e) => <p key={e.key} className="bad">{e.text} <small>{e.small}</small></p>)}</section>)}</div>
      ) : (
        <div className="hands one"><section><h3>What took longest</h3>{[...spans].sort((a, b) => b.to - b.from - (a.to - a.from)).slice(0, 8).map((s) => <Hand key={s.key} s={s} />)}</section></div>
      )}
    </div>
  );
}
// One step under the lanes: what it was, how long it took, what it cost.
function Hand({ s }: { s: Span }) {
  const { openStep, route } = useLab();
  return <button aria-current={route.step === String(s.step.step) && route.run === s.run ? "true" : undefined} onClick={() => openStep(s.run, s.step.step)}><em>{s.step.step}</em><span className={`dot k-${s.kind} ${s.back ? "hollow" : ""}`} /><span className="t">{s.text}</span><small><Price time={worked([s])} price={s.cost} /></small></button>;
}
const PARTS = [["Saw", "The exact text the model was given, and what was left out."], ["Chose", "One action, the facts behind it, and the rules that looked at it."], ["Did", "The call, the answer, and what went wrong."], ["Saved", "So that another worker can go on from here."]];
// Before the first step there is room to say what a step is.
function Before() {
  const { lesson, variant } = useLab(), way = lesson?.variants[variant];
  return <div className="parts"><div className="parts-title">{lesson && way && lesson.variants.length > 1 && <p className="this-way"><b>This time: {wayOf(lesson.n, variant, way.name).toLowerCase()}.</b> {differsBy(way)}</p>}<b>An agent works in steps. You can open every one.</b><p>Each step has the same four parts.</p></div>{PARTS.map(([t, d]) => <div key={t}><b>{t}</b><p>{d}</p></div>)}</div>;
}
