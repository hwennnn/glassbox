import { useMemo, useState } from "react";
import { api, blobText } from "../api/client.ts";
import type { Block, StepContext, StepDetail } from "../api/types.ts";
import { diffLines } from "../lib/diff.ts";
import { cost, num, plural } from "../lib/format.ts";
import { useBlob, useLoad } from "../lib/hooks.ts";
import { blockName, groupOf, groupsOf, sum, type Group } from "../lib/layers.ts";
import { BlobText, Empty, Switch } from "./bits.tsx";
import { useLab } from "./context.ts";
import { useStep } from "./Step.tsx";

// The exact prompt of this step. Five groups first, then the blocks of a group, then the exact text.
export function Saw({ d }: { d: StepDetail }) {
  const { look, setLook } = useLab();
  const [raw, setRaw] = useState(false);
  const c = d.context;
  const before = useStep(d.run_id, d.step - 1).data?.context ?? null;
  const groups = useMemo(() => (c ? groupsOf(c) : []), [c]);
  if (!c) return <Empty title="Nothing yet.">The agent has not looked at anything in this step.</Empty>;
  const used = sum(c.blocks), cached = sum(c.blocks.filter((b) => b.cache === "read"));
  const gone = before?.blocks.filter((b) => !c.blocks.some((x) => x.layer === b.layer && x.title === b.title)) ?? [];
  const flip = (key: string) => setLook({ groups: look.groups.includes(key) ? look.groups.filter((k) => k !== key) : [...look.groups, key] });
  const row = (key: string) => ({ open: look.groups.includes(key), flip: () => flip(key) });
  return (
    <>
      <Notice d={d} c={c} />
      <div className={look.cost ? "bar priced" : "bar"} role="img" aria-label={`${num(used)} of ${num(c.window)} tokens: ${groups.map((g) => `${g.name} ${num(g.tokens)}`).join(", ")}`}>
        {look.cost ? c.blocks.map((b) => <i key={b.no} className={`g-${groupOf(b.layer)} ${b.cache === "read" ? "" : "full"} ${c.broke_at_block === b.no ? "broke" : ""}`} style={{ width: `${(b.tokens / c.window) * 100}%` }} />)
          : groups.map((g) => <i key={g.key} className={`g-${g.key}`} style={{ width: `${(g.tokens / c.window) * 100}%` }} title={g.name} />)}
      </div>
      <div className="under"><span>{num(used)} used, {Math.round((cached / used) * 100)}% from the cache{look.cost && d.call && `, ${cost(d.call.cost)}`}</span><span>room for {num(c.window)}</span></div>
      <div className="switches"><Switch on={look.cost} set={(v) => setLook({ cost: v })} tip="cost">Show cost</Switch>{before && <Switch on={look.diff} set={(v) => setLook({ diff: v })} tip="diff">Compare with the step before</Switch>}</div>
      {look.cost && <p className="costs"><b><i className="key" /> Solid</b> was read from the cache, for about a tenth of the price. <b><i className="key full" /> Striped</b> was paid in full.{c.broke_at_block !== null && <> The cache broke at <b>{groups.find((g) => g.blocks.some((b) => b.no === c.broke_at_block))?.name}</b>: {why(c.broke_why)}.</>} The $ is what the model costs, in made-up prices. The £ is the shop’s own money.</p>}
      {groups.map((g) => <GroupRow key={g.key} g={g} d={d} before={before} {...row(g.key)} />)}
      {look.diff && gone.length > 0 && <Extra name="Gone since the step before" say={plural(gone.length, "piece")} tokens={sum(gone)} {...row("gone")}>{gone.map((b) => <li key={b.no}>{blockName(b)}<span>{num(b.tokens)}</span></li>)}</Extra>}
      {c.dropped.length > 0 && <Extra name="Left out" say={leftOut(c)} tokens={sum(c.dropped)} {...row("left")}>{c.dropped.map((b, i) => <li key={i}>{blockName({ ...b, no: i, cache: "none", changed: "same", text_ref: "" })} <em>{b.reason.replace(/ c\d+$/, "")}</em><span>{num(b.tokens)}</span></li>)}</Extra>}
      <p className="raw"><button className="link" aria-expanded={raw} onClick={() => setRaw(!raw)}>{raw ? "Hide" : "Show"} the raw prompt</button></p>
      {raw && <div className="open"><p className="soft">The exact bytes that were sent, saved before sending.</p><BlobText sha={c.request_ref} /></div>}
    </>
  );
}
const why = (s: string | null) => (s ?? "").replace("the same bytes, but the entry ran out while the run was away", "the text is the same, but the agent was away too long and the cache forgot it").replace("a summary took the place of older turns. This happens once per compaction", "the new summary took the place of older steps. That happens once per squeeze").replace(/“Role and rules” changed, so everything after it is paid for again/, "the rules changed, so all that follows is paid for again").replace(/\.$/, "");
const leftOut = (c: StepContext) => (c.dropped.every((x) => /summary/.test(x.reason)) ? `${plural(c.dropped.length, "older piece")}, still searchable` : c.dropped.some((x) => /switched off/.test(x.reason)) ? "The exact facts: this protection is off" : `${plural(c.dropped.length, "piece")}, too long or too old`);

// One yellow note at most, and only when something unusual happened.
function Notice({ d, c }: { d: StepDetail; c: StepContext }) {
  const squeezed = d.phases.find((p) => p.name === "compact" && /->/.test(p.summary)), facts = /(\d+) of (\d+) exact facts/.exec(squeezed?.summary ?? "");
  const stands = groupsOf(c).find((g) => g.key === "sum")?.say.replace("Stands in for steps ", "") ?? "";
  const slices = c.dropped.filter((x) => x.layer === "spill").length;
  const outside = c.blocks.some((b) => /home/.test(b.layer)) && d.phases.some((p) => /outside|untrusted/.test(p.summary));
  if (facts) return <p className={facts[1] === facts[2] ? "note" : "note bad"}>The context was almost full, so steps {stands} became <b>one summary</b>. {facts[1] === facts[2] ? `All ${facts[2]} exact facts were kept beside it.` : `${Number(facts[2]) - Number(facts[1])} of ${facts[2]} exact facts are gone.`}</p>;
  if (outside) return <p className="note">Some of this text came from a stranger. It is marked, but a mark stops nobody.</p>;
  if (slices && c.dropped.length === slices) return <p className="note">One answer was too long. <b>It is on the disk</b>, and only its end is here.</p>;
  return null;
}

function GroupRow({ g, d, before, open, flip }: { g: Group; d: StepDetail; before: StepContext | null; open: boolean; flip: () => void }) {
  const { look } = useLab();
  const [more, setMore] = useState<number | null>(null);
  const pinned = g.blocks.find((b) => b.layer === "pinned"), tools = g.blocks.find((b) => b.layer === "tools");
  const facts = useBlob(pinned?.text_ref ?? null).data, list = useBlob(tools?.text_ref ?? null).data;
  const n = facts ? facts.split("\n").filter((l) => /^- /.test(l)).length : 0, t = list ? (list.match(/"type":"function"/g)?.length ?? 0) : 0;
  const say = g.key === "facts" && n ? g.say.replace(/^A/, `${n} a`) : g.key === "rules" && t ? g.say.replace("the tools", `the ${t} tools`).replace("its tools", `its ${t} tools`) : g.say;
  const mark = look.diff ? g.fresh : g.fresh === "new" ? "new" : "";
  // The rules read better than a list of tools, so they come first.
  const blocks = g.key === "rules" ? [...g.blocks].sort((a, b) => Number(a.layer === "tools") - Number(b.layer === "tools")) : g.blocks;
  const only = blocks.length === 1 || (g.key === "rules" && blocks.length === 2);
  return (
    <div className={open ? "group is-open" : "group"}>
      <button className="g" aria-expanded={open} onClick={flip} data-tip={`group-${g.key}`}><span className={`sw g-${g.key}`} /><span><b>{g.name}</b>{mark && <span className="new">{mark}</span>}</span><span className="w">{look.cost ? `${Math.round((g.cached / g.tokens) * 100)}% from the cache` : say}</span><span className="k">{num(g.tokens)}</span><span aria-hidden="true">{open ? "▾" : "▸"}</span></button>
      {open && <div className="open">{blocks.map((b, i) => (only && i === 0) || more === b.no
        ? <Text key={b.no} b={b} d={d} was={before?.blocks.find((x) => x.layer === b.layer && x.title === b.title) ?? null} name={only && i === 0 ? null : blockName(b)} close={() => setMore(null)} group={g.key} />
        : <button key={b.no} className="piece" onClick={() => setMore(b.no)}>{b.layer === "tools" && t ? `Its ${t} tools` : blockName(b)}{look.diff && b.changed !== "same" && <span className="new">{b.changed === "edited" ? "changed" : b.changed}</span>}<span>{num(b.tokens)} ▸</span></button>)}</div>}
    </div>
  );
}
const SKIP: Record<string, string> = { rules: "See what the agent does when it never read this.", facts: "See what it does without the exact numbers.", sum: "See what it does when it forgot the old steps.", hist: "See what it does when it never saw this.", task: "See what it does without this." };
function Text({ b, d, was, name, close, group }: { b: Block; d: StepDetail; was: Block | null; name: string | null; close: () => void; group: string }) {
  const { look, act, go } = useLab();
  const text = useBlob(b.text_ref);
  const changed = look.diff && b.changed === "edited" && was;
  const again = () => void act("Running it again", async () => {
    const made = await api.fork(d.run_id, { step: d.step, drop_block: { layer: b.layer, title: b.title } });
    await api.control(made.run_id, "play");
    go({ s: made.session_id, run: made.run_id, cmp: d.run_id, step: undefined, view: undefined, v: undefined });
  });
  return (
    <div className="text">
      {name && <button className="piece on" onClick={close}>{name}<span>{num(b.tokens)} ▾</span></button>}
      {b.layer === "tools" && text.data ? <Tools json={text.data} /> : changed ? <Diff a={was.text_ref} b={b.text_ref} /> : <BlobText sha={b.text_ref} />}
      <footer><button className="btn line" onClick={again}>Run again without this</button>{SKIP[group]}</footer>
    </div>
  );
}
function Tools({ json }: { json: string }) {
  const list = useMemo(() => { try { return (JSON.parse(json) as { function: { name: string; description: string } }[]).map((x) => x.function); } catch { return null; } }, [json]);
  return list ? <dl className="tools">{list.map((t) => <div key={t.name}><dt>{t.name}</dt><dd>{t.description}</dd></div>)}</dl> : <pre>{json}</pre>;
}
function Extra({ name, say, tokens, open, flip, children }: { name: string; say: string; tokens: number; open: boolean; flip: () => void; children: React.ReactNode }) {
  return <div className={open ? "group is-open" : "group"}><button className="g" aria-expanded={open} onClick={flip}><span className="sw none" /><b>{name}</b><span className="w">{say}</span><span className="k">{num(tokens)}</span><span aria-hidden="true">{open ? "▾" : "▸"}</span></button>{open && <ul className="open list">{children}</ul>}</div>;
}
export function Diff({ a, b }: { a: string; b: string }) {
  const q = useLoad(`${a}/${b}`, 0, async () => diffLines(await blobText(a), await blobText(b)));
  return q.data ? <Lines lines={q.data} /> : <p className="soft">{q.error ?? "Reading…"}</p>;
}
export function Lines({ lines }: { lines: { op: "same" | "add" | "del"; text: string }[] }) {
  return <pre className="diff" tabIndex={0}>{lines.map((l, i) => <span key={i} className={l.op}>{{ same: "  ", add: "+ ", del: "− " }[l.op]}{l.text}{"\n"}</span>)}</pre>;
}
