import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client.ts";
import type { Approval, LabEvent, RunRow, RunStateAt, Variant, WorldRow } from "../api/types.ts";
import { bytes, clockTime, cost, dayTime, money, plural, show } from "../lib/format.ts";
import { twiceIn, worldAt } from "../lib/derive.ts";
import { guideOf, SAY, seeStep } from "../lib/guides.ts";
import { useLoad, useStored } from "../lib/hooks.ts";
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
  const { lesson, snap, startLesson, route, run, act, at, go, openStep } = useLab();
  const [open, setOpen] = useStored("guide", "open");
  if (!lesson) return null;
  const off = Object.entries(snap.session!.guards).flatMap(([g, on]) => (on ? [] : [g])).sort().join();
  const same = (v: Variant) => [...v.guards_off].sort().join() === off;
  // The address keeps which variant was started. Two of them can have the same guards and other faults.
  const asked = route.v === undefined ? undefined : lesson.variants[Number(route.v)];
  const now = asked && same(asked) ? Number(route.v) : lesson.variants.findIndex(same);
  const variant = lesson.variants[now];
  const guide = guideOf(lesson.n, now);
  const say = SAY[lesson.n] ?? [];
  const HAND = "By hand: ";
  const hints = lesson.look_at.filter((t) => t.startsWith(HAND)).map((t) => t.charAt(HAND.length).toUpperCase() + t.slice(HAND.length + 1));
  const todo = [...guide.todo, ...hints];
  // The place where the point can be seen. With two runs it may be in either.
  const places = guide.see.map((s) => { for (const r of [run, ...Object.values(snap.runs)]) { const step = r && seeStep(s, r.steps); if (step) return { ...s, run: r.run.id, step: step.step }; } return { ...s, run: null, step: 0 }; });
  return (
    <details className="guide" open={open === "open"} onToggle={(e) => setOpen(e.currentTarget.open ? "open" : "closed")}>
      <summary><b>{lesson.title}{lesson.title.endsWith("?") ? "" : "."}</b> <span className="dim">{lesson.one_line}</span></summary>
      <dl>
        <dt>Now</dt><dd>{variant ? <><b>{variant.name}.</b> {variant.expect}</> : "Your own choice of guards."}</dd>
        <dt>Do</dt><dd><ol>{todo.map((t) => <li key={t}>{t}</li>)}</ol></dd>
        {say.length > 0 && <><dt>Say</dt><dd className="phrases">{say.map((t) => <button key={t} disabled={at !== null || !run} title={`Send it as the owner: ${t}`} onClick={() => void act("Sending the message", () => api.message(snap.session!.id, run!.run.id, t))}>{t}</button>)}</dd></>}
        {places.length > 0 && <><dt>See</dt><dd><ul className="places">{places.map((p) => <li key={p.say}>{p.run ? <button className="textb" onClick={() => openStep(p.run!, p.step, p.tab)}>{p.say}</button> : <span className="dim">{p.say}{typeof p.at === "number" ? `, at step ${p.at}` : ""}</span>}</li>)}</ul></dd></>}
        {lesson.variants.length > 1 && <><dt>Then</dt><dd><ul>{lesson.variants.map((v, i) => i !== now && <li key={v.name}><button className="textb" title={v.expect} onClick={() => void startLesson(lesson.id, i)}>{v.guards_off.length ? "Guard off" : "Guards on"}: {v.name}</button></li>)}</ul></dd></>}
        <dt>Why</dt><dd><ul>{lesson.look_at.filter((t) => !t.startsWith(HAND)).map((t) => <li key={t}>{t}</li>)}</ul><button className="textb" onClick={() => go({ doc: lesson.page, page: undefined, q: undefined })}>Read the lesson page</button></dd>
      </dl>
    </details>
  );
}

function PlanBar({ state }: { state: RunStateAt | null }) {
  const { run } = useLab();
  if (!run) return null;
  const plan = state?.plan ?? [], b = state?.budget, pinned = state?.pinned ?? [];
  return (
    <details className="plan">
      <summary><b>Plan and pinned facts</b> <span className="dim">{plural(plan.length, "item")}, {plural(pinned.length, "fact")}{b && `, spent ${cost(b.used)} of ${cost(b.limit)}`}</span></summary>
      <p className="goal"><span className="dim">Goal</span> {run.run.goal}</p>
      {plan.length ? <ol className="planlist">{plan.map((p, i) => <li key={i}>{p}</li>)}</ol> : <p className="none">No plan is written yet.</p>}
      {pinned.length > 0 && <><h4>Pinned facts, copied by code</h4><ul className="pins">{pinned.map((p) => <li key={p.key}>{p.value}</li>)}</ul></>}
    </details>
  );
}

function Chat() {
  const { snap, run, at, atSim, act } = useLab();
  const [text, setText] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const end = at ?? Infinity;
  const asks = useMemo(() => Object.values(snap.runs).flatMap((r) => r.approvals).filter((a) => atSim === null || a.at_sim <= atSim), [snap.runs, atSim]);
  const rows = useMemo(() => talkOf(snap.events.filter((e) => e.seq <= end), snap.world?.mail.filter((m) => atSim === null || m.at_sim <= atSim) ?? [], asks, run?.run ?? null), [snap.events, snap.world, asks, end, atSim, run]);
  const waiting = asks.filter((a) => a.state === "open").length;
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
    if (t && (await act("Sending the message", () => api.message(snap.session!.id, run?.run.id ?? agent, t)))) setText("");
  };
  return (
    <section className={waiting ? "chat asked" : "chat"} aria-label="Chat with the agent">
      <div className="talk" ref={box} tabIndex={0} aria-live="polite"><div>
        {rows.length === 0 && <p className="dim">No messages yet. You are the shop's owner.</p>}
        {rows.map((r) => ("ask" in r ? <Ask key={r.key} a={r.ask} /> : <Said key={r.key} s={r} />))}
      </div></div>
      <form onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <textarea rows={1} value={text} aria-label={`Write to ${agent}`} placeholder={at === null ? `Write to ${agent} as the owner` : "Follow live to write"} disabled={at !== null || snap.session!.stopped}
          onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(); } }} />
        <button disabled={!text.trim() || at !== null}>Send</button>
      </form>
    </section>
  );
}
type Line = { key: string; at: number; who: string; text: string; by?: string; run_id: string | null; step: number | null };
type Talk = Line | { key: string; at: number; ask: Approval };
// The conversation is not a table of its own: it is what the owner said, what the bot sent, and what the
// agent mailed to the owner.
function talkOf(events: LabEvent[], mail: WorldRow[], asks: Approval[], run: RunRow | null): Talk[] {
  // With many runs only the task of the one in focus is shown.
  const out: Talk[] = run ? [{ key: `goal ${run.id}`, at: run.created_at, who: "You", by: `the task of ${run.id}`, text: run.goal, run_id: null, step: null }] : [];
  for (const e of events) {
    const base = { key: `e${e.seq}`, at: e.at_sim, run_id: e.run_id, step: e.step };
    const early = e.type === "phase.deliver" && e.step === 1 && /^OWNER: /.test(e.summary);
    if (early) out.push({ ...base, who: "You", text: e.summary.slice(7), step: null });
    else if (e.type === "owner.said") out.push({ ...base, who: "You", text: e.summary });
    else if (e.type === "message") out.push({ ...base, who: e.actor === "owner" ? "You" : e.actor === "bot" ? "Bot" : e.actor, text: e.summary });
  }
  for (const m of mail) if (/^owner@/.test(String(m.to))) out.push({ key: `m${m.id}`, at: m.at_sim, who: "Agent", by: `by mail, ${m.subject}`, text: String(m.body ?? ""), run_id: m.run_id, step: m.step });
  for (const a of asks) out.push({ key: a.id, at: a.at_sim, ask: a });
  return out.sort((a, b) => a.at - b.at);
}
function Said({ s }: { s: Line }) {
  const { openStep } = useLab();
  const owner = s.who === "You";
  return (
    <article className={owner ? "said owner" : "said"}>
      <header><b>{s.who}</b> <time className="dim">{clockTime(s.at)}</time>{s.by && <span className="dim">{s.by}</span>}{s.step && s.run_id && <button className="textb" onClick={() => openStep(s.run_id!, s.step!)}>step {s.step}</button>}</header>
      <p>{s.text}</p>
    </article>
  );
}
const ASKED: Record<Approval["state"], string> = { open: "Your yes is needed", approved: "You said yes", used: "You said yes, and it was used up", denied: "You said no", expired: "The question ran out of time", landed: "You said it happened", not_landed: "You said it did not happen", answered: "You answered" };
function Ask({ a }: { a: Approval }) {
  const { act, openStep, at } = useLab();
  const [answer, setAnswer] = useState("");
  const word = a.state === "open" && a.kind !== "action" ? (a.kind === "outcome" ? "Did this happen?" : "It asks you") : ASKED[a.state];
  const decide = (d: Parameters<typeof api.decide>[1]) => () => void act("Your answer", () => api.decide(a.id, d, a.args_hash, d === "answer" ? answer : undefined));
  const button = (d: Parameters<typeof api.decide>[1], name: string, main = false) => <button className={main ? "main" : ""} disabled={at !== null || (d === "answer" && !answer.trim())} onClick={decide(d)}>{name}</button>;
  return (
    <article className={`ask ${a.state}`} aria-label={word}>
      <header><b>{word}</b> <time className="dim">{clockTime(a.at_sim)}</time><button className="textb" onClick={() => openStep(a.run_id, a.step)}>step {a.step}</button></header>
      <p>{a.shown_text}</p>
      {a.answer && <p>You: {a.answer}</p>}
      {a.state === "open" && (
        <>
          {a.kind !== "question" && <Args value={a.args} />}
          {a.kind === "action" && <p className="dim">The yes covers exactly these values, one time{a.expires_at ? `, until ${dayTime(a.expires_at)}` : ""}. Fingerprint <span className="mono">{a.args_hash.slice(0, 12)}</span></p>}
          {a.kind === "outcome" && <p className="dim">This service cannot be asked, so only a person can look.</p>}
          {a.kind === "question" && <input aria-label="Your answer" placeholder="For example: No. Leave it as it is." value={answer} onChange={(e) => setAnswer(e.target.value)} />}
          <div className="row">{a.kind === "action" ? <>{button("approve", "Approve", true)}{button("deny", "Refuse")}</> : a.kind === "outcome" ? <>{button("landed", "It happened")}{button("not_landed", "It did not")}</> : button("answer", "Answer", true)}</div>
        </>
      )}
    </article>
  );
}
export function Args({ value }: { value: unknown }) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return <pre className="wrap">{show(value)}</pre>;
  const entries = Object.entries(value);
  if (!entries.length) return <p className="dim">no arguments</p>;
  return <dl className="kv">{entries.map(([k, v]) => <div key={k}><dt>{k}</dt><dd className="mono">{show(v)}{k === "amount" && Number.isInteger(v) && <span className="dim"> pence, {money(Number(v) / 100)}</span>}</dd></div>)}</dl>;
}

type Cell = (r: WorldRow) => string;
const f = (name: string): Cell => (r) => (r[name] === undefined || r[name] === null ? "" : String(r[name]));
const SERVICES: { key: "bank" | "mail" | "texts" | "orders" | "inbox" | "documents"; name: string; tools: RegExp; main: Cell; side: Cell; empty: string }[] = [
  { key: "bank", name: "Bank", tools: /bank|pay/, main: (r) => `${f("payee")(r)}  ${f("ref")(r)}`, side: (r) => money(Number(r.amount)), empty: "No payment yet" },
  { key: "mail", name: "Mail sent", tools: /mail/, main: f("subject"), side: f("to"), empty: "Nothing sent yet" },
  { key: "texts", name: "Texts sent", tools: /text|sms/, main: f("text"), side: f("to"), empty: "Nothing sent yet" },
  { key: "orders", name: "Orders", tools: /order/, main: (r) => `${r.id}  ${f("title")(r)}`, side: (r) => `${f("status")(r)}, v${f("version")(r)}`, empty: "No orders" },
  { key: "inbox", name: "Inbox", tools: /inbox/, main: f("subject"), side: f("from"), empty: "No mail" },
  { key: "documents", name: "Documents", tools: /doc/, main: f("title"), side: f("id"), empty: "No documents" },
];
function Ledgers({ state }: { state: RunStateAt | null }) {
  const { snap, atSim, run } = useLab();
  const world = useMemo(() => snap.world && worldAt(snap.world, atSim), [snap.world, atSim]);
  // Intents whose last word in the journal is "unknown": the world may or may not have changed.
  const idle = atSim !== null || !run?.run.lease_owner; // an open intent is only a riddle when nobody is working on it
  const unknown = useMemo(() => {
    const last = new Map<string, RunStateAt["journal"][number]>();
    for (const j of state?.journal ?? []) last.set(j.op_id, j);
    return [...last.values()].filter((j) => j.tool && (j.phase === "unknown" || (idle && j.phase === "intent")));
  }, [state, idle]);
  if (!world) return snap.error ? <Failed what="The world" error={snap.error.message} /> : <Empty title="Reading the world…" busy />;
  return (
    <div className="ledgers" tabIndex={0} aria-label="Services">
      {SERVICES.filter((s) => s.key !== "documents" || world.documents.length > 0).map((s) => {
        const rows = [...(world[s.key] ?? [])].sort((a, b) => b.at_sim - a.at_sim);
        const twice = twiceIn(s.key, rows);
        const open = unknown.filter((u) => s.tools.test(u.tool ?? ""));
        return (
          <Section key={s.key} title={s.name} count={rows.length} aside={<>
            {twice.size > 0 && <span className="tag bad">✕ happened twice</span>}
            {open.length > 0 && <span className="tag warn">? {plural(open.length, "unknown", "unknown")}</span>}
            {world.breakers.filter((b) => b.state !== "closed" && s.tools.test(b.service)).map((b) => <span key={b.service} className="tag warn" title="The circuit breaker: calls are not sent while it is open">! circuit {b.state}</span>)}
            {s.key === "bank" && world.bank_balance !== null && <span className="mono">{money(world.bank_balance)}</span>}</>}>
            {rows.length === 0 && open.length === 0 && <p className="none">{s.empty}</p>}
            <ul className="rows">
              {open.map((u) => <UnknownRow key={u.op_id} step={u.step} tool={u.tool ?? ""} />)}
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
  const { openStep, route, run, snap } = useLab();
  // A fork's world holds rows its parent made. Their steps can be read through the fork.
  const by = r.run_id && snap.runs[r.run_id] ? r.run_id : run?.run.id;
  const made = r.run_id && r.step;
  const inside = <>{twice && <span className="flag" title="This effect stands twice">2×</span>}<span className="m">{main || r.id}</span><span className="s">{side}</span><span className="where">{made ? `step ${r.step}` : ""}</span></>;
  const here = made && (route.run ?? by) === by && route.step === String(r.step);
  return (
    <li className={`${twice ? "twice" : ""} ${here ? "here" : ""}`} data-row={`${service}/${r.id}`}>
      {made ? <button onClick={() => openStep(by!, r.step!, "actions")}>{inside}</button> : <div title="It was there before the run">{inside}</div>}
    </li>
  );
}

function Files() {
  const { run, act, atSim, snap, go } = useLab();
  const [open, setOpen] = useState<string | null>(null);
  const id = run?.run.id ?? null;
  const v = useLoad(id, snap.events.length, () => api.volume(id!));
  const file = useLoad(open && id ? `${id}/${open}` : null, v.data?.files.find((x) => x.path === open)?.bytes, () => api.file(id!, open!));
  if (!id) return null;
  const points = (v.data?.checkpoints ?? []).filter((x) => atSim === null || x.at_sim <= atSim).reverse();
  const files = v.data?.files ?? [];
  const does = (say: string, what: "checkpoint" | "lose") => () => void act(say, () => api.volumeDo(id, what)).then(v.reload);
  const clone = () => void act("The clone", async () => { const made = await api.volumeDo(id, "clone"); go({ s: made.session_id, run: made.run_id, cmp: id, step: undefined }); });
  return (
    <Section title="Volume" count={files.length} aside={<>{v.data && v.data.state !== "awake" && <span className={`tag ${v.data.state === "lost" ? "bad" : ""}`}>{v.data.state}</span>}
      <button className="textb" title="Copy the files as they are now" onClick={does("The checkpoint", "checkpoint")}>checkpoint</button>
      <button className="textb" title="A second run from here, with its own disk and its own world" onClick={clone}>clone</button>
      <button className="textb" title="Throw the disk away, as if the machine died. The journal stays." onClick={does("Losing the disk", "lose")}>lose it</button></>}>
      {v.error && <p className="none">{v.error}</p>}
      {atSim !== null && files.length > 0 && <p className="none">Files are shown as they are now. Checkpoints are as they were.</p>}
      {v.data && !files.length && <p className="none">{v.data.state === "asleep" ? "The disk is put away while the run sleeps" : "The agent's disk is empty"}</p>}
      <ul className="rows">
        {files.map((x) => (
          <li key={x.path}>
            <button aria-expanded={open === x.path} onClick={() => setOpen(open === x.path ? null : x.path)}><span className="m mono">{x.path}</span><span className="s">{bytes(x.bytes)}</span></button>
            {open === x.path && (file.error ? <p className="none">{file.error}</p> : <pre className="wrap" tabIndex={0}>{file.data?.text ?? "Reading…"}</pre>)}
          </li>
        ))}
        {points.map((c) => <li key={c.id}><div title={v.data?.note}><span className="m">Checkpoint {c.id}, {c.note}</span><span className="s">{bytes(c.bytes)}, journal to {c.journal_seq}</span></div></li>)}
      </ul>
    </Section>
  );
}
