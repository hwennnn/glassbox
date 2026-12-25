import { useEffect, useMemo, useRef, useState } from "react";
import { spansIn } from "../lib/trace.ts";
import { usePlayForMe } from "./Explore.tsx";
import { useLab, type View } from "./context.ts";

type Hit = { kind: string; text: string; small?: string; go: () => void };
const PLACES: [View, string, string][] = [["lessons", "Lessons", "Every lesson"], ["trace", "Trace", "The open run, step by step"], ["explore", "Explore", "Every step of every run"], ["monitor", "Monitor", "Alerts, cost, errors and time over all runs"], ["fleet", "Fleet", "Many agents on a few workers"], ["shop", "Shop", "What was really paid and sent"], ["bot", "Bot", "Its files, its work, its mail"], ["playground", "Playground", "Change what the model saw, and ask again"], ["improve", "Improve", "Failures, cases, versions"], ["stress", "Stress test", "Every fault, with the protections on and off"], ["guide", "Guide", "The pages to read"]];
const BAR = [["context", "Context", "How full its head is, and every squeeze"], ["budget", "Budget", "What it spent, and its limit"], ["guards", "Guards", "Which protections are on, and which stepped in"], ["health", "Health", "Worker, lease, waiting, tries"]] as const;
// One field for everything: a page, a lesson, a step of the open run, something to do.
export function Palette({ close, openKeys }: { close: () => void; openKeys: () => void }) {
  const { catalog, visit, startLesson, items, openStep, playAll, go, route, run } = useLab();
  const ref = useRef<HTMLDialogElement>(null), start = usePlayForMe();
  const [text, setText] = useState(""), [at, setAt] = useState(0);
  useEffect(() => ref.current?.showModal(), []);
  const all = useMemo((): Hit[] => [
    ...PLACES.map(([id, name, small]) => ({ kind: "Page", text: name, small, go: () => visit(id) })),
    { kind: "Page", text: "SQL", small: "Ask the tables yourself, in Explore", go: () => go({ view: "explore", sql: "1", left: undefined, cmp: undefined }) },
    ...(catalog?.lessons.map((l) => ({ kind: "Lesson", text: `${l.n}. ${l.title}`, small: l.one_line, go: () => void startLesson(l.id) })) ?? []),
    ...spansIn(items).filter((s) => s.last).map((s) => ({ kind: "Step", text: `${s.step.step}. ${s.text}`, small: s.small || s.said, go: () => { visit("trace"); openStep(s.run, s.step.step); } })),
    ...(route.s && run ? [{ kind: "Do", text: "Play", small: "Let the agent go on", go: () => playAll("play") }, { kind: "Do", text: "Pause", small: "Stop at the end of this part", go: () => playAll("pause") }, ...BAR.map(([sheet, text, small]) => ({ kind: "Panel", text, small, go: () => go({ sheet }) })), { kind: "Do", text: "Show every event", small: "The raw log", go: () => go({ sheet: "events" }) }] : []),
    { kind: "Do", text: "Play lessons 1 to 6 for me", small: "In the background, to have steps to look at", go: () => { visit("explore"); start(); } },
    { kind: "Do", text: "Show the keys", go: openKeys },
  ], [catalog, items, route.s, run]);
  const want = text.toLowerCase().split(/\s+/).filter(Boolean);
  const hits = all.filter((h) => want.every((w) => `${h.kind} ${h.text} ${h.small ?? ""}`.toLowerCase().includes(w))).slice(0, 60);
  const pick = (h: Hit | undefined) => { if (h) { ref.current?.close(); h.go(); } };
  useEffect(() => { ref.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" }); }, [at]);
  return (
    <dialog ref={ref} className="palette" onClose={close} onClick={(e) => { if (e.target === ref.current) ref.current.close(); }} aria-label="Search">
      <input autoFocus value={text} placeholder="Search lessons, steps, pages, actions" role="combobox" aria-expanded="true" aria-controls="hits" aria-activedescendant={`hit-${at}`} onChange={(e) => { setText(e.target.value); setAt(0); }}
        onKeyDown={(e) => { if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setAt((i) => Math.max(0, Math.min(hits.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)))); } else if (e.key === "Enter") { e.preventDefault(); pick(hits[at]); } }} />
      <ul id="hits" role="listbox" aria-label="Results">{hits.map((h, i) => <li key={`${h.kind}${h.text}`} id={`hit-${i}`} role="option" aria-selected={i === at} onMouseMove={() => i !== at && setAt(i)} onClick={() => pick(h)}><span>{h.kind}</span><b>{h.text}</b>{h.small && <small>{h.small}</small>}</li>)}</ul>
      {!hits.length && <p className="soft">Nothing has these words.</p>}
    </dialog>
  );
}
