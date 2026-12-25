import { useMemo, useRef, useState } from "react";
import { clockTime, plural } from "../lib/format.ts";
import { useLab } from "./context.ts";

const H = 44; // each row has the same height, so only the ones on screen are drawn
export function Events() {
  const { snap, openStep } = useLab();
  const [q, setQ] = useState("");
  const [top, setTop] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const rows = useMemo(() => { const w = q.trim().toLowerCase(); return w ? snap.events.filter((e) => `${e.seq} ${e.type} ${e.actor} ${e.summary} ${e.run_id} step ${e.step}`.toLowerCase().includes(w)) : snap.events; }, [snap.events, q]);
  const from = Math.max(0, Math.floor(top / H) - 6), to = Math.min(rows.length, from + Math.ceil((box.current?.clientHeight ?? 900) / H) + 12);
  return (
    <>
      <input className="search" type="search" placeholder="Search" aria-label="Search the events" value={q} onChange={(e) => { setQ(e.target.value); box.current?.scrollTo(0, 0); setTop(0); }} />
      <p className="soft">{plural(rows.length, "event")}</p>
      <div className="events" ref={box} tabIndex={0} onScroll={(e) => setTop(e.currentTarget.scrollTop)}>
        <div style={{ height: rows.length * H }}>{rows.slice(from, to).map((e, i) => (
          <button key={e.seq} style={{ top: (from + i) * H, height: H }} disabled={!e.run_id || !e.step} onClick={() => openStep(e.run_id!, e.step!, "happened")}><span>{e.seq}</span><time>{clockTime(e.at_sim)}</time><b>{e.type}</b><span className="t">{e.summary}</span></button>
        ))}</div>
      </div>
    </>
  );
}
