import { useEffect, useMemo, useRef, useState } from "react";
import { cost, day, hour, plural } from "../lib/format.ts";
import { fold, type Row } from "../lib/story.ts";
import { named } from "../lib/words.ts";
import { runWord } from "../lib/derive.ts";
import { Empty, Icon } from "./bits.tsx";
import { useLab } from "./context.ts";

// What the agent did, from top to bottom. With no step open it has the whole width and says a little more.
export function Line({ wide }: { wide: boolean }) {
  const { rows, run, route, snap, go } = useLab();
  const [open, setOpen] = useState<string[]>([]);
  const all = useMemo(() => fold(rows), [rows]);
  const step = route.step ? Number(route.step) : null;
  const box = useRef<HTMLDivElement>(null);
  const runs = snap.session!.runs;
  useEffect(() => { box.current?.querySelector('[aria-current="true"]')?.scrollIntoView({ block: "nearest" }); }, [step]);
  // Follow the newest row, unless a step is open: then nothing may move under the reader.
  useEffect(() => { const el = box.current; if (el && step === null) el.scrollTo({ top: el.scrollHeight }); }, [rows.length, step]);
  const shown = all.flatMap((r) => (r.steps.length > 1 && (open.includes(r.key) || r.steps.some((s) => s.step === step)) ? [r, ...r.steps.map((s, i) => ({ ...r, key: `${r.key}+${s.step}`, steps: [s], text: r.did[i]!.text, small: r.did[i]!.small, icon: r.did[i]!.icon, to: { step: s.step, part: "saw" as const }, inside: true }))] : [r]));
  return (
    <div className={wide ? "steps wide" : "steps"} ref={box}>
      <h2>What it did <span>{run ? plural(run.steps.length, "step") : ""}</span></h2>
      {runs.length > 1 && (runs.length < 4
        ? <div className="seg" role="group" aria-label="Which run">{runs.map((r, i) => <button key={r.id} data-tip={`run-${i}`} aria-pressed={run?.run.id === r.id} onClick={() => go({ run: r.id, step: undefined })}>{["First", "Second", "Third"][i]} run</button>)}</div>
        : <label className="which"><span className="sr">Which run</span><select value={run?.run.id} onChange={(e) => go({ run: e.target.value, step: undefined })}>{runs.map((r, i) => <option key={r.id} value={r.id}>Run {i + 1}, {runWord(r).toLowerCase()}</option>)}</select></label>)}
      {!shown.length && (wide ? <Before /> : <Empty title="Nothing has happened yet." />)}
      <ol>{shown.map((r, i) => <li key={r.key}><One r={r} when={!i || hour(shown[i - 1]!.at) !== hour(r.at) || day(shown[i - 1]!.at) !== day(r.at) ? `${i && day(shown[i - 1]!.at) !== day(r.at) ? `${day(r.at).slice(0, 3)} ` : ""}${hour(r.at)}` : ""} wide={wide} here={r.steps.length === 1 && r.steps[0]!.step === step} open={open.includes(r.key)} toggle={() => setOpen(open.includes(r.key) ? open.filter((k) => k !== r.key) : [...open, r.key])} /></li>)}</ol>
    </div>
  );
}
function One({ r, when, wide, here, open, toggle }: { r: Row & { inside?: boolean }; when: string; wide: boolean; here: boolean; open: boolean; toggle: () => void }) {
  const { openStep } = useLab();
  const many = r.steps.length > 1, s = r.steps[0];
  const press = many ? toggle : r.to ? () => openStep(r.run, r.to!.step, r.to!.part) : undefined;
  return (
    <button className={`s ${r.tone} ${r.inside ? "inside" : ""} ${r.steps.length ? "" : "event"}`} aria-current={here ? "true" : undefined} aria-expanded={many ? open : undefined} disabled={!press} onClick={press} data-tip={many && open ? undefined : r.steps.map((x) => `step-${x.step}`).join(" ") || undefined}>
      <span className="ic"><Icon name={r.icon} /></span>
      <span className="t">{r.text}{r.small && <small>{r.small}</small>}</span>
      {wide && <span className="more">{s && !many && news(r) && <q>{named(s.title).replace(/\.$/, "")}</q>}</span>}
      {wide && <span className="when">{when}</span>}
      {wide && <span className="when">{r.steps.length ? cost(r.steps.reduce((a, x) => a + x.cost, 0)) : ""}</span>}
      <span className="no">{many ? `${s!.step}–${r.steps.at(-1)!.step} ${open ? "▾" : "▸"}` : s?.step}</span>
    </button>
  );
}
// The model's own words, but only when they say more than the title does.
function news(r: Row): boolean {
  const said = r.steps[0]!.title, money = /£[\d,.]+\d/.exec(said)?.[0];
  return !(money && `${r.text} ${r.small}`.includes(money)) && !said.includes(r.small || "\0") && r.did[0]?.kind !== "end";
}
const PARTS = [["What it saw", "The exact text the model was given, and what was left out."], ["What it chose", "One action, the facts behind it, and the rules that looked at it."], ["What happened", "The call, the answer, and what went wrong."], ["What was saved", "So that another worker can go on from here."]];
// Before the first step there is room to say what a step is.
const Before = () => <div className="parts"><div className="parts-title"><b>An agent works in steps. You can open every one.</b><p>Each step has the same four parts.</p></div>{PARTS.map(([t, d]) => <div key={t}><b>{t}</b><p>{d}</p></div>)}</div>;
