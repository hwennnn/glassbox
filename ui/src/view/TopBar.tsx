import { useState } from "react";
import type { Lesson } from "../api/types.ts";
import { dayTime } from "../lib/format.ts";
import { useLab } from "./context.ts";

export function TopBar({ lessons, openKeys }: { lessons: Lesson[]; openKeys: () => void }) {
  const { snap, route, go, lesson, startLesson, atSim } = useLab();
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  const s = snap.session;
  const flip = () => {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("theme", next);
    setTheme(next);
  };
  const view = route.view ?? "run";
  return (
    <header className="top">
      <button className="name" onClick={() => go({ s: undefined, run: undefined, step: undefined, cmp: undefined, view: undefined, doc: undefined, page: undefined, q: undefined })}>Glassbox</button>
      {route.s && (
        <>
          <label className="pick"><span className="sr">Lesson</span>
            <select value={lesson?.id ?? ""} onChange={(e) => void startLesson(e.target.value)}>
              {!lesson && <option value="">{s?.lesson ?? "…"}</option>}
              {lessons.map((l) => <option key={l.id} value={l.id}>{l.n}. {l.title}</option>)}
            </select>
          </label>
          <nav aria-label="Views">
            {[["run", "Run"], ["bot", "Bot"], ["improve", "Improve"]].map(([id, name]) => <button key={id} aria-current={view === id ? "page" : undefined} onClick={() => go({ view: id })}>{name}</button>)}
          </nav>
        </>
      )}
      <span className="grow" />
      {s && (
        <>
          <span className="model" title="Which model answers">{s.model.mode === "sim" ? "Simulated model" : "Live model"} <span className="mono">{s.model.name}</span></span>
          <span className="clock" title="The simulated clock"><span className="dim">{atSim === null ? "Sim clock" : "Looking at"}</span> <time className="mono">{dayTime(atSim ?? s.clock.now)}</time></span>
          <span className={`link ${snap.link}`}>{{ live: "Connected", connecting: "Connecting", lost: "Not connected" }[snap.link]}</span>
        </>
      )}
      <button className="quiet" onClick={openKeys}>Keys</button>
      <button className="quiet" onClick={flip}>{theme === "dark" ? "Light" : "Dark"}</button>
    </header>
  );
}
