import { useEffect, useMemo, useState } from "react";
import { api, blobText } from "../api/client.ts";
import type { Block, StepDetail } from "../api/types.ts";
import { diffLines, type Line } from "../lib/diff.ts";
import { cost, num, plural } from "../lib/format.ts";
import { useLoad } from "../lib/hooks.ts";
import { CACHE, look } from "../lib/layers.ts";
import { BlobText, Empty, Swatch } from "./bits.tsx";
import { useLab } from "./context.ts";
import { useStep } from "./StepView.tsx";

// The exact prompt as a stack: top is what the model reads first. Height is tokens, colour is
// the layer, the left edge is the cache.
export function ContextTab({ d }: { d: StepDetail }) {
  const { act, go } = useLab();
  const c = d.context;
  const before = useStep(d.run_id, d.step - 1).data?.context ?? null;
  const [open, setOpen] = useState<number | null>(null);
  const [whole, setWhole] = useState(false);
  useEffect(() => {
    const wanted = sessionStorage.getItem("block"); // set by a link in Why
    sessionStorage.removeItem("block");
    if (wanted !== null) setOpen(Number(wanted));
  }, []);
  useEffect(() => { if (open !== null) document.getElementById(`block-${open}`)?.scrollIntoView({ block: "nearest" }); }, [open]);
  const gone = useMemo(() => (before && c ? before.blocks.filter((b) => !c.blocks.some((x) => x.layer === b.layer && x.title === b.title)) : []), [before, c]);
  if (!c) return <Empty title="No prompt yet.">The step has not reached the assemble phase.</Empty>;
  const sum = (k: Block["cache"]) => c.blocks.filter((b) => b.cache === k).reduce((a, b) => a + b.tokens, 0);
  const total = c.blocks.reduce((a, b) => a + b.tokens, 0) || 1;
  const free = Math.max(0, c.window - c.reserved_output - total);
  const fresh = c.blocks.filter((b) => b.changed === "new").length, edited = c.blocks.filter((b) => b.changed === "edited").length;
  // Growing at the end is how a prompt should change. Any earlier difference costs money for everything after it.
  const at = c.blocks[c.broke_at_block ?? -1];
  const normal = !!at && (look(at.layer).key === "tail" || (look(at.layer).key === "recent" && at.changed === "new"));
  const fork = (title: string) => () => void act("The fork", async () => {
    const made = await api.fork(d.run_id, { step: d.step, drop_block: title });
    go({ run: made.run_id, cmp: d.run_id, step: undefined });
  });
  return (
    <div className="ctx">
      <div className="window" role="img" aria-label={`Window ${num(c.window)} tokens: prompt ${num(total)}, free ${num(free)}, kept for the answer ${num(c.reserved_output)}`}>
        {(["read", "write", "none"] as const).map((k) => <i key={k} className={`c-${k}`} style={{ flexGrow: sum(k) }} />)}
        <i className="free" style={{ flexGrow: free }} /><i className="reserved" style={{ flexGrow: c.reserved_output }} />
      </div>
      <p className="legend">
        {(["read", "write", "none"] as const).map((k) => <span key={k} title={CACHE[k].say}><i className={`key c-${k}`} />{CACHE[k].word} <b className="mono">{num(sum(k))}</b></span>)}
        <span><i className="key free" />free <b className="mono">{num(free)}</b></span><span><i className="key reserved" />kept for the answer <b className="mono">{num(c.reserved_output)}</b></span>
        <span className="dim">of {num(c.window)}. Counts are estimates{d.call ? `. Cost ${cost(d.call.cost)}` : ""}</span>
      </p>
      <p className="changes">{before ? <>Since step {d.step - 1}: {plural(fresh, "new block")}, {edited} edited, {gone.length} gone.</> : d.step === 1 ? "The first call of the run, so everything is new." : null}
        <span className="grow" /><button className="textb" aria-pressed={whole} onClick={() => setWhole(!whole)}>{whole ? "Show the blocks" : "Show the raw prompt"}</button></p>
      {whole ? <Whole blocks={c.blocks} /> : (
        <div className="stack-and-list">
          <div className="stack" aria-hidden="true">
            {c.blocks.map((b) => <button key={b.no} tabIndex={-1} title={`${b.title}, ${num(b.tokens)} tokens, ${CACHE[b.cache].word}`} className={`l-${look(b.layer).key} c-${b.cache} ${open === b.no ? "on" : ""} ${c.broke_at_block === b.no && !normal ? "broke" : ""}`} style={{ flexGrow: b.tokens }} onClick={() => setOpen(open === b.no ? null : b.no)}>{b.tokens / total > 0.045 && look(b.layer).code}</button>)}
          </div>
          <ol className="blocks">
            {c.blocks.map((b) => (
              <li key={b.no} id={`block-${b.no}`}>
                {c.broke_at_block === b.no && <p className={normal ? "broke usual" : "broke"}><b>{normal ? "The cached part ends here, as it should." : "Something broke the cache here."}</b> {c.broke_why}</p>}
                <button className="block" aria-expanded={open === b.no} onClick={() => setOpen(open === b.no ? null : b.no)}>
                  <Swatch layer={b.layer} /><span className="t">{b.title}</span><span className="why">{b.reason}</span>
                  <span className={`chg ${b.changed}`}>{b.changed === "same" ? "" : b.changed}</span><span className="cache"><i className={`key c-${b.cache}`} />{CACHE[b.cache].word}</span><span className="r mono">{num(b.tokens)}</span>
                </button>
                {open === b.no && <Opened b={b} was={before?.blocks.find((x) => x.layer === b.layer && x.title === b.title) ?? null} step={d.step} fork={fork(b.title)} />}
              </li>
            ))}
          </ol>
        </div>
      )}
      {gone.length > 0 && <><h3>Gone since step {d.step - 1}</h3><ul className="left-out">{gone.map((b) => <li key={b.no}><Swatch layer={b.layer} /><span>{b.title}</span><span className="dim">was {b.reason}</span><span className="r mono">{num(b.tokens)}</span></li>)}</ul></>}
      <h3>Left out of this call</h3>
      {!c.dropped.length && <p className="none">Nothing was left out.</p>}
      <ul className="left-out">{c.dropped.map((b, i) => <li key={i}><Swatch layer={b.layer} /><span>{b.title}</span><span className="dim">{b.reason}</span><span className="r mono">{num(b.tokens)}</span></li>)}</ul>
    </div>
  );
}

function Opened({ b, was, step, fork }: { b: Block; was: Block | null; step: number; fork: () => void }) {
  const { snap, setAt } = useLab();
  const canDiff = b.changed === "edited" && !!was;
  const [diff, setDiff] = useState(canDiff);
  const origin = b.origin_event === null ? null : snap.events.find((e) => e.seq === b.origin_event);
  return (
    <div className="opened">
      <p className="meta">{look(b.layer).name}, here because: {b.reason}. It was {CACHE[b.cache].say}. {origin ? <>From event <button className="textb" onClick={() => setAt(origin.seq)}>{origin.seq}</button>, {origin.type}: {origin.summary}</> : "Not made by an event of this run."}</p>
      {canDiff && <div className="seg" role="group" aria-label="View"><button aria-pressed={diff} onClick={() => setDiff(true)}>Changes since step {step - 1}</button><button aria-pressed={!diff} onClick={() => setDiff(false)}>Text</button></div>}
      {diff && was ? <Diff a={was.text_ref} b={b.text_ref} /> : <BlobText sha={b.text_ref} />}
      <p className="forkline"><button onClick={fork}>Drop this block and fork from here</button> <span className="dim">A new run starts at step {step} without this block and calls the model again. Its effects go to its own copy of the world.</span></p>
    </div>
  );
}
function Diff({ a, b }: { a: string; b: string }) {
  const d = useLoad(`${a}/${b}`, 0, async () => diffLines(await blobText(a), await blobText(b)));
  if (!d.data) return <p className="dim">{d.error ?? "Reading…"}</p>;
  return <DiffLines lines={d.data} />;
}
export function DiffLines({ lines }: { lines: Line[] }) {
  return <pre className="wrap diff" tabIndex={0}>{lines.map((l, i) => <span key={i} className={l.op}>{{ same: "  ", add: "+ ", del: "- " }[l.op]}{l.text}{"\n"}</span>)}</pre>;
}
function Whole({ blocks }: { blocks: Block[] }) {
  return <div className="whole">{blocks.map((b) => <div key={b.no} className={`l-${look(b.layer).key}`}><BlobText sha={b.text_ref} /></div>)}</div>;
}
