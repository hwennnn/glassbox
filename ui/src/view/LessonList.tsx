import type { Lesson } from "../api/types.ts";
import type { Loaded } from "../lib/hooks.ts";
import { words } from "../lib/format.ts";
import { Empty, Failed } from "./bits.tsx";
import { useLab } from "./context.ts";

export function LessonList({ lessons }: { lessons: Loaded<Lesson[]> }) {
  const { startLesson } = useLab();
  if (lessons.error) return <Failed what="The lessons" error={lessons.error} retry={lessons.reload} />;
  if (!lessons.data) return <Empty title="Reading the lessons…" busy />;
  return (
    <main className="lessons">
      <h1>Choose a lesson</h1>
      <p className="dim">Each one starts a fresh shop with its own agent. Nothing outside this computer is touched.</p>
      <ol>
        {lessons.data.map((l) => (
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
