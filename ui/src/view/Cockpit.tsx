import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { api } from "../api/client.ts";
import type { Approval, Cockpit as Seen } from "../api/types.ts";
import { columns, inOrder, sayBudget, sayContext, sayGuards, sayHealth, spent, usd, type Say } from "../lib/cockpit.ts";
import { isOver } from "../lib/derive.ts";
import { num, plural, secs, when } from "../lib/format.ts";
import { useLoad } from "../lib/hooks.ts";
import { GROUPS } from "../lib/layers.ts";
import { GUARD } from "../lib/ways.ts";
import { useNeed } from "./Alerts.tsx";
import { Choice, Failed, Menu, Sheet } from "./bits.tsx";
import { useLab } from "./context.ts";

type Group = "context" | "budget" | "guards" | "health";
const TITLE: Record<Group, string> = { context: "Context: what fits in its head", budget: "Budget: what it may spend", guards: "Guards: what holds it back", health: "Health: is it alive, and does it move" };

// Always there while a session is open: four groups, one line, and the controls of an operator.
export function Cockpit({ named }: { named: boolean }) {
  const { snap, run } = useLab();
  const s = snap.session!, failed = useRef<{ at: number; why: Error } | null>(null);
  // After a failure it waits five seconds before it asks again, whatever else is new on the page.
  const read = useLoad(run ? `cockpit/${run.run.id}` : null, s, () => failed.current && Date.now() - failed.current.at < 5000 ? Promise.reject(failed.current.why) : api.cockpit(run!.run.id).then((d) => { failed.current = null; return d; }, (why: Error) => { failed.current = { at: Date.now(), why }; throw why; }));
  const again = () => { failed.current = null; read.reload(); };
  useEffect(() => { if (!read.error) return; const t = setInterval(read.reload, 5100); return () => clearInterval(t); }, [read.error, read.reload]);
  return <Gauges named={named} seen={read.data} error={read.error} again={again} need={useNeed()} />;
}

export function Gauges({ named = false, seen, error, again, need = 0 }: {
  named?: boolean; seen: Seen | null; error?: string | null; again?: () => void; need?: number;
}) {
  const { snap, run, route, go, lesson, visit, recorded } = useLab();
  const s = snap.session!, lost = !seen && !!error;
  const here = s.runs.filter((x) => x.state === "needs_you").length, others = Math.max(0, need - here);
  const last = seen?.context.squeezes.at(-1), known = useRef<{ run: string; n: number } | null>(null), [fresh, setFresh] = useState(false);
  // Only a squeeze that happens while you look is news. What was there when the page opened is not.
  useEffect(() => {
    if (!seen) return;
    const before = known.current, n = seen.context.squeezes.length;
    known.current = { run: seen.run_id, n };
    if (before?.run === seen.run_id && n > before.n) setFresh(true);
  }, [seen]);
  useEffect(() => { if (!fresh) return; const t = setTimeout(() => setFresh(false), 6000); return () => clearTimeout(t); }, [fresh, last?.id]);
  // Nothing wraps and nothing is cut. If there is room for every small text, all are there. Else they go first, one by one; then every label gets its short form; then the meters go.
  const box = useRef<HTMLElement>(null), fit = () => {
    const el = box.current;
    if (el) for (const level of ["all", "0", "1", "2"]) { el.dataset.fit = level; if (el.scrollWidth <= el.clientWidth && [...el.querySelectorAll<HTMLElement>(".gauge")].every((g) => g.scrollWidth <= g.clientWidth)) break; }
  };
  useLayoutEffect(fit);
  useEffect(() => { if (!box.current) return; const seer = new ResizeObserver(fit); seer.observe(box.current); return () => seer.disconnect(); }, [run?.run.id]);
  if (!run) return null;
  const over = isOver(run.run), open = route.sheet as Group | undefined;
  const cell = (id: Group, name: string, say: Say | null, bar?: ReactNode) => (
    <button className={id === "context" && fresh ? "gauge fresh" : "gauge"} style={id === "context" && last ? ({ "--was": pct(last.before / seen!.context.window) } as CSSProperties) : undefined} data-group={id} aria-expanded={open === id} title={say?.more} onClick={() => go({ sheet: open === id ? undefined : id })}>
      <span className="main"><span className="name">{name}</span>{bar}<b className={say?.tone}>{say ? <><span className="long">{say.value}</span><span className="short">{say.short}</span></> : lost ? "Not read" : "…"}</b></span>{say?.note && <small>{say.note}</small>}
    </button>
  );
  const says = seen && sayContext(seen.context), context = says && fresh && last ? { ...says, value: "Just squeezed", note: `${num(last.before)} to ${num(last.after ?? last.before)} tokens` } : says, budget = seen && sayBudget(seen.budget, over);
  const own = seen && sayHealth(seen.health, run.run, s.stopped), health = own && others && !here && !own.tone && !seen.health.takeovers && !seen.health.retries ? { ...own, note: `${others} other ${others === 1 ? "run needs" : "runs need"} you` } : own;
  return (
    <>
      <section className="cockpit" ref={box} aria-label="What keeps it in line">
        {named && lesson && <button className="link whose" title={`These four are about lesson ${lesson.n}, ${lesson.title}`} onClick={() => visit("trace")}><span className="long">Lesson {lesson.n}</span><span className="short">L{lesson.n}</span></button>}
        {cell("context", "Context", context, context && <Meter parts={[["", context.full]]} line={context.line} />)}
        {cell("budget", "Budget", budget, budget && <Meter parts={[["", budget.used], ["held", budget.held]]} />)}
        {cell("guards", "Guards", seen && sayGuards(seen.guards, run.run.id))}
        {cell("health", "Health", health)}
        {!recorded && <Control />}
      </section>
      {lost && open && Object.hasOwn(TITLE, open) && <Sheet title={TITLE[open]} close={() => go({ sheet: undefined })}><div className="page-body panel-of"><Failed what="This" error={error!} retry={again} /></div></Sheet>}
      {seen && open && Object.hasOwn(TITLE, open) && (
        <Sheet title={TITLE[open]} close={() => go({ sheet: undefined })}>
          <div className="page-body panel-of">{open === "context" ? <Context c={seen.context} /> : open === "budget" ? <Budget b={seen.budget} over={over} /> : open === "guards" ? <Guards g={seen.guards} /> : <Health h={seen.health} others={others} />}</div>
        </Sheet>
      )}
    </>
  );
}
const pct = (n: number) => `${Math.min(100, Math.max(0, n * 100))}%`;
const Meter = ({ parts, line }: { parts: [string, number][]; line?: number }) => <i className="meter" aria-hidden="true">{parts.map(([look, n]) => <i key={look} className={look} style={{ width: pct(n) }} />)}{line !== undefined && <u style={{ left: pct(line) }} />}</i>;

// A step of any run of this session. The panel closes, so that the step is what you see.
function ToStep({ run, step }: { run: string; step: number | null }) {
  const { go, run: here, recorded, snap } = useLab();
  if (step === null || (recorded && !snap.runs[run]?.steps.some((s) => s.step === step))) return null;
  return <button className="link" onClick={() => go({ run, step: String(step), view: "trace", sheet: undefined, cmp: undefined })}>{run === here?.run.id ? "" : `run ${run}, `}step {step}</button>;
}

const H = 170, GAP = 2;
function Context({ c }: { c: Seen["context"] }) {
  const { run } = useLab();
  const cols = columns(c), wide = Math.max(4, Math.min(26, 560 / Math.max(1, cols.length))), y = (n: number) => H - (n / c.window) * H;
  const [at, setAt] = useState<number | null>(null), shown = cols[at ?? cols.length - 1];
  if (!shown) return <p>Nothing was sent to the model yet. Its head has room for {num(c.window)} tokens.</p>;
  const id = run!.run.id;
  return (
    <>
      <p>Everything the model knows must fit in {num(c.window)} tokens. Over the line at {num(c.line)}, older steps become one summary. The newest {c.keep_steps === 1 ? "step stays" : `${c.keep_steps} steps stay`} word for word.</p>
      <svg className="layers" viewBox={`0 0 ${Math.max(560, cols.length * wide)} ${H + 16}`} role="img" aria-label={`Size of the context over ${cols.length} calls. Now ${num(cols.at(-1)!.tokens)} tokens.`} onMouseLeave={() => setAt(null)}>
        {cols.map((col, i) => <g key={i} onMouseEnter={() => setAt(i)}><rect x={i * wide} y={0} width={wide} height={H} fill="transparent" />{col.parts.map((p) => <rect key={p.key} x={i * wide} y={y(p.from + p.tokens)} width={wide - GAP} height={y(p.from) - y(p.from + p.tokens)} fill={`var(--${p.key})`} opacity={at === null || at === i ? 1 : 0.55} />)}{col.squeezed && <path d={`M${i * wide + wide / 2 - 5} ${H + 14}l5-8 5 8z`} fill="var(--ink)" />}</g>)}
        <line x1={0} x2="100%" y1={y(c.line)} y2={y(c.line)} stroke="var(--warn)" strokeDasharray="5 4" /><text x={4} y={y(c.line) - 5}>it squeezes here</text>
      </svg>
      <p className="layers-of"><b>Step {shown.step}: {num(shown.tokens)} tokens</b>{shown.parts.map((p) => <span key={p.key}><i style={{ background: `var(--${p.key})` }} />{GROUPS[p.key]} {num(p.tokens)}</span>)}</p>
      <h3>{c.squeezes.length ? plural(c.squeezes.length, "squeeze") : "No squeeze yet"}</h3>
      {!c.squeezes.length && <p className="soft">It has stayed under the line.</p>}
      {c.squeezes.map((s) => (
        <article key={s.id} className="squeeze">
          <p><b>{num(s.before)} tokens before{s.after !== null && `, ${num(s.after)} after`}</b> <ToStep run={id} step={s.step} /><br /><small>Because {/over/.test(s.why) ? "it was over the line" : s.why}.</small></p>
          <details><summary>{plural(s.gone.length, "piece")} went out, up to step {s.up_to_step}</summary><ul>{s.gone.map((g, i) => <li key={i}>{g.title} <small>{num(g.tokens)} tokens</small></li>)}</ul></details>
          <details><summary>They became one summary, written by the model</summary><pre>{s.summary}</pre></details>
          <details open><summary>{s.kept.length ? `${plural(s.kept.length, "exact fact")} stayed, copied by code` : "No exact facts were kept beside it"}</summary><ul>{s.kept.map((k) => <li key={k} className="mono">{k}</li>)}</ul></details>
        </article>
      ))}
      {c.refused.map((r) => <p key={r.step} className="bad">{r.summary}. <ToStep run={id} step={r.step} /></p>)}
    </>
  );
}

function Budget({ b, over }: { b: Seen["budget"]; over: boolean }) {
  const { run } = useLab();
  const rows = spent(b.calls), most = Math.max(...rows.map((r) => r.cost), 1e-9), id = run!.run.id, all = b.shared, broken = !!all && all.used > all.limit;
  return (
    <>
      {b.reserves
        ? <p>Before each call the worst it can cost is held. If that does not fit under the limit, the call is not sent and the run ends.{all && " All runs of this lesson also share one sum. Each run takes its whole limit out of it before it starts."}</p>
        : <p><b>Nothing is held, because that guard is off.</b> {all ? "Each run looks once, at its start, if its limit is still free in the shared sum, and counts afterwards. Two runs can see the same money." : "The run looks if the next call fits, and counts afterwards."}</p>}
      {broken && <p className="bad"><b>The shared limit is broken, over by {usd(all!.used - all!.limit)}.</b> All runs together used {usd(all!.used)} of {usd(all!.limit)}.</p>}
      <h3>This run</h3>
      <Meter parts={[["", b.used / b.limit], ["held", b.held / b.limit]]} />
      <dl className="kv"><div><dt>Used</dt><dd>{usd(b.used)}</dd></div><div><dt>Held for calls under way</dt><dd>{usd(b.held)}</dd></div><div><dt>{all ? "Left under its own limit" : "Free"}</dt><dd>{usd(Math.max(0, b.limit - b.used - b.held))}</dd></div></dl>
      {b.refused && <p className="bad">{b.refused.summary}. <ToStep run={id} step={b.refused.step} /></p>}
      <Limit key={`run${b.limit}`} name="Limit of this run" now={b.limit} shared={false} off={over} />
      {all && <><h3>All runs together</h3><p className={broken ? "bad" : "soft"}>{usd(all.used)} used, {usd(all.held)} held by runs, {broken ? `${usd(all.used - all.limit)} over the limit` : `${usd(Math.max(0, all.limit - all.used - all.held))} free`}.</p><Limit key={`all${all.limit}`} name="Limit for all runs together" now={all.limit} shared off={over} /></>}
      <h3>Where it went</h3>
      {!rows.length && <p className="soft">Nothing was spent yet.</p>}
      <table className="ledger spent"><tbody>{rows.map((r) => <tr key={r.step}><td><ToStep run={id} step={r.step} /></td><td>{r.what}{r.cached !== null && <small>, {Math.round(r.cached * 100)}% from the cache</small>}</td><td><i className="meter"><i style={{ width: pct(r.cost / most) }} /></i></td><td>{usd(r.cost)}</td></tr>)}</tbody></table>
    </>
  );
}
function Limit({ name, now, shared, off }: { name: string; now: number; shared: boolean; off: boolean }) {
  const { act, run, recorded } = useLab();
  const [text, setText] = useState(String(now)), next = Number(text);
  if (recorded) return <p>{name}: {usd(now)}</p>;
  const ok = Number.isFinite(next) && next > 0 && next !== now;
  return (
    <form className="limit" onSubmit={(e) => { e.preventDefault(); if (ok) void act("The new limit", () => api.setLimit(run!.run.id, next, shared)); }}>
      <label>{name}, in dollars<input inputMode="decimal" value={text} disabled={off} onChange={(e) => setText(e.target.value)} /></label>
      <button className="btn line" disabled={off || !ok}>Set</button>{off && <small>The run is over.</small>}
    </form>
  );
}

function Guards({ g }: { g: Seen["guards"] }) {
  const { lesson, variant, startLesson, snap, recorded } = useLab();
  const flip = (name: string, on: boolean) => lesson && void startLesson(lesson.id, variant, { ...snap.session!.guards, [name]: on });
  const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
  return (
    <>
      <p>Code checks the agent at these places, whatever the model says. “Stepped in” means that the log shows it.</p>
      <ul className="guards">{inOrder(g).map((x) => {
        const [does, without] = x.about.split(" Off: ");
        return (
          <li key={x.name} data-on={x.on} className={x.on && !x.hits.length ? "quiet" : ""}>
            <p><b>{cap(GUARD[x.name] ?? x.name.replaceAll("_", " "))}</b>{!x.on ? <span className="pill bad">Off</span> : x.hits.length ? <span className="pill good">Stepped in {x.hits.length === 1 ? "once" : `${x.hits.length} times`}</span> : <span className="pill">On</span>}</p>
            <p className="soft">{x.on ? does : `Off: ${without}`}</p>
            {x.hits.length > 0 && <><ul>{x.hits.slice(0, 5).map((h) => <li key={h.event_seq}>{h.what}. <ToStep run={h.run_id} step={h.step} /></li>)}</ul>{x.hits.length > 5 && <p className="soft">And {x.hits.length - 5} more.</p>}<p><b>Without it:</b> {x.without}</p></>}
            {!recorded && lesson && <button className="link" onClick={() => flip(x.name, !x.on)}>{x.on ? "Start again without it" : "Start again with it"}</button>}
          </li>
        );
      })}</ul>
    </>
  );
}

function Health({ h, others }: { h: Seen["health"]; others: number }) {
  const { run, snap, visit } = useLab();
  const say = sayHealth(h, run!.run, snap.session!.stopped);
  const rows: [string, string][] = [
    ["Worker", h.worker ? `Worker ${h.worker.n}, ${h.worker.state}` : "none yet"],
    ["Lease left", h.lease_left === null ? "no lease: nobody works on it now" : `${secs(h.lease_left)} of ${secs(h.lease_seconds)}. If it runs out, another worker may take the run`],
    ["Asleep until", h.wake_at ? when(h.wake_at) : "not asleep on a timer"],
    ...(h.wait_reason ? [["Waits because", h.wait_reason] as [string, string]] : []),
    ["Steps without news", `${h.idle_steps}. At ${h.idle_limit} it counts as stuck`],
    ["Told that it is stuck", plural(h.nudges, "time")],
    ["Calls tried again", num(h.retries)],
    ["Workers replaced", num(h.takeovers)],
    ["Steps", `at step ${h.step}, and ${h.max_steps} is the end`],
  ];
  return <><p><b className={say.tone}>{say.value}</b>{say.note && `, ${say.note}`}</p>{others > 0 && <p>{plural(others, "other run")} {others === 1 ? "needs" : "need"} you. <button className="link" onClick={() => visit("monitor")}>Open Monitor</button></p>}<dl className="kv">{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl></>;
}

// What an operator can do, in one place. Each of these is a request to the lab; the worker carries it out.
function Control() {
  const { snap, run, act, playAll, atSim } = useLab();
  const s = snap.session!, r = run!.run, over = isOver(r), playing = !over && r.pause_mode === "play";
  const waits = s.runs.flatMap((x) => snap.runs[x.id]?.approvals.filter((a) => a.state === "open") ?? []);
  const asks = waits.every((a) => a.kind === "action") ? `${waits.length} to approve` : plural(waits.length, "question");
  const hand = !over && r.pause_mode !== "play" && r.lease_gen > 0, [text, setText] = useState("");
  const ctl = (say: string, what: Parameters<typeof api.control>[1]) => void act(say, () => api.control(r.id, what));
  return (
    <Menu right name="Take control" className={waits.length ? "btn warn" : "btn line"} label={<span><span className="long">{waits.length ? asks : "Take control"}</span><span className="short">{waits.length || "Act"}</span> ▾</span>}>
      {(close) => (
        <>
          {waits.map((a) => <Waiting key={a.id} a={a} off={atSim !== null} />)}
          {s.stopped ? <Choice title="Allow everything again" onClick={() => { close(); ctl("Allowing everything", "start_all"); }}>Runs and timers go on where they were.</Choice> : (<>{hand ? (
            <>
              <p className="soft">It is in your hands. It moves only when you say so.</p>
              <Choice title="One part" onClick={() => ctl("One part", "phase")}>The smallest move there is.</Choice>
              <Choice title="One step" onClick={() => ctl("One step", "step")}>One answer of the model, and what comes of it.</Choice>
              <form className="limit" onSubmit={(e) => { e.preventDefault(); if (text.trim()) void act("Your words", () => api.message(s.id, r.id, text.trim())).then((ok) => ok && setText("")); }}><input aria-label="Tell it what to do" placeholder="Tell it what to do" value={text} onChange={(e) => setText(e.target.value)} /><button className="btn line" disabled={!text.trim()}>Tell</button></form>
              <Choice title="Give it back" onClick={() => { close(); playAll("play"); }}>It goes on by itself.</Choice>
            </>
          ) : (
            <>
              <Choice title={playing ? "Pause" : "Go on"} disabled={over} onClick={() => { close(); playAll(playing ? "pause" : "play"); }}>{playing ? "It stands still after this part. Nothing is lost." : "It goes on by itself."}</Choice>
              <Choice title="Take over by hand" disabled={over} onClick={() => playAll("pause")}>It stands still, and you move it part by part.</Choice>
            </>
          )}
            <Choice title="Stop this run" disabled={over} onClick={() => { close(); ctl("Stopping the run", "cancel"); }}>For good. What is under way is finished first.</Choice>
            <Choice title={<span className="bad">Stop everything</span>} onClick={() => { close(); ctl("Stopping everything", "stop_all"); }}>All lessons, all timers, until you allow it again.</Choice>
          </>)}
        </>
      )}
    </Menu>
  );
}
function Waiting({ a, off }: { a: Approval; off: boolean }) {
  const { act, visit } = useLab(), [sent, setSent] = useState(false);
  const yes = (d: "approve" | "deny") => () => { setSent(true); void act("Your answer", async () => { if ((await api.decide(a.id, d, a.args_hash) as Partial<Approval> | null)?.state === "expired") throw new Error("It came too late: the question ran out. If it is still needed, it asks you again."); }).then((ok) => ok || setSent(false)); };
  return <div className="waiting"><p>{a.shown_text}</p>{a.kind === "action" ? <div className="row"><button className="btn line" disabled={off || sent} onClick={yes("approve")}>Approve</button><button className="btn line" disabled={off || sent} onClick={yes("deny")}>Refuse</button></div> : <button className="link" onClick={() => visit("trace")}>Answer in the chat</button>}</div>;
}
