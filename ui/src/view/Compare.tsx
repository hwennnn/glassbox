import { useEffect, useMemo, useState } from "react";
import { api } from "../api/client.ts";
import type { RunDetail, StepDetail } from "../api/types.ts";
import { did, differs, isOver } from "../lib/derive.ts";
import { takenOut } from "../lib/layers.ts";
import { cost } from "../lib/format.ts";
import { useLoad } from "../lib/hooks.ts";
import { callOf, tell, wants } from "../lib/words.ts";
import { Empty, Failed } from "./bits.tsx";
import { doing } from "./Agent.tsx";
import { useLab } from "./context.ts";

type Pair = [StepDetail | null, StepDetail | null];
// Two runs side by side. The first thing that differs is large; the rest is quiet.
export function Compare() {
  const { snap, route, run, go } = useLab();
  const other = route.cmp ?? "";
  // A copy lives in a session of its own, so the run it came from is usually not in this one.
  const far = useLoad(other && !snap.runs[other] ? other : null, 0, () => api.run(other));
  const a = snap.runs[other] ?? far.data, b = run;
  const forked = b?.run.forked_at_step ?? 1, last = Math.max(a?.steps.at(-1)?.step ?? 0, b?.steps.at(-1)?.step ?? 0);
  const [got, setGot] = useState<{ key: string; error?: string; rows: Map<number, Pair> } | null>(null);
  const key = a && b ? `${a.run.id}/${b.run.id}` : "", version = `${a?.steps.at(-1)?.last_seq}/${b?.steps.at(-1)?.last_seq}`;
  useEffect(() => {
    if (!a || !b) return;
    let live = true;
    // Only steps from the split on can differ, so only they are read.
    void (async () => {
      const rows = new Map<number, Pair>();
      const one = (r: RunDetail, n: number) => (r.steps.some((s) => s.step === n) ? api.step(r.run.id, n) : null);
      try {
        for (let n = forked; n <= last && live; n++) rows.set(n, await Promise.all([one(a, n), one(b, n)]));
        if (live) setGot({ key, rows });
      } catch (err) { if (live) setGot({ key, rows, error: (err as Error).message }); }
    })();
    return () => { live = false; };
  }, [key, version]);
  const rows = got?.key === key ? got.rows : null;
  const nums = useMemo(() => (rows ? [...rows.keys()] : []), [rows]);
  if (far.loading) return <Empty title="Reading the other run…" busy />;
  if (!a || !b) return <Empty title="One of the two runs is not here any more." action={<button className="btn line" onClick={() => go({ cmp: undefined })}>Close</button>} />;
  if (got?.error) return <Failed what="The two runs" error={got.error} />;
  const over = isOver(b.run), without = takenOut(snap.session), from = `The copy began at step ${forked}${without ? `, without “${without}”` : ""}`;
  const isDiff = (n: number) => { const r = rows!.get(n)!; return differs(did(r[0]), did(r[1])); };
  const both = (n: number) => rows!.get(n)!.every(Boolean);
  const first = nums.find((n) => both(n) && isDiff(n)) ?? null;
  const say = (d: StepDetail | null) => (d ? tell(d.ops.map(callOf), d.title) : null);
  const total = (r: RunDetail) => r.steps.reduce((s, x) => s + x.cost, 0);
  const side = (r: RunDetail, d: StepDetail | null, name: string) => (
    <div><h3>{name}</h3>{d ? <><p className="lead">{say(d)!.text}{say(d)!.small && <small>{say(d)!.small}</small>}</p><p className="soft">It chose to {d.ops.length ? d.ops.map(wants).join(", and ") : "do nothing"}.</p></> : <p className="soft">It did not come this far.</p>}<p className="soft">{doing(r, false)[0]} after {r.steps.length} steps, for {cost(total(r))}.</p></div>
  );
  return (
    <section className="compare" aria-label="Two runs">
      <div className="d-top"><h2>{!rows ? "Comparing…" : first === null ? (over ? "No difference" : "No difference so far") : `They part at step ${first}`}</h2><button className="btn line" onClick={() => go({ cmp: undefined })}>Close</button></div>
      {Array.isArray(b.run.settings?.overrides) && b.run.settings.overrides.length > 0 && <p className="note">You changed the prompt of the copy, not the rules of the shop. The checks at the end are the same as in the first run.</p>}
      <p className="sub">{first === null ? (over ? `${from}, and it did the same to its end.` : `${from}, and did the same until now.${b.run.state === "needs_you" ? " It waits for your answer." : b.run.pause_mode === "play" ? "" : " Press Play to let it go on."}`) : `${from}. ${first === forked ? "It acted differently at once." : `It first acted differently at step ${first}.`}`}</p>
      {rows && first !== null && <div className="two">{side(a, rows.get(first)![0], "The first run")}{side(b, rows.get(first)![1], "The copy")}</div>}
      {rows && nums.length > 0 && <details className="more-in"><summary>All steps from the split</summary><table><tbody>{nums.map((n) => { const p = rows.get(n)!; return <tr key={n} className={isDiff(n) ? "" : "soft"}><td>{n}</td>{p.map((d, i) => <td key={i}>{d ? <>{say(d)!.text}{say(d)!.small && `, ${say(d)!.small}`}</> : "not there"}</td>)}</tr>; })}</tbody></table></details>}
    </section>
  );
}
