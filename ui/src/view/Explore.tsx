import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type KeyboardEvent as Key, type PointerEvent as Pointer } from "react";
import { api } from "../api/client.ts";
import type { Explore as Found, ExploreBars, ExploreRow, Facet } from "../api/types.ts";
import { clockTime, cost, day, num, plural, secs, wallTime } from "../lib/format.ts";
import { brushed, flip, layout, QUICK, read, valuesOf, VIEWS, write, type Filters } from "../lib/explore.ts";
import { useLoad } from "../lib/hooks.ts";
import { player, playTour, stopTour, TOUR } from "../lib/player.ts";
import { GUARD_WORDS } from "../api/monitor.ts";
import { Empty, Failed } from "./bits.tsx";
import { useLab } from "./context.ts";
import { Sql } from "./Sql.tsx";

const FACETS: [string, string][] = [["happened", "What happened"], ["kind", "Where"], ["lesson", "Lesson"], ["status", "How it stands"]];
const PLAIN: Record<string, string> = { unknown: "Nobody knows", read_back: "Read back, not done again", engine: "The engine", people: "You" };
const COLUMNS: [string, string][] = [["took", "Took"], ["tokens", "Tokens in"], ["cached", "Cached"], ["cost", "Cost"]];
// The same words as in lab/traces/table.py, so that a red row, a red bar and the total are one thing.
const isWrong = (r: ExploreRow) => ["failed", "refused"].includes(r.status) || r.marks.some((m) => ["killed", "frozen", "check_failed", "new_key"].includes(m));

// Every step of every run: find some, see when they were, sort them, open one beside the table.
export function Explore() {
  const { route, go } = useLab();
  const sql = route.sql !== undefined;
  return (
    <div className="explore">
      <h1 className="sr">Explore: every step of every run</h1>
      <div className="find-bar">
        <div className="seg" role="group" aria-label="How to ask">{([["", "Filter"], ["1", "SQL"]] as const).map(([v, name]) => <button key={v} aria-pressed={sql === !!v} data-tip={v ? "sql" : undefined} onClick={() => go({ sql: v || undefined, step: v ? undefined : route.step })}>{name}</button>)}</div>
        {!sql && <Bar />}
      </div>
      {sql ? <Sql /> : <Steps />}
    </div>
  );
}

function useFilters(): [Filters, (f: Filters) => void] {
  const { route, go } = useLab();
  return [useMemo(() => read(route.x), [route.x]), (f) => go({ x: write(f) || undefined }, true)];
}
// The search, and what is chosen as small labels that can be taken away one by one.
function Bar() {
  const [f, set] = useFilters();
  const [text, setText] = useState(f.q ?? "");
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => setText(f.q ?? ""), [f.q]);
  // Wait until the typing rests: each new text is a question to the server.
  useEffect(() => { if (text === (f.q ?? "")) return; const t = setTimeout(() => set({ ...f, q: text }), 250); return () => clearTimeout(t); }, [text, f]);
  const label = labelOf(f);
  return (
    <>
      <input ref={box} type="search" data-find value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); if (text) setText(""); else box.current?.blur(); } }} placeholder="Search words, invoices, files" aria-label="Search all steps" />
      {label.map(([name, less]) => <button key={name} className="chip on" onClick={() => set(less)} aria-label={`Take away: ${name}`}>{name} ×</button>)}
      {QUICK.filter((q) => f[q.key] !== q.value).map((q) => <button key={q.name} className="chip" onClick={() => set({ ...f, [q.key]: q.value })}>{q.name}</button>)}
      {(label.length > 1 || (label.length > 0 && f.q)) && <button className="link" onClick={() => set({})}>Clear all</button>}
    </>
  );
}
// Facets show their own ticks. A label is for what cannot be seen there.
function labelOf(f: Filters): [string, Filters][] {
  const out: [string, Filters][] = [];
  const less = (...keys: string[]) => Object.fromEntries(Object.entries(f).filter(([k]) => !keys.includes(k)));
  for (const q of QUICK) if (f[q.key] === q.value) out.push([q.name, less(q.key)]);
  for (const v of valuesOf(f, "lesson")) out.push([`Lesson ${v}`, flip(f, "lesson", v)]);
  if (f.run) out.push([`Run ${f.run}`, less("run")]);
  if (f.from && f.to) out.push([`${clockTime(Number(f.from))} to ${clockTime(Number(f.to))}`, less("from", "to")]);
  if (f.guard) out.push([GUARD_WORDS[f.guard] ?? f.guard, less("guard")]);
  if (f.real_from) out.push([f.real_to ? `${wallTime(Number(f.real_from))} to ${wallTime(Number(f.real_to))}, real time` : `Since ${wallTime(Number(f.real_from))}, real time`, less("real_from", "real_to")]);
  if (f.from && !f.to) out.push([`Since ${day(Number(f.from))} ${clockTime(Number(f.from))}`, less("from")]);
  return out;
}

function Steps() {
  const { route, go, snap } = useLab();
  const [f, set] = useFilters();
  const [limit, setLimit] = useState(100), [tick, setTick] = useState(0);
  useEffect(() => setLimit(100), [route.x]);
  // New steps of any lesson show up by themselves, but not while nobody is looking.
  useEffect(() => { const t = setInterval(() => { if (!document.hidden) setTick((n) => n + 1); }, 4000); return () => clearInterval(t); }, []);
  const last = useRef<Found | null>(null);
  const q = useLoad(`explore?${route.x ?? ""}&${limit}`, `${tick}/${snap.events.length >> 3}`, () => api.explore(write({ ...f, limit: String(limit) })));
  // The old answer stays until the new one is here: a table that vanishes at each click cannot be compared with anything.
  if (q.data) last.current = q.data;
  const data = q.data ?? last.current;
  const here = data?.rows.find((r) => r.run_id === route.run && String(r.step) === route.step && r.id === route.left) ?? data?.rows.find((r) => r.run_id === route.run && String(r.step) === route.step);
  const open = (r: ExploreRow | undefined, replace = false) => r && go({ s: r.session_id, run: r.run_id, step: String(r.step), left: r.id, part: route.part ?? "saw" }, replace);
  const toTrace = (r: ExploreRow | undefined) => r && go({ s: r.session_id, run: r.run_id, step: String(r.step), view: "trace", left: undefined, cmp: undefined });

  const now = useRef({ data, here, open, toTrace, go, step: route.step });
  now.current = { data, here, open, toTrace, go, step: route.step };
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement, n = now.current;
      if (e.metaKey || e.ctrlKey || e.altKey || document.querySelector("dialog[open], .sheet")) return;
      if (e.key === "/" && !t.matches("input, textarea")) { e.preventDefault(); return document.querySelector<HTMLInputElement>("[data-find]")?.focus(); }
      if (t.matches("textarea, select, [role=separator], .hist, .hist *") || (t.matches("input") && e.key !== "ArrowDown")) return;
      if ((e.key === "ArrowDown" || e.key === "ArrowUp") && n.data && !t.closest(".pane:not(.center)")) {
        e.preventDefault(); t.blur();
        const i = n.here ? n.data.rows.indexOf(n.here) + (e.key === "ArrowDown" ? 1 : -1) : 0;
        n.open(n.data.rows[i], !!n.step);
      } else if (e.key === "Enter" && n.here && !t.matches("button, a, summary, input")) n.toTrace(n.here);
    };
    addEventListener("keydown", on);
    return () => removeEventListener("keydown", on);
  }, []);
  useEffect(() => { document.querySelector('.grid [aria-selected="true"]')?.scrollIntoView({ block: "nearest" }); }, [here?.id]);

  const view = VIEWS.find((v) => write(v.filters) === (route.x ?? ""));
  if (!data) return q.error ? <Failed what="The steps" error={q.error} retry={q.reload} /> : <Empty title="Reading the steps…" busy />;
  if (!data.total.steps && !route.x) return <Empty title="Nothing has run yet." action={<PlayForMe />}>Every step of every lesson that you play is kept here. These are lessons 1 to 6, each once with the protection on and once with it off. It takes about two and a half minutes, and removes nothing.</Empty>;
  const t = data.total;
  return (
    <div className="finder">
      <button className="skip" onClick={() => document.querySelector<HTMLElement>(".grid tbody button")?.focus()}>To the first step</button>
      <Facets data={data} f={f} set={set} />
      <div className="found-steps">
        <Playing />
        <p className="about" role="status"><span>{view?.about ?? "The steps that fit all of what you chose."}</span><span className="totals"><span><b>{num(t.whole_steps ?? t.steps)}</b> {(t.whole_steps ?? t.steps) === 1 ? "step" : "steps"} in {plural(t.runs, "run")}{t.steps > (t.whole_steps ?? t.steps) && `, ${t.steps} rows: some had two workers`}</span><span><b>{cost(t.cost)}</b></span>{t.cached_share !== null && <span><b>{Math.round(t.cached_share * 100)}%</b> cached</span>}{t.bad > 0 && <span className="bad"><b>{num(t.whole_bad ?? t.bad)}</b> went wrong</span>}</span></p>
        {q.error && <p className="bad about" role="alert">{q.error}</p>}
        {t.steps ? <><Histogram h={data.histogram} pick={(from, to) => set({ ...f, from: String(from), to: String(to) })} /><Table rows={data.rows} here={here} f={f} set={set} open={open} toTrace={toTrace} /></> : <Empty title="No step fits." action={<button className="btn line" onClick={() => set({})}>Clear all</button>}>Take one of the filters away.</Empty>}
        {data.next && (limit < 500 ? <button className="btn line more-rows" onClick={() => setLimit((n) => Math.min(500, n + 200))}>Show more</button> : <p className="soft more-rows">These are the first 500. Filter to see the others.</p>)}
      </div>
    </div>
  );
}

// For somebody who has no runs yet: the lab plays, and the table fills while you watch.
export function usePlayForMe() {
  const { catalog } = useLab();
  return () => void playTour((n, v) => catalog?.lessons.find((l) => l.n === n)?.variants[v]?.name ?? "");
}
function PlayForMe() {
  const p = useSyncExternalStore(player.subscribe, player.get), start = usePlayForMe();
  return p.state === "on" ? <p role="status">Playing: {p.now}…</p> : <><button className="btn pri" data-tip="tour" onClick={start}>Play {TOUR.length} runs for me</button>{p.error && <p className="bad" role="alert">{p.error}</p>}</>;
}
function Playing() {
  const p = useSyncExternalStore(player.subscribe, player.get), start = usePlayForMe();
  if (p.state === "off" || p.state === "stopped") return null;
  if (p.state === "failed") return <p className="playing bad" role="alert"><span>It stopped. {p.error}</span><span className="grow" /><button className="btn line" onClick={start}>Try again</button></p>;
  if (p.state === "done") return <p className="playing" role="status"><span>All {p.of} runs are done. Try “What went wrong” on the left.</span><span className="grow" /><button className="btn line" onClick={stopTour}>Close</button></p>;
  return <p className="playing" role="status"><i style={{ width: `${((p.at - 1) / p.of) * 100}%` }} /><span><b>Playing for you</b> {p.now}</span><span className="grow" /><small>{p.at} of {p.of}</small><button className="btn line" onClick={stopTour}>Stop</button></p>;
}

function Facets({ data, f, set }: { data: Found; f: Filters; set: (f: Filters) => void }) {
  const { catalog } = useLab();
  const [all, setAll] = useState(false);
  const x = write(f);
  const nameOf = (key: string, v: Facet) => (key === "lesson" ? `${v.value} ${catalog?.lessons.find((l) => l.n === Number(v.value))?.title ?? ""}` : (PLAIN[v.value] ?? v.title));
  return (
    <aside className="facets" aria-label="Filters">
      <h3>Views</h3>
      {VIEWS.map((v) => <button key={v.name} className="saved-view" aria-pressed={write(v.filters) === x} onClick={() => set(v.filters)}>{v.name}</button>)}
      {FACETS.map(([key, name]) => {
        const chosen = valuesOf(f, key), have = data.facets[key as "kind"] ?? [];
        // One that is ticked stays in the list when nothing fits it any more, or it could not be unticked.
        const list = [...have, ...chosen.filter((v) => !have.some((h) => String(h.value) === v)).map((v) => ({ value: v, title: v.replaceAll("_", " "), n: 0 }))];
        const cut = key === "happened" && !all && list.length > 7 ? 6 : list.length;
        return list.length > 0 && (
          <fieldset key={key}>
            <legend>{name}</legend>
            {list.slice(0, cut).map((v) => <label key={v.value}><input type="checkbox" checked={chosen.includes(String(v.value))} onChange={() => set(flip(f, key, String(v.value)))} /><span>{nameOf(key, v)}</span><small>{num(v.n)}</small></label>)}
            {cut < list.length && <button className="link" onClick={() => setAll(true)}>{list.length - cut} more</button>}
          </fieldset>
        );
      })}
    </aside>
  );
}

// When the steps were. Drag over some bars to see only those; with the keys, go to a bar and press Enter.
function Histogram({ h, pick }: { h: ExploreBars; pick: (from: number, to: number) => void }) {
  const chart = useMemo(() => layout(h), [h]);
  const [drag, setDrag] = useState<[number, number] | null>(null), [on, setOn] = useState<[number, number] | null>(null);
  const part = (e: Pointer<HTMLElement>) => { const r = e.currentTarget.getBoundingClientRect(); return Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)); };
  const range = drag ? brushed(chart, ...drag) : on ? brushed(chart, chart.bars[Math.min(...on)]!.x + 1e-6, chart.bars[Math.max(...on)]!.x + 2e-6) : null;
  useEffect(() => { setOn(null); setDrag(null); }, [h.width, chart.bars.length]);
  const keys = (e: Key) => {
    const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (d) { e.preventDefault(); setOn((o) => { const to = Math.max(0, Math.min(chart.bars.length - 1, (o?.[1] ?? (d > 0 ? -1 : chart.bars.length)) + d)); return [e.shiftKey && o ? o[0] : to, to]; }); }
    else if (e.key === "Enter" && range) { e.preventDefault(); pick(range.from, range.to); }
    else if (e.key === "Escape" && on) { e.stopPropagation(); setOn(null); }
  };
  const inside = (b: { from: number }) => !range || (b.from >= range.from && b.from < range.to);
  const bad = chart.bars.reduce((n, b) => n + b.bad, 0);
  return (
    <div className="hist-box">
      <p className="hist-top"><span>Steps each {secs(h.width)}, simulated time</span><span aria-live="polite">{range ? `${day(range.from)} ${clockTime(range.from)} to ${clockTime(range.to)}: ${plural(range.n, "step")}` : <>{bad > 0 && <><i className="dot hist-bad" aria-hidden="true" /> went wrong. </>}Drag to look closer</>}</span></p>
      <div className="hist" tabIndex={0} role="group" aria-label={`${plural(chart.bars.length, "bar")}, the highest is ${plural(chart.most, "step")}. Arrow keys go from bar to bar, with Shift they take in more, Enter shows only those.`} onKeyDown={keys} onBlur={() => setOn(null)}
        onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); const x = part(e); setOn(null); setDrag([x, x]); }}
        onPointerMove={(e) => { const x = part(e); if (drag) setDrag([drag[0], x]); }}
        onPointerUp={() => { if (drag && range) pick(range.from, range.to); setDrag(null); }} onPointerCancel={() => setDrag(null)}>
        {chart.bars.map((b) => <i key={b.from} className={inside(b) ? "" : "out"} title={`${clockTime(b.from)}: ${plural(b.n, "step")}${b.bad ? `, ${b.bad} went wrong` : ""}`} style={{ left: `${b.x * 100}%`, width: `calc(${b.w * 100}% - 2px)`, height: `${(b.n / chart.most) * 100}%` }}>{b.bad > 0 && <u style={{ height: `${(b.bad / b.n) * 100}%` }} />}</i>)}
        {chart.gaps.map((g) => <span key={g.x} className="cut-out" style={{ left: `${g.x * 100}%`, width: `calc(${g.w * 100}% - 2px)` }}>{g.words}</span>)}
        {drag && drag[0] !== drag[1] && <b className="brush" style={{ left: `${Math.min(...drag) * 100}%`, width: `${Math.abs(drag[1] - drag[0]) * 100}%` }} />}
      </div>
      <div className="hist-axis">{chart.starts.map((s, i) => <time key={s.t} style={{ left: `${s.x * 100}%` }}>{i && day(s.t) === day(chart.starts[i - 1]!.t) ? "" : `${day(s.t).slice(0, 3)} `}{clockTime(s.t).slice(0, 5)}</time>)}</div>
    </div>
  );
}

function Table({ rows, here, f, set, open, toTrace }: { rows: ExploreRow[]; here: ExploreRow | undefined; f: Filters; set: (f: Filters) => void; open: (r: ExploreRow) => void; toTrace: (r: ExploreRow) => void }) {
  const by = f.sort ?? "when", up = f.order === "asc";
  const head = (id: string, name: string) => <th key={id} scope="col" className={id === "when" ? "" : `num c-${id}`} aria-sort={by === id ? (up ? "ascending" : "descending") : "none"}><button onClick={() => set({ ...f, sort: id === "when" ? "" : id, order: by === id && !up ? "asc" : "" })}>{name}<span aria-hidden="true">{by === id ? (up ? " ↑" : " ↓") : ""}</span></button></th>;
  const many = new Set(rows.map((r) => r.lesson)).size > 1;
  return (
    <table className="grid">
      <thead><tr>{head("when", "When")}{many && <th scope="col" className="num c-lesson">Lesson</th>}<th scope="col" className="num">Step</th><th scope="col" className="wide">What it did</th><th scope="col">How it ended</th>{COLUMNS.map(([id, name]) => head(id, name))}</tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.id} aria-selected={r === here} onClick={() => open(r)} onDoubleClick={() => toTrace(r)}>
            <td className="when">{day(r.start).slice(0, 3)} {clockTime(r.start)}</td>
            {many && <td className="num c-lesson">{r.lesson ?? "own"}</td>}
            <td className="num">{r.step}</td>
            <td className="wide"><button onClick={(e) => { e.stopPropagation(); open(r); }}><i className={`dot k-${r.kind}`} aria-hidden="true" />{r.title}</button></td>
            <td className={`ended ${isWrong(r) ? "bad" : "soft"}`}>{r.ended}</td>
            <td className="num c-took">{r.duration === null ? "" : secs(r.duration)}</td>
            <td className="num c-tokens">{num(r.tok_in)}</td>
            <td className="num soft c-cached">{r.cached_share === null ? "" : `${Math.round(r.cached_share * 100)}%`}</td>
            <td className="num">{cost(r.cost)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
