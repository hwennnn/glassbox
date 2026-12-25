import { useEffect, useRef, useState } from "react";
import { api } from "../api/client.ts";
import { playground, type Answer, type Changes, type Gone, type Piece, type PlaygroundPage, type Try } from "../api/playground.ts";
import type { Block, Op } from "../api/types.ts";
import { diffLines } from "../lib/diff.ts";
import { cost, num, show, wallTime } from "../lib/format.ts";
import { useLoad } from "../lib/hooks.ts";
import { blockName, groupOf } from "../lib/layers.ts";
import { wants } from "../lib/words.ts";
import { Empty, Failed } from "./bits.tsx";
import { useLab } from "./context.ts";

const NOTHING: Changes = { off: [], edits: {}, back: [] };
const nameOf = (b: Piece | Gone) => blockName(b as unknown as Block);
const flip = (list: number[], no: number) => (list.includes(no) ? list.filter((x) => x !== no) : [...list, no]);
const same = (a: Changes, b: Changes) => { const key = (c: Changes) => JSON.stringify([[...c.off].sort(), Object.entries(c.edits).sort(), [...c.back].sort()]); return key(a) === key(b); };
const isEmpty = (c: Changes) => same(c, NOTHING);

// One step again, with another prompt. Only the model is asked, so nothing can be paid or sent from here.
export function Playground() {
  const { run, route, go } = useLab();
  const asked = run?.steps.filter((s) => s.cost > 0) ?? [];
  const step = route.step ? Number(route.step) : asked.at(-1)?.step;
  const q = useLoad(run && step ? `${run.run.id}/${step}` : null, 0, () => playground.read(run!.run.id, step!));
  if (!run || !step) return <Empty title="No step to try yet.">Press Play first. Then every step can be tried here.</Empty>;
  const pick = <label className="play-step">Step <select value={step} onChange={(e) => go({ step: e.target.value })}>{run.steps.filter((s) => s.cost > 0 || s.step === step).map((s) => <option key={s.step} value={s.step}>{s.step}. {s.title.slice(0, 70)}</option>)}</select></label>;
  if (!q.data) return <div className="page play-page">{pick}{q.error ? <Failed what="This step" error={q.error} retry={q.reload} /> : <Empty title="Reading what the model saw…" busy />}</div>;
  if ("nothing" in q.data) return <div className="page play-page">{pick}<Empty title={`${q.data.nothing}.`}>So there is no answer to compare with. Choose another step.</Empty></div>;
  return <div className="page play-page">{pick}<Bench key={`${run.run.id}/${step}`} d={q.data} /></div>;
}

function Bench({ d }: { d: PlaygroundPage }) {
  const { act, go } = useLab();
  const [now, setNow] = useState<Changes>(NOTHING), [tries, setTries] = useState(d.tries), [shown, setShown] = useState<Try | null>(null);
  const [open, setOpen] = useState(""), [busy, setBusy] = useState(false), [live, setLive] = useState(false);
  useEffect(() => { if (shown && !same(shown, now)) setShown(null); }, [now]);
  // On a small screen the answer is below what can be seen. Where it is in view already, nothing moves.
  const answer = useRef<HTMLDivElement>(null);
  useEffect(() => { if (shown) answer.current?.scrollIntoView({ block: "nearest" }); }, [shown]);
  const ask = async () => {
    setBusy(true);
    await act("Asking again", async () => { const t = await playground.ask(d.run_id, d.step, now, live ? "live" : "sim"); setTries((old) => [...old, t]); setShown(t); });
    setBusy(false);
  };
  const words = (c: Changes) => [...c.off.map((n) => `without ${nameOf(d.blocks[n]!)}`), ...Object.keys(c.edits).map((n) => `${nameOf(d.blocks[Number(n)]!)} edited`), ...c.back.map((n) => `${nameOf(d.dropped[n]!)} put back`)].join(", ") || "nothing changed";
  // The real run finds a block by its name, so two blocks with one name can only go together.
  const alike = (b: Piece) => d.blocks.filter((x) => x.layer === b.layer && x.title === b.title);
  const no = now.back.length ? "A block that you put back cannot go along into the real run." : [...now.off, ...Object.keys(now.edits).map(Number)].some((n) => { const all = alike(d.blocks[n]!); return all.length > 1 && !all.every((x) => now.off.includes(x.no)); }) ? "Two blocks have this name, and the real run would change both." : "";
  const real = () => void act("Playing it for real", async () => {
    const seen = new Set<string>(), changes = [...now.off.map((n) => ({ b: d.blocks[n]!, text: undefined })), ...Object.entries(now.edits).map(([n, text]) => ({ b: d.blocks[Number(n)]!, text }))].flatMap(({ b, text }) => { const key = `${b.layer}/${b.title}`; if (seen.has(key)) return []; seen.add(key); return [{ layer: b.layer, title: b.title, ...(text === undefined ? {} : { text }) }]; });
    const made = await api.fork(d.run_id, { step: d.step, changes });
    await api.control(made.run_id, "play");
    go({ s: made.session_id, run: made.run_id, cmp: d.run_id, step: undefined, view: undefined, v: undefined });
  });
  const unread = shown?.mode === "sim" && Object.keys(shown.edits).length > 0 && verdict(d.then, shown.answer) === "the same answer";
  return (
    <div className="play">
      <section aria-label="What the model saw">
        <h2>What the model saw</h2>
        <p className="soft">Switch a block off, or open it and change its words.</p>
        <ul className="play-blocks">{d.blocks.map((b) => {
          const off = now.off.includes(b.no), edited = now.edits[b.no] !== undefined, key = `b${b.no}`;
          return (
            <li key={key} data-off={off || undefined}>
              <button className="switch" role="switch" aria-checked={!off} aria-label={nameOf(b)} onClick={() => setNow({ ...now, off: flip(now.off, b.no), edits: Object.fromEntries(Object.entries(now.edits).filter(([n]) => n !== String(b.no))) })}><i aria-hidden="true" /></button>
              <button className="play-name" aria-expanded={open === key} disabled={off} onClick={() => setOpen(open === key ? "" : key)}><span className={`sw g-${groupOf(b.layer)}`} /> {nameOf(b)}{edited && <span className="new">edited</span>}</button><span className="k">{num(b.tokens)}</span>
              {open === key && !off && <div className="play-text"><textarea aria-label={`Text of ${nameOf(b)}`} rows={Math.min(14, b.text.split("\n").length + 2)} value={now.edits[b.no] ?? b.text} onChange={(e) => { const edits = { ...now.edits }; if (e.target.value === b.text) delete edits[b.no]; else edits[b.no] = e.target.value; setNow({ ...now, edits }); }} />{edited && <button className="link" onClick={() => { const edits = { ...now.edits }; delete edits[b.no]; setNow({ ...now, edits }); }}>Back to the first text</button>}</div>}
            </li>
          );
        })}</ul>
        {d.dropped.length > 0 && <><h3>It did not see</h3><ul className="play-blocks">{d.dropped.map((b) => <li key={b.no} data-off={!now.back.includes(b.no) || undefined}><button className="switch" role="switch" aria-checked={now.back.includes(b.no)} aria-label={`Put back ${nameOf(b)}`} disabled={b.text === null} onClick={() => setNow({ ...now, back: flip(now.back, b.no) })}><i aria-hidden="true" /></button><span className="play-name">{nameOf(b)} <small>{b.text === null ? "its text is gone" : b.reason.replace(/ c\d+$/, "")}</small></span><span className="k">{num(b.tokens)}</span></li>)}</ul></>}
      </section>
      <section aria-label="The answers">
        <div className="play-ask"><button className="btn pri" disabled={busy} onClick={() => void ask()}>{busy ? "Asking…" : "Ask again"}</button>{d.live && <label><input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} /> Ask {d.live}. This costs real money</label>}{!isEmpty(now) && <button className="btn" onClick={() => setNow(NOTHING)}>Undo all changes</button>}<p className="soft">Only the model is asked. Nothing is paid or sent, and the run stays as it is.{!live && " The simulated model follows fixed rules. It does not read new words: an instruction that no rule looks for changes nothing."}</p></div>
        {unread && <p className="note" role="status">The same answer does not mean that your words were weighed. The simulated model follows fixed rules, and may have none for what you wrote. A real model could answer something else.</p>}
        <div className="play-two"><Said name="Then" a={d.then} /><div className="play-now" ref={answer}>{shown ? <Said name="Now" a={shown.answer} was={d.then} /> : <><h2>Now</h2><p className="soft">{isEmpty(now) ? "Change something on the left, and ask again." : `You changed: ${words(now)}. Ask again to see what it says.`}</p></>}</div></div>
        {shown && !isEmpty(now) && <div className="play-real"><button className="btn line" disabled={!!no} onClick={real}>Play it for real from here</button><p className="soft">{no || "A copy of the run goes on from this step, with a bank and a mailbox of its own. The changes hold for all its later steps. You change the prompt, not the shop: its rules and the checks at the end stay as they were."}</p></div>}
        {tries.length > 0 && <div className="play-tries"><h2>Your tries on this step</h2>{[...tries].reverse().map((t) => <button key={t.id} className="line-row" aria-pressed={shown?.id === t.id} onClick={() => { setNow({ off: t.off, edits: t.edits, back: t.back }); setShown(t); }}><span>{words(t)}</span><small>{verdict(d.then, t.answer)}</small><b>{wallTime(t.at_real)}</b></button>)}</div>}
      </section>
    </div>
  );
}

const asks = (a: Answer) => a.calls.map((c) => `${c.name} ${JSON.stringify(c.args)}`);
const verdict = (then: Answer, now: Answer) => (asks(then).join() !== asks(now).join() ? "it does something else" : then.text !== now.text ? "it does the same, in other words" : "the same answer");
const plain = (c: Answer["calls"][number]) => wants({ tool: c.name, args: c.args ?? {} } as unknown as Op);
function Said({ name, a, was }: { name: string; a: Answer; was?: Answer }) {
  const old = was ? asks(was) : [], mine = asks(a), text = was ? diffLines(was.text.split(" ").join("\n"), a.text.split(" ").join("\n")) : [{ op: "same" as const, text: a.text }];
  const row = (c: Answer["calls"][number], op: string, i: number) => <li key={`${op}${i}`} className={op}><b>{plain(c)}</b>{op !== "del" && <details><summary>{c.name}</summary><pre>{show(c.args)}</pre></details>}</li>;
  return (
    <div>
      <h2>{name}{was && <span className="new">{verdict(was, a)}</span>}</h2>
      <p className="play-said">{text.map((l, i) => <span key={i} className={l.op}>{l.text} </span>)}</p>
      <ul className="play-calls">{a.calls.map((c, i) => row(c, was && !old.includes(mine[i]!) ? "add" : "same", i))}{was?.calls.map((c, i) => (mine.includes(old[i]!) ? null : row(c, "del", i)))}{!a.calls.length && <li className="soft">It calls no tool, so nothing would happen.</li>}</ul>
      <dl className="play-nums"><div><dt>Tokens</dt><dd>{num(a.tokens.prompt)} in, {num(a.tokens.output)} out</dd></div><div><dt>From the cache</dt><dd>{a.tokens.prompt ? Math.round((a.tokens.cached / a.tokens.prompt) * 100) : 0}%</dd></div><div><dt>Cost</dt><dd>{cost(a.cost)}</dd></div></dl>
      <p className="soft">{a.model === "sim" ? `The simulated model${was ? ". The price is what this call would cost, and nobody is billed." : "."}` : a.model}</p>
      {a.rules.length > 0 && <details><summary>Why it answers this</summary><p className="soft">{[...new Set(a.rules.map((r) => r.text))].join(". ")}. The simulated model follows rules.</p></details>}
    </div>
  );
}
