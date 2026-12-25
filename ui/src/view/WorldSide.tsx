import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client.ts";
import type { Approval, LabEvent, RunStateAt, WorldRow } from "../api/types.ts";
import { bytes, clockTime, cost, dayTime, money, plural, show, words } from "../lib/format.ts";
import { twiceIn, worldAt } from "../lib/derive.ts";
import { useBlob, useLoad, useStored } from "../lib/hooks.ts";
import { Empty, Failed, Section } from "./bits.tsx";
import { useLab } from "./context.ts";

// The left side: the agent and its world. Everything here can be looked at as it was at an earlier event.
export function WorldSide() {
  const { snap, run, at } = useLab();
  const seq = at ?? snap.events.at(-1)?.seq ?? 0;
  const state = useLoad(run ? run.run.id : null, seq, () => api.stateAt(run!.run.id, seq));
  return (
    <section className="left" aria-label="Agent and world">
      <Guide />
      <PlanBar state={state.data} />
      <Chat />
      <Ledgers state={state.data} />
    </section>
  );
}

function Guide() {
  const { lesson, snap, startLesson } = useLab();
  const [open, setOpen] = useStored("guide", "open");
  if (!lesson) return null;
  const g = lesson.guide;
  const off = g.off && snap.session!.guards[g.off.guard] === false;
  return (
    <details className="guide" open={open === "open"} onToggle={(e) => setOpen(e.currentTarget.open ? "open" : "closed")}>
      <summary><b>{lesson.title}</b> <span className="dim">{lesson.one_line}</span></summary>
      <dl>
        <dt>Do</dt><dd><ol>{g.do.map((t) => <li key={t}>{t}</li>)}</ol></dd>
        <dt>Watch</dt><dd><ul>{g.watch.map((t) => <li key={t}>{t}</li>)}</ul></dd>
        {g.off && (
          <>
            <dt>Then</dt>
            <dd>{off
              ? <><b>{words(g.off.guard)}</b> is off. {g.off.say} <button className="textb" onClick={() => void startLesson(lesson.id)}>Start again with it on</button></>
              : <><button className="textb" onClick={() => void startLesson(lesson.id, { ...snap.session!.guards, [g.off!.guard]: false })}>Start again with {words(g.off.guard)} off</button> {g.off.say}</>}</dd>
          </>
        )}
      </dl>
    </details>
  );
}

const SIGN = { done: "✓", doing: "▸", todo: "·", blocked: "✕" };
function PlanBar({ state }: { state: RunStateAt | null }) {
  const { run } = useLab();
  if (!run) return null;
  const plan = state?.plan ?? [];
  const done = plan.filter((p) => p.state === "done").length;
  const now = plan.find((p) => p.state === "doing") ?? plan.find((p) => p.state === "todo");
  const b = state?.budget;
  return (
    <details className="plan">
      <summary><b>Plan</b> {plan.length ? <><span className="count">{done} of {plan.length} done.</span> <span className="dim">{now && `Now: ${now.text}`}</span></> : <span className="dim">not written yet</span>}</summary>
      <p className="goal"><span className="dim">Goal</span> {run.run.goal}</p>
      <ul>{plan.map((p, i) => <li key={i} className={p.state}><span aria-hidden="true" className="mono">{SIGN[p.state] ?? "·"}</span> {p.text} <span className="sr">({p.state})</span></li>)}</ul>
      {state && state.pinned.length > 0 && <><h4>Pinned facts</h4><dl className="kv">{state.pinned.map((p) => <div key={p.key}><dt>{p.key}</dt><dd>{p.value}</dd></div>)}</dl></>}
      {b && <p className="dim budget">Budget: used {cost(b.used)}, reserved {cost(b.reserved)}, limit {cost(b.limit)}</p>}
    </details>
  );
}

function Chat() {
  const { snap, run, at, act } = useLab();
  const [text, setText] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const end = at ?? Infinity;
  const talk = useMemo(() => snap.events.filter((e) => e.type.startsWith("message") && e.seq <= end), [snap.events, end]);
  const asks = snap.approvals.filter((a) => at === null || snap.events.some((e) => e.seq <= at && e.at_sim >= a.at_sim));
  const rows: ({ at: number } & ({ e: LabEvent } | { a: Approval }))[] = [...talk.map((e) => ({ at: e.at_sim, e })), ...asks.map((a) => ({ at: a.at_sim, a }))].sort((x, y) => x.at - y.at);
  const waiting = asks.filter((a) => a.state === "waiting").length;
  // Stay at the newest message. The full text of a message is read after its row is there, so watch the height.
  useEffect(() => {
    const el = box.current!, inner = el.firstElementChild!;
    const down = () => el.scrollTo(0, el.scrollHeight);
    down();
    const ro = new ResizeObserver(down);
    ro.observe(inner);
    return () => ro.disconnect();
  }, [rows.length, waiting]);
  const agent = run?.run.agent ?? "agent";
  const send = async () => {
    const t = text.trim();
    if (t && (await act("Sending the message", () => api.message(snap.session!.id, agent, t)))) setText("");
  };
  return (
    <section className={waiting ? "chat asked" : "chat"} aria-label="Chat with the agent">
      <div className="talk" ref={box} tabIndex={0} aria-live="polite"><div>
        {rows.length === 0 && <p className="dim">No messages yet. You are the shop's owner.</p>}
        {rows.map((r) => ("e" in r ? <Said key={r.e.seq} e={r.e} /> : <Ask key={r.a.id} a={r.a} />))}
      </div></div>
      <form onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <textarea rows={1} value={text} aria-label={`Write to ${agent}`} placeholder={at === null ? `Write to ${agent} as the owner` : "Follow live to write"} disabled={at !== null || snap.session!.stopped}
          onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(); } }} />
        <button disabled={!text.trim() || at !== null}>Send</button>
      </form>
    </section>
  );
}
function Said({ e }: { e: LabEvent }) {
  const { openStep } = useLab();
  const full = useBlob(e.payload_ref);
  const owner = e.actor === "owner";
  return (
    <article className={owner ? "said owner" : "said"}>
      <header><b>{owner ? "You" : e.actor}</b> <time className="dim">{clockTime(e.at_sim)}</time>{!!e.step && e.run_id && <button className="textb" onClick={() => openStep(e.run_id!, e.step!)}>step {e.step}</button>}</header>
      <p>{full.data ?? e.summary}</p>
    </article>
  );
}
function Ask({ a }: { a: Approval }) {
  const { act, openStep, at } = useLab();
  const word = { waiting: "Your yes is needed", approved: "You said yes", used: "You said yes, and it was used", denied: "You said no", expired: "The question ran out of time" }[a.state] ?? a.state;
  const decide = (d: "approve" | "deny") => () => void act(d === "approve" ? "The yes" : "The no", () => api.decide(a.id, d, a.args_hash));
  return (
    <article className={`ask ${a.state}`} aria-label={word}>
      <header><b>{word}</b> <time className="dim">{clockTime(a.at_sim)}</time><button className="textb" onClick={() => openStep(a.run_id, a.step)}>step {a.step}</button></header>
      <p>{a.shown_text}</p>
      <Args value={a.args} />
      {a.state === "waiting" && (
        <>
          <p className="dim">The yes covers exactly these values{a.expires_at ? `, until ${dayTime(a.expires_at)}` : ""}. Fingerprint <span className="mono">{a.args_hash.slice(0, 12)}</span></p>
          <div className="row"><button className="main" disabled={at !== null} onClick={decide("approve")}>Approve</button><button disabled={at !== null} onClick={decide("deny")}>Refuse</button></div>
        </>
      )}
    </article>
  );
}
export function Args({ value }: { value: unknown }) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return <pre className="wrap">{show(value)}</pre>;
  const entries = Object.entries(value);
  if (!entries.length) return <p className="dim">no arguments</p>;
  return <dl className="kv">{entries.map(([k, v]) => <div key={k}><dt>{k}</dt><dd className="mono">{show(v)}</dd></div>)}</dl>;
}

type Cell = (r: WorldRow) => string;
const f = (name: string): Cell => (r) => (r[name] === undefined || r[name] === null ? "" : String(r[name]));
const SERVICES: { key: "bank" | "mail" | "texts" | "orders" | "inbox" | "documents"; name: string; tools: RegExp; main: Cell; side: Cell; empty: string }[] = [
  { key: "bank", name: "Bank", tools: /bank|pay/, main: (r) => `${f("payee")(r)}  ${f("ref")(r)}`, side: (r) => money(Number(r.amount)), empty: "No payment yet" },
  { key: "mail", name: "Mail sent", tools: /mail/, main: f("subject"), side: f("to"), empty: "Nothing sent yet" },
  { key: "texts", name: "Texts sent", tools: /text|sms/, main: f("text"), side: f("to"), empty: "Nothing sent yet" },
  { key: "orders", name: "Orders", tools: /order/, main: (r) => `${r.id}  ${f("title")(r)}`, side: (r) => `${f("status")(r)}, v${f("version")(r)}`, empty: "No orders" },
  { key: "inbox", name: "Inbox", tools: /inbox/, main: f("subject"), side: f("from"), empty: "No mail" },
  { key: "documents", name: "Documents", tools: /doc/, main: f("title"), side: f("trust"), empty: "No documents" },
];
function Ledgers({ state }: { state: RunStateAt | null }) {
  const { snap, atSim } = useLab();
  const world = useMemo(() => snap.world && worldAt(snap.world, atSim), [snap.world, atSim]);
  // Intents whose last word in the journal is "unknown": the world may or may not have changed.
  const unknown = useMemo(() => {
    const last = new Map<string, RunStateAt["journal"][number]>();
    for (const j of state?.journal ?? []) last.set(j.op_id, j);
    return [...last.values()].filter((j) => j.phase === "unknown");
  }, [state]);
  if (!world) return snap.error ? <Failed what="The world" error={snap.error.message} /> : <Empty title="Reading the world…" busy />;
  return (
    <div className="ledgers" tabIndex={0} aria-label="Services">
      {SERVICES.filter((s) => s.key !== "documents" || world.documents.length > 0).map((s) => {
        const rows = [...(world[s.key] ?? [])].sort((a, b) => b.at_sim - a.at_sim);
        const twice = twiceIn(s.key, rows);
        const open = unknown.filter((u) => s.tools.test(u.tool));
        return (
          <Section key={s.key} title={s.name} count={rows.length} aside={<>
            {twice.size > 0 && <span className="tag bad">✕ happened twice</span>}
            {open.length > 0 && <span className="tag warn">? {plural(open.length, "unknown", "unknown")}</span>}
            {s.key === "bank" && world.bank_balance !== null && <span className="mono">{money(world.bank_balance)}</span>}</>}>
            {rows.length === 0 && open.length === 0 && <p className="none">{s.empty}</p>}
            <ul className="rows">
              {open.map((u) => <UnknownRow key={u.op_id} step={u.step} tool={u.tool} />)}
              {rows.map((r) => <Row key={`${r.id}/${r.op_id}`} r={r} main={s.main(r)} side={s.side(r)} twice={twice.has(r.id)} service={s.key} />)}
            </ul>
          </Section>
        );
      })}
      <Files />
    </div>
  );
}
function UnknownRow({ step, tool }: { step: number; tool: string }) {
  const { run, openStep } = useLab();
  return <li className="unknown"><button onClick={() => openStep(run!.run.id, step, "actions")}><span className="flag">?</span><span className="m">{tool}: sent, and nobody knows if it happened</span><span className="where">step {step}</span></button></li>;
}
function Row({ r, main, side, twice, service }: { r: WorldRow; main: string; side: string; twice: boolean; service: string }) {
  const { openStep, route } = useLab();
  const made = r.run_id && r.step;
  const inside = <>{twice && <span className="flag" title="This effect stands twice">2×</span>}<span className="m">{main || r.id}</span><span className="s">{side}</span><span className="where">{made ? `step ${r.step}` : ""}</span></>;
  const here = made && route.run === r.run_id && route.step === String(r.step);
  return (
    <li className={`${twice ? "twice" : ""} ${here ? "here" : ""}`} data-row={`${service}/${r.id}`}>
      {made ? <button onClick={() => openStep(r.run_id!, r.step!, "actions")}>{inside}</button> : <div title="It was there before the run">{inside}</div>}
    </li>
  );
}

function Files() {
  const { run, act, atSim, snap } = useLab();
  const [open, setOpen] = useState<string | null>(null);
  const id = run?.run.id ?? null;
  const v = useLoad(id, snap.events.length, () => api.volume(id!));
  const file = useLoad(open && id ? `${id}/${open}` : null, 0, () => api.volume(id!, open!));
  if (!id) return null;
  const files = (v.data?.files ?? []).filter((x) => atSim === null || x.at_sim <= atSim);
  const points = (v.data?.checkpoints ?? []).filter((x) => atSim === null || x.at_sim <= atSim);
  const go = (say: string, what: "checkpoint" | "clone" | "sleep") => () => void act(say, () => api.volumeDo(id, what)).then(v.reload);
  return (
    <Section title="Volume" count={files.length} aside={<>{v.data?.state === "asleep" && <span className="tag">asleep</span>}
      <button className="textb" title="Copy the disk as it is now" onClick={go("The checkpoint", "checkpoint")}>checkpoint</button>
      <button className="textb" title="Make a second disk from this one" onClick={go("The clone", "clone")}>clone</button></>}>
      {v.error && <p className="none">{v.error}</p>}
      {v.data && !files.length && !points.length && <p className="none">The agent's disk is empty</p>}
      <ul className="rows">
        {files.map((x) => (
          <li key={x.path}>
            <button aria-expanded={open === x.path} onClick={() => setOpen(open === x.path ? null : x.path)}><span className="m mono">{x.path}</span><span className="s">{bytes(x.bytes)}</span><span className="where">{clockTime(x.at_sim)}</span></button>
            {open === x.path && (file.error ? <p className="none">{file.error}</p> : <pre className="wrap" tabIndex={0}>{file.data?.text ?? "Reading…"}</pre>)}
          </li>
        ))}
        {points.map((c) => <li key={c.id}><div><span className="m">Checkpoint {c.note || c.id}</span><span className="s">{bytes(c.bytes)}</span><span className="where">{clockTime(c.at_sim)}</span></div></li>)}
      </ul>
    </Section>
  );
}
