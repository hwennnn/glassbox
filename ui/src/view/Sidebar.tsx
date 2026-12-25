import { twiceIn } from "../lib/derive.ts";
import { num } from "../lib/format.ts";
import { useFired, useNeed } from "./Alerts.tsx";
import { useLab, type View } from "./context.ts";

const D: Record<View, string> = { playground: "M4 2.500l7 4.500-7 4.500z", lessons: "M2 7l5-4.500L12 7v5H2z", trace: "M2 3h10M4 7h7M4 11h5", explore: "M2 2.500h10v9H2zM2 5.500h10M6 5.500v6", monitor: "M2 12V8M5.300 12V4M8.700 12V6.500M12 12V2.500", fleet: "M2 3.500h5M8.500 3.500H12M2 7h3M6.500 7H12M2 10.500h7", shop: "M2 5h10l-1 7H3zM5 5V3h4v2", bot: "M3 5h8v6.500H3zM7 5V2.500M5.500 8h.01M8.500 8h.01", improve: "M2 11l3.500-4 2.500 2 4-6", guide: "M3 2h8v10H3zM5.500 2v10", stress: "M7 1.500l4.500 2v3.500c0 2.500-2 4.500-4.500 5.500c-2.500-1-4.500-3-4.500-5.500V3.500z" };
const Pic = ({ d }: { d: string }) => <svg width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>;
// Four short groups. A new page is one line in the group whose question it answers.
const ALL: [string, [View, string][]][] = [
  ["Learn", [
    ["lessons", "Lessons"],
    ["guide", "Guide"],
  ]],
  ["This run", [
    ["trace", "Trace"],
    ["shop", "Shop"],
    ["bot", "Bot"],
  ]],
  ["All runs", [
    ["monitor", "Monitor"],
    ["explore", "Explore"],
    ["fleet", "Fleet"],
  ]],
  ["Prove it", [
    ["playground", "Playground"],
    ["improve", "Improve"],
    ["stress", "Stress test"],
  ]],
];
// Plain names, always in the same place. Folded, the names are read out and shown on hover.
export function Sidebar({ open, flip, search }: { open: boolean; flip: (() => void) | null; search: () => void }) {
  const { snap, view, visit, run, route } = useLab();
  const fired = useFired(), need = useNeed();
  const world = route.s ? snap.world : null, paid = world?.bank.filter((r) => r.run_id && Number(r.amount) > 0).length ?? 0;
  const twice = !!world && (["bank", "mail", "texts"] as const).some((k) => twiceIn(world[k]).size > 0);
  const more: Partial<Record<View, string>> = { trace: route.s && run ? num(run.steps.length) : "", monitor: need ? `${need} ${need === 1 ? "needs" : "need"} you` : fired ? `${fired} new` : "", shop: twice ? "twice" : paid ? `${paid} paid` : "" };
  return (
    <nav className="side" aria-label="Pages">
      <button className="logo" onClick={() => visit("lessons")} aria-label="Glassbox"><Pic d="M2 2h10v10H2zM4.500 5h5M4.500 8.500h3" />{open && "Glassbox"}</button>
      <button className="item find" onClick={search} title={open ? undefined : "Search"} aria-label="Search"><Pic d="M6 2.500a3.500 3.500 0 1 0 .01 0M8.700 8.700L12 12" />{open && <>Search<kbd>⌘K</kbd></>}</button>
      {ALL.map(([title, group]) => <div key={title} role="group" aria-label={title}>{open && <h2>{title}</h2>}{group.map(([id, name]) => <button key={id} className="item" aria-label={name} title={open ? undefined : name} aria-current={view === id ? "page" : undefined} data-tip={`tab-${id}`} onClick={() => visit(id)}><Pic d={D[id]} />{open && <>{name}{more[id] && <small className={more[id] === "twice" ? "bad" : ""}>{more[id]}</small>}</>}</button>)}</div>)}
      <span className="grow" />
      {flip && <button className="item" onClick={flip} aria-expanded={open} aria-label={open ? "Fold the sidebar" : "Unfold the sidebar"}><Pic d={open ? "M8.500 3.500L5 7l3.500 3.500M11.500 3v8" : "M5.500 3.500L9 7l-3.500 3.500M2.500 3v8"} />{open && "Fold"}</button>}
    </nav>
  );
}
