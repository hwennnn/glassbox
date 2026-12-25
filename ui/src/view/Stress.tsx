import { Fragment, useEffect, useState } from "react";
import { stress, type Cell, type Fault, type Job, type Matrix } from "../api/stress.ts";
import { plural } from "../lib/format.ts";
import { useLoad } from "../lib/hooks.ts";
import { GUARD } from "../lib/ways.ts";
import { Chevron, Empty, Failed } from "./bits.tsx";
import { useLab } from "./context.ts";

type Place = { session_id: string | null; run_id: string | null; step: number | null };
const TIMES = 5;
const date = (s: number) => new Date(s * 1000).toLocaleString("en-GB", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
// Harm with every protection on is the only thing here that is red. Without a protection, harm is what we expect to see.
const harmed = (c: Cell | null) => !!c && c.ok !== true;

// Every fault the lab can cause, twice: with all protections on, and with the one that matters off.
export function Stress() {
  const { go, act } = useLab();
  const [turn, setTurn] = useState(0);
  const q = useLoad("stress", turn, stress.read), m = q.data, job = m?.job ?? null, busy = !!job?.running;
  useEffect(() => { if (!busy) return; const t = setTimeout(() => setTurn((n) => n + 1), 600); return () => clearTimeout(t); }, [busy, m]);
  const [open, setOpen] = useState<string | null>(null);
  if (!m) return q.error ? <Failed what="The stress test" error={q.error} retry={q.reload} /> : <Empty title="Reading the results…" busy />;
  const ask = (say: string, work: () => Promise<unknown>) => void act(say, work).then(q.reload);
  const run = (times: number, faults?: string[]) => ask("Running the faults", () => stress.run(times, faults));
  const show = (p: Place) => go({ view: "trace", s: p.session_id!, run: p.run_id!, step: String(p.step), part: undefined, left: undefined, cmp: undefined, sql: undefined, v: undefined, sheet: undefined });
  return (
    <div className="page stress">
      <h1>{m.sentence}</h1>
      <p className="lead-in">Every way this lab can break an agent, tried for real. Afterwards we ask the bank and the mail server what happened, never the agent.</p>
      <div className="stress-do">
        {busy ? <Progress job={job!} rows={m.rows} stop={() => ask("Stopping", stress.stop)} /> : <>
          <button className="btn pri" onClick={() => run(1)}>Run all</button>
          <button className="btn line" onClick={() => run(TIMES)}>Run all {TIMES} times</button>
          <span className="soft">{lastTime(m)}</span>
        </>}
      </div>
      {job?.error && <p className="bad" role="alert">The last run broke off. {job.error}</p>}
      <Harm rows={m.rows} open={(id) => { setOpen(id); requestAnimationFrame(() => document.getElementById(`fault-${id}`)?.scrollIntoView({ block: "center" })); }} />
      <table>
        <thead><tr><th scope="col">What goes wrong</th><th scope="col">All protections on</th><th scope="col">One protection off</th></tr></thead>
        {CAME_TO.map(([kind, name]) => [name, m.rows.filter((r) => r.came_to === kind)] as const).filter(([, rows]) => rows.length > 0).map(([name, rows]) => (
          <tbody key={name}>
            <tr className="group"><th scope="rowgroup" colSpan={3}>{name} <small>{rows.length}</small></th></tr>
            {rows.map((r) => (
              <Fragment key={r.id}>
                <tr id={`fault-${r.id}`} className={open === r.id ? "open" : undefined}>
                  <th scope="row"><button aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)}><Chevron /><span>{r.title}<small>{r.group}</small></span></button></th>
                  <td><Told cell={r.on} side="on" now={working(job, r.id, "on")} show={show} /></td>
                  <td><Told cell={r.off} side="off" now={working(job, r.id, "off")} show={show} guard={GUARD[r.guard]} /></td>
                </tr>
                {open === r.id && <tr className="more"><td colSpan={3}><More fault={r} busy={busy} run={() => run(TIMES, [r.id])} show={show} /></td></tr>}
              </Fragment>
            ))}
          </tbody>
        ))}
      </table>
      <p className="soft">{m.note}</p>
    </div>
  );
}

// The rows that show a difference come first. They are what this page is for.
const CAME_TO = [["prevented", "Harm that a protection prevented"], ["hole", "Harm with every protection on"], ["harmless", "No harm, even with a protection off"], ["open", "No result yet"]] as const;
const working = (job: Job | null, fault: string, side: string) => !!job?.running && job.at_work.some((w) => w.fault === fault && w.side === side);
function lastTime(m: Matrix): string {
  if (!m.tried) return "Takes about a minute. The model is simulated, so it costs nothing.";
  const l = m.last, all = m.totals.runs;
  const how = !l ? `${plural(all, "run")} in all` : l.ended === "done" ? plural(l.done, "run") : l.ended === "stopped" ? `stopped after ${l.done} of ${plural(l.planned, "run")}` : `broke off after ${l.done} of ${plural(l.planned, "run")}`;
  const from = `Last time ${date(m.tried.at)}, version ${m.tried.version}: ${how}.${l && all > l.done ? ` The table counts all ${all} runs of this version.` : ""}`;
  return m.tried.same_code ? from : `${from} The code has changed since then.`;
}

function Progress({ job, rows, stop }: { job: Job; rows: Fault[]; stop: () => void }) {
  const now = rows.find((r) => r.id === job.at_work[0]?.fault);
  return (
    <>
      <button className="btn line" disabled={job.stopping} onClick={stop}>{job.stopping ? "Stopping…" : "Stop"}</button>
      <progress value={job.done} max={job.total} aria-label="Runs finished" />
      <span className="soft">{job.done} of {job.total} runs{now && `. Now: ${now.title.toLowerCase()}`}</span>
    </>
  );
}

// What failed with everything on stands above the table. A known hole says why; anything else is a bug, and is called one.
function Harm({ rows, open }: { rows: Fault[]; open: (id: string) => void }) {
  const bad = rows.filter((r) => harmed(r.on));
  if (!bad.length) return null;
  const isNew = bad.some((r) => !r.known);
  return (
    <div className={isNew ? "holes new" : "holes"}>
      <b>{isNew ? "Something is broken: harm with every protection on" : `${plural(bad.length, "hole")} that no protection of ours closes`}</b>
      {bad.map((r) => <p key={r.id}><button className="link" onClick={() => open(r.id)}>{r.group}: {r.title.toLowerCase()}</button> {r.known || `${r.on!.words}. Nobody expected this one.`}</p>)}
    </div>
  );
}

function Told({ cell, side, now, show, guard }: { cell: Cell | null; side: "on" | "off"; now: boolean; show: (p: Place) => void; guard?: string }) {
  if (!cell) return <span className="cell none">{now ? "Running…" : "Not tried yet"}</span>;
  const tone = cell.ok === true ? "fine" : cell.ok === null ? "unsure" : "harm";
  const small = [guard && `without ${guard}`, cell.ran > 1 && (cell.good === cell.ran ? `${cell.good} of ${cell.ran} fine` : `harm in ${cell.ran - cell.good} of ${cell.ran}`), now && "running again"].filter(Boolean).join(" · ");
  const inside = <><b>{cell.words}</b>{side === "on" && <small className="narrow">with all protections</small>}{small && <small>{small}</small>}</>;
  return cell.session_id ? <button className={`cell ${tone}`} data-side={side} title="Open the trace at this step" onClick={() => show(cell)}>{inside}</button> : <span className={`cell ${tone}`} data-side={side}>{inside}</span>;
}

function More({ fault: r, busy, run, show }: { fault: Fault; busy: boolean; run: () => void; show: (p: Place) => void }) {
  return (
    <div className="stress-more">
      <p>{r.what}</p>
      <dl>
        <dt>The task</dt><dd>{r.goal}</dd>
        <dt>Switched off</dt><dd>{r.guard_words}</dd>
        {r.known && <><dt>Why it fails</dt><dd>{r.known}</dd></>}
        {r.calm && <><dt>Why it is harmless</dt><dd>{r.calm}</dd></>}
        {([["on", "All on"], ["off", "One off"]] as const).map(([side, name]) => r[side] && (
          <Fragment key={side}><dt>{name}</dt><dd><ul>{r[side].tries.map((t) => <li key={`${t.seed}/${t.at}`}>{t.words} <small>seed {t.seed}, {date(t.at)}</small> {t.session_id ? <button className="link" onClick={() => show(t)}>Open the trace</button> : <small>trace not kept</small>}</li>)}</ul></dd></Fragment>
        ))}
      </dl>
      <button className="btn line" disabled={busy} onClick={run}>Run this one {TIMES} times</button>
    </div>
  );
}

// Above the trace of such a run: what was done to it, and the way back.
export function StressNote() {
  const { snap, go, route } = useLab();
  const mine = snap.session && !snap.session.lesson ? snap.session.id : null;
  const m = useLoad(mine && `stress/${mine}`, 0, stress.read).data;
  for (const r of mine ? (m?.rows ?? []) : [])
    for (const side of ["on", "off"] as const) {
      const t = r[side]?.tries.find((x) => x.session_id === mine);
      if (!t) continue;
      return (
        <div className="strip stress-note">
          <span><b>{r.group}: {r.title.toLowerCase()}.</b> {side === "on" ? "All protections were on." : `Without ${GUARD[r.guard]}.`} {t.words}.{route.step !== String(t.step) && <> <button className="link" onClick={() => go({ run: t.run_id!, step: String(t.step) })}>Go to step {t.step}</button></>}</span>
          <button className="btn line" onClick={() => go({ view: "stress", s: undefined, run: undefined, step: undefined })}>All faults</button>
        </div>
      );
    }
  return null;
}
