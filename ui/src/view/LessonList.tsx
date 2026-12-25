import { api } from "../api/client.ts";
import type { Lab } from "../api/types.ts";
import { useLoad, type Loaded } from "../lib/hooks.ts";
import { words } from "../lib/format.ts";
import { Empty, Failed } from "./bits.tsx";
import { useLab } from "./context.ts";

export function LessonList({ lessons }: { lessons: Loaded<Lab> }) {
  const { startLesson, go, act, stopSessions } = useLab();
  const sessions = useLoad("sessions", 0, api.sessions);
  if (lessons.error) return <Failed what="The lessons" error={lessons.error} retry={lessons.reload} />;
  if (!lessons.data) return <Empty title="Reading the lessons…" busy />;
  const list = lessons.data.lessons, first = list[0];
  const open = (sessions.data ?? []).filter((s) => s.moving > 0);
  const title = (n: number | null) => { const l = list.find((x) => x.n === n); return l ? `${l.n}. ${l.title}` : "A run without a lesson"; };
  return (
    <main className="lessons">
      <h1>Watch an agent keep a small shop's books, see what was in its head at each step, then break it.</h1>
      {first && <p className="start"><button className="main" onClick={() => void startLesson(first.id)}>Start with lesson 1</button> <span className="dim">Ten minutes. All of it is made up and stays on this computer.</span></p>}
      {open.length > 0 && <section aria-label="Unfinished"><h2>Unfinished</h2><ul className="unfinished">{open.slice(0, 5).map((s) => <li key={s.id}><button className="textb" onClick={() => go({ s: s.id, view: list.find((l) => l.n === s.lesson)?.view })}>{title(s.lesson)}</button> <span className="mono dim">{s.id}</span></li>)}</ul>
        <button onClick={() => void act("Stopping them", () => stopSessions(open)).then(sessions.reload)}>{open.length === 1 ? "Stop it" : `Stop all ${open.length}`}</button></section>}
      <h2>All lessons</h2>
      <ol>
        {list.map((l) => (
          <li key={l.id}>
            <button onClick={() => void startLesson(l.id)}>
              <span className="n mono">{l.n}</span>
              <span className="t">{l.title}</span>
              <span className="d">{l.one_line}</span>
              <span className="g">{l.guards.map(words).join(", ")}</span>
            </button>
          </li>
        ))}
      </ol>
    </main>
  );
}
