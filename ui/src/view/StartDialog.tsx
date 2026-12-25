import { useEffect, useRef } from "react";
import type { Lesson, SessionRow } from "../api/types.ts";
import { plural } from "../lib/format.ts";

export type Pending = { others: SessionRow[]; start: () => void; stopFirst: () => void };
// All sessions share one clock, so a lesson that is still under way can move the time of a new one.
export function StartDialog({ pending, lessons, close }: { pending: Pending; lessons: Lesson[]; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => ref.current?.showModal(), []);
  const { others, start, stopFirst } = pending;
  const name = (s: SessionRow) => { const l = lessons.find((x) => x.n === s.lesson); return l ? `lesson ${l.n}, ${l.title}` : "a run of yours"; };
  return (
    <dialog ref={ref} onClose={close} aria-labelledby="start-title">
      <h2 id="start-title">{others.length === 1 ? "Another lesson is unfinished" : `${plural(others.length, "other lesson")} are unfinished`}</h2>
      <ul>{others.slice(0, 5).map((s) => <li key={s.id}>{name(s)}</li>)}{others.length > 5 && <li>and {others.length - 5} more</li>}</ul>
      <p>All lessons share one clock. What is unfinished can move the time of the new one.</p>
      <div className="row"><button className="btn pri" autoFocus onClick={() => { close(); stopFirst(); }}>{others.length === 1 ? "Stop it and start" : "Stop them and start"}</button><button className="btn line" onClick={() => { close(); start(); }}>Start, and let {others.length === 1 ? "it" : "them"} run</button><button className="btn" onClick={close}>Do not start</button></div>
    </dialog>
  );
}
