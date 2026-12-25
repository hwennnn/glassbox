import { useEffect, useState } from "react";
import { api } from "../api/client.ts";
import type { StepDetail } from "../api/types.ts";
import { did, differs, runWord } from "../lib/derive.ts";
import { cost } from "../lib/format.ts";
import { useLoad } from "../lib/hooks.ts";
import { Empty, Failed } from "./bits.tsx";
import { Args } from "./WorldSide.tsx";
import { useLab } from "./context.ts";

// Two runs side by side. The rows line up by step number; the first row that differs is marked.
export function Compare() {
  const { snap, route, run, go, openStep } = useLab();
  const other = route.cmp ?? "";
  // A fork lives in a session of its own, so the run it came from is usually not in this one.
  const far = useLoad(other && !snap.runs[other] ? other : null, 0, () => api.run(other));
  const a = snap.runs[other] ?? far.data, b = run;
  const forked = b?.run.forked_at_step ?? 1;
  const last = Math.max(a?.steps.at(-1)?.step ?? 0, b?.steps.at(-1)?.step ?? 0);
  const versions = `${a?.steps.length}/${b?.steps.length}/${a?.steps.at(-1)?.last_seq}/${b?.steps.at(-1)?.last_seq}`;
  const [details, setDetails] = useState<{ key: string; error?: string; rows: Map<number, [StepDetail | null, StepDetail | null]> } | null>(null);
  const key = a && b ? `${a.run.id}/${b.run.id}` : "";
  useEffect(() => {
    if (!a || !b) return;
    let live = true;
    // Only steps from the fork on can differ, so only they are read. Finished ones are kept.
    void (async () => {
      const rows = new Map<number, [StepDetail | null, StepDetail | null]>();
      try {
        for (let n = forked; n <= last && live; n++) {
          const one = (r: typeof a) => (r.steps.some((s) => s.step === n) ? api.step(r.run.id, n) : null);
          rows.set(n, await Promise.all([one(a), one(b)]));
        }
        if (live) setDetails({ key, rows });
      } catch (err) { if (live) setDetails({ key, rows, error: (err as Error).message }); }
    })();
    return () => { live = false; };
  }, [key, versions]);
  if (far.loading) return <Empty title="Reading the other run…" busy />;
  if (!a || !b) return <Empty title="One of the two runs is missing." action={<button onClick={() => go({ cmp: undefined })}>Back to the trace</button>} />;
  if (details?.error) return <Failed what="The comparison" error={details.error} />;
  const got = details?.key === key ? details.rows : null;
  const nums = Array.from({ length: last }, (_, i) => i + 1);
  const isDiff = (n: number) => { const r = got?.get(n); return !!r && differs(did(r[0]), did(r[1])); };
  const first = nums.find(isDiff) ?? null;
  const both = a.steps.some((s) => s.step === first) && b.steps.some((s) => s.step === first);
  const pair = first !== null ? got!.get(first)! : null;
  const total = (r: typeof a) => r.steps.reduce((s, x) => s + x.cost, 0);
  return (
    <div className="compare">
      <div className="bar"><b>Two runs, side by side</b><span className="grow" /><button onClick={() => go({ cmp: undefined })}>Back to the trace <kbd>Esc</kbd></button></div>
      <p className="verdict" role="status">
        {!got ? "Comparing…" : first === null ? `No difference so far. The fork left at step ${forked}.`
          : both ? <>First difference at <b>step {first}</b>. The fork left at step {forked}. Everything before it is shared.</> : <>The same up to step {first - 1}. One run has not reached step {first}.</>}
      </p>
      <div className="cmp-scroll" tabIndex={0}>
        <table className="cmp">
          <thead><tr><th>Step</th>{[a, b].map((r, i) => <th key={i}><span className="mono">{r.run.id}</span> {i ? "fork" : "original"}, {runWord(r.run).toLowerCase()}, {r.steps.length} steps, cost {cost(total(r))}</th>)}</tr></thead>
          <tbody>
            {nums.map((n) => {
              const row = [a.steps.find((s) => s.step === n), b.steps.find((s) => s.step === n)];
              return [
                <tr key={n} className={n === first ? "first" : isDiff(n) ? "differs" : n < forked ? "shared" : ""}>
                  <th scope="row" className="mono">{n === first ? <span className="tag warn">≠ {n}</span> : isDiff(n) ? `≠ ${n}` : n}</th>
                  {row.map((s, i) => <td key={i}>{s ? <button className="textb" onClick={() => openStep([a, b][i]!.run.id, n, "context", [a, b][i]!.run.session_id)}>{s.title}</button> : <span className="dim">not there</span>}</td>)}
                </tr>,
                n === first && pair && <tr key="why" className="first why"><td />{pair.map((d, i) => <td key={i}>{d?.ops.length ? d.ops.map((o) => <div key={o.op_id}><b className="mono">{o.tool}</b> <span className="tag">{o.phase}</span><Args value={o.args} /></div>) : <span className="dim">no action</span>}{d && d.why.policy.map((p, k) => <p key={k} className="dim">{p.rule}: {p.verdict}, {p.because}</p>)}</td>)}</tr>,
              ];
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
