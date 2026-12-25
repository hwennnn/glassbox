import { useEffect, useRef } from "react";
import { api } from "../api/client.ts";
import { isOver } from "../lib/derive.ts";
import type { Part } from "../lib/story.ts";
import type { Lab } from "./context.ts";

const PARTS = ["saw", "chose", "happened", "saved"];
const LIST: [string, string][] = [["↑ ↓", "step before, step after"], ["→ ←", "open and close the parts of a step"], ["1 to 4", "Saw, Chose, Did, Saved"], ["/", "search"], ["Enter", "in Explore: go to the trace"], ["Esc", "close the step"], ["p", "play or pause"], ["n", "one step"], ["?", "this list"]];
export function useKeys(lab: Lab, toggle: () => void, find: () => void) {
  const now = useRef(lab);
  now.current = lab;
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if ((e.metaKey || e.ctrlKey) && e.key === "k") { e.preventDefault(); return find(); }
      if (e.metaKey || e.ctrlKey || e.altKey || t.matches("input, textarea, select") || document.querySelector("dialog[open]")) return;
      const { route, run, go, act, openStep, snap, playAll, view } = now.current;
      if (e.key === "?") return toggle();
      if (e.key === "/" && view !== "explore") { e.preventDefault(); return find(); }
      if (!run || !route.s || ["lessons", "guide", "monitor", "fleet", "stress", "playground"].includes(view)) return;
      const steps = run.steps.map((s) => s.step), here = route.step ? steps.indexOf(Number(route.step)) : -1;
      const down = e.key === "j" || e.key === "ArrowDown";
      if (view === "explore" && e.key !== "Escape" && !/^[1-4]$/.test(e.key)) return; // the table has its own
      if (down || e.key === "k" || (e.key === "ArrowUp" && here >= 0)) {
        if (t.matches("[role=separator], .chat, pre") || (e.key === "ArrowDown" && here < 0 && t.matches(".chat *"))) return;
        e.preventDefault();
        t.blur(); // or the row that was pressed would keep a frame while another one is lit
        const to = here < 0 ? (down ? 0 : steps.length - 1) : here + (down ? 1 : -1);
        if (steps[to] !== undefined) openStep(run.run.id, steps[to], (route.part ?? "saw") as Part);
      } else if (e.key === "Escape") go(route.cmp ? { cmp: undefined } : { step: undefined });
      else if (e.key === "p") playAll(snap.session!.runs.some((r) => !isOver(r) && r.pause_mode === "play") ? "pause" : "play");
      else if (e.key === "n") void act("One step", () => api.control(run.run.id, "step"));
      else if (/^[1-4]$/.test(e.key) && route.step) go({ part: PARTS[Number(e.key) - 1] }, true);
    };
    addEventListener("keydown", on);
    return () => removeEventListener("keydown", on);
  }, []);
}
export function Keys({ close }: { close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => ref.current?.showModal(), []);
  return (
    <dialog ref={ref} onClose={close} aria-labelledby="keys-title">
      <h2 id="keys-title">Keys</h2>
      <dl className="kv">{LIST.map(([k, v]) => <div key={k}><dt><kbd>{k}</kbd></dt><dd>{v}</dd></div>)}</dl>
      <form method="dialog"><button className="btn line">Close</button></form>
    </dialog>
  );
}
