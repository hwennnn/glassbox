import { useEffect, useRef } from "react";
import { api } from "../api/client.ts";
import { isOver } from "../lib/derive.ts";
import type { Lab } from "./context.ts";

export const TABS = ["phases", "context", "why", "actions", "saved", "learn"];
const LIST: [string, string][] = [["j / k", "next or previous step"], ["1 to 6", "part of the open step"], ["Esc", "close the step"], ["p", "play or pause"], ["n", "next step of the agent"], ["l", "follow live"], ["/", "search the trace"], ["?", "this list"]];

export function useKeys(lab: Lab, toggle: () => void) {
  const now = useRef(lab);
  now.current = lab;
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.metaKey || e.ctrlKey || e.altKey || t.matches("input, textarea, select")) return;
      const { route, run, go, act, setAt, openStep, snap, playAll } = now.current;
      if (e.key === "?") return toggle();
      if (!run || (route.view ?? "run") !== "run") return;
      const steps = run.steps.map((s) => s.step);
      const here = route.step ? steps.indexOf(Number(route.step)) : -1;
      if (e.key === "j" || e.key === "k") {
        const to = here < 0 ? (e.key === "j" ? 0 : steps.length - 1) : here + (e.key === "j" ? 1 : -1);
        if (steps[to] !== undefined) openStep(run.run.id, steps[to]);
      } else if (e.key === "Escape") go(route.cmp ? { cmp: undefined } : { step: undefined });
      else if (e.key === "p") playAll(snap.session!.runs.some((r) => !isOver(r) && r.pause_mode === "play") ? "pause" : "play");
      else if (e.key === "n") void act("Next step", () => api.control(run.run.id, "step"));
      else if (e.key === "l") setAt(null);
      else if (e.key === "/") { e.preventDefault(); document.getElementById("search")?.focus(); }
      else if (/^[1-6]$/.test(e.key) && route.step) go({ tab: TABS[Number(e.key) - 1] }, true);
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
      <dl className="keys">{LIST.map(([k, v]) => <div key={k}><dt><kbd>{k}</kbd></dt><dd>{v}</dd></div>)}</dl>
      <form method="dialog"><button>Close</button></form>
    </dialog>
  );
}
