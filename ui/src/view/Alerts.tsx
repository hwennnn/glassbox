import { useEffect, useState, useSyncExternalStore } from "react";
import { watching, type Alert, type Alerts as All, type Rule } from "../api/monitor.ts";
import { plural, wallTime } from "../lib/format.ts";
import { Chevron, Icon, Switch } from "./bits.tsx";
import { useLab, useTrace } from "./context.ts";

// One question to the server for the count in the sidebar and for the list, however many parts show it.
let now: All | null = null, timer = 0;
const all = new Set<() => void>();
async function read() {
  if (document.hidden) return;
  const next = await watching.alerts().catch(() => null);
  if (next) { now = next; all.forEach((fn) => fn()); }
}
const subscribe = (fn: () => void) => {
  all.add(fn);
  if (all.size === 1) { void read(); timer = window.setInterval(() => void read(), 3000); }
  return () => { all.delete(fn); if (!all.size) clearInterval(timer); };
};
const useAlerts = () => useSyncExternalStore(subscribe, () => now);
export const useFired = () => useAlerts()?.fired ?? 0;
// Runs that wait for a person or go in circles, over all lessons. For any page that wants to say so.
export const useNeed = () => useAlerts()?.need ?? 0;

export function Alerts() {
  const { act } = useLab();
  const data = useAlerts();
  const [old, setOld] = useState(false), [rules, setRules] = useState(false), [more, setMore] = useState(false);
  if (!data) return null;
  const open = data.alerts.filter((a) => a.state !== "over"), over = data.alerts.filter((a) => a.state === "over");
  const see = (id: number | "all") => void act("Marking it as seen", () => watching.seen(id)).then(read);
  return (
    <section className="alerts" aria-label="Alerts">
      <header>
        <h2>{data.fired ? `${plural(data.fired, "new alert")}` : open.length ? "No new alert" : "No alert"}</h2>
        <span className="grow" />
        {data.fired > 1 && <button className="btn" onClick={() => see("all")}>Mark all as seen</button>}
        <button className="btn line" aria-expanded={rules} onClick={() => setRules(!rules)}>Rules</button>
      </header>
      {rules && <Rules rules={data.rules} />}
      {(more ? open : open.slice(0, 3)).map((a) => <Row key={a.id} a={a} see={see} />)}
      {open.length > 3 && <button className="fold-old" aria-expanded={more} onClick={() => setMore(!more)}><span className="turn"><Chevron /></span>{more ? "Show three" : `${open.length - 3} more`}</button>}
      {over.length > 0 && <button className="fold-old" aria-expanded={old} onClick={() => setOld(!old)}><span className="turn"><Chevron /></span>{over.length} {over.length === 1 ? "is" : "are"} over</button>}
      {old && over.map((a) => <Row key={a.id} a={a} see={see} />)}
    </section>
  );
}
function Row({ a, see }: { a: Alert; see: (id: number) => void }) {
  const trace = useTrace(), { visit } = useLab();
  return (
    <article className="alert" data-state={a.state}>
      <Icon name={a.state === "over" ? "done" : "warn"} />
      <div><p>{a.words}</p>{a.state !== "over" && <p className="soft">{a.do}</p>}</div>
      <small>{a.state === "fired" ? "New" : a.state === "seen" ? "Seen" : "Over"}, {wallTime(a.at_real)}</small>
      <button className="btn line" onClick={() => { if (a.state === "fired") see(a.id); if (a.rule === "no_worker") visit("fleet"); else void trace(a.run_id, a.step ?? undefined); }}>{a.rule === "no_worker" ? "Open the fleet" : a.step === null ? "Open the run" : `Open step ${a.step}`}</button>
      {a.state === "fired" && <button className="btn" onClick={() => see(a.id)}>Seen</button>}
    </article>
  );
}

function Rules({ rules }: { rules: Rule[] }) {
  return (
    <div className="rules">
      <p className="soft">They look once a second at every run that did something in the last hour of real time.</p>
      {rules.map((r) => <Limit key={r.id} r={r} />)}
    </div>
  );
}
function Limit({ r }: { r: Rule }) {
  const { act } = useLab();
  const [text, setText] = useState(String(r.threshold));
  useEffect(() => setText(String(r.threshold)), [r.threshold]);
  const save = () => { const n = Number(text); if (text !== "" && n !== r.threshold) void act("Changing the rule", () => watching.rule(r.id, { threshold: n })).then((ok) => { if (!ok) setText(String(r.threshold)); return read(); }); };
  return (
    <div className="rule" data-off={r.on ? undefined : ""}>
      {r.id !== "twice" && <Switch on={r.on} set={(on) => void act("Changing the rule", () => watching.rule(r.id, { on })).then(read)}><span className="hidden-words">{r.low === r.high ? r.before : `${r.before} ${r.threshold} ${r.after}`}</span></Switch>}
      {r.low === r.high ? <span>{r.before}{r.id === "twice" && <span className="soft">, always on</span>}</span> : <label>{r.before} <input type="number" value={text} min={r.low} max={r.high} step={r.grain} disabled={!r.on} aria-label={`${r.before} … ${r.after}`} onChange={(e) => setText(e.target.value)} onBlur={save} onKeyDown={(e) => { if (e.key === "Enter") save(); }} /> {r.after}</label>}
      {r.threshold !== r.normal && <button className="link" onClick={() => void act("Changing the rule", () => watching.rule(r.id, { threshold: r.normal })).then(read)}>Back to {r.normal}</button>}
    </div>
  );
}
