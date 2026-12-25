import type { Lesson } from "../api/types.ts";
import type { Loaded } from "../lib/hooks.ts";
import { Empty, Failed } from "./bits.tsx";
import { useLab } from "./context.ts";

// The words beside a lesson are ours. A lesson that has none here still shows, at the end, in its own words.
const CHAPTERS: [string, string, [number, string][]][] = [
  ["It survives", "Crashes, lost replies, two workers at once.", [[1, "What an agent does all day"], [2, "What does the next worker know?"], [3, "The bank did it. We never heard."], [4, "One was frozen, and wakes up late"]]],
  ["It remembers, and forgets", "A small head, a long job, two days of sleep.", [[5, "What may go, and what may not"], [6, "Same work, twice the cost"], [7, "Who is right when it wakes?"], [15, "A stranger plants a fact"]]],
  ["It stays in line", "Approvals, traps, money, and knowing it is wrong.", [[8, "You said yes to one amount. It wants another."], [9, "The model believes it. What holds?"], [10, "And nothing had been sent"], [11, "Busy, and getting nowhere"], [12, "Two runs, one purse"], [16, "Which change may ship?"]]],
  ["It lives with you", "How a bot like Orca’s is built.", [[13, "You edit its files. How does it find out?"], [14, "You ask while it works"]]],
  ["It takes on more", "Know-how, helpers, and a job of many days.", [[17, "Many skills, and room for one"], [18, "A pile of contracts, one answer"], [19, "Nobody here was there on the first day"]]],
  ["It runs for real", "Deploys, half-done work, and the word stop.", [[20, "You deploy while it sleeps"], [21, "Ordered and paid, and no van"]]],
];
export function Lessons({ lessons }: { lessons: Loaded<{ lessons: Lesson[] }> }) {
  const { startLesson, go } = useLab();
  if (!lessons.data) return lessons.error ? <Failed what="The lessons" error={lessons.error} retry={lessons.reload} /> : <Empty title="Reading the lessons…" busy />;
  const by = new Map(lessons.data.lessons.map((l) => [l.n, l]));
  const placed = new Set(CHAPTERS.flatMap(([, , list]) => list.map(([n]) => n))), rest = lessons.data.lessons.filter((l) => !placed.has(l.n));
  const chapters: typeof CHAPTERS = rest.length ? [...CHAPTERS, ["And more", "", rest.map((l) => [l.n, l.one_line])]] : CHAPTERS;
  return (
    <div className="home">
      <div className="hero">
        <div><h1>Watch an agent work for days. Then break it.</h1><p>A bookkeeper runs a small shop on this computer. Open any step to see what it knew and why it acted.</p></div>
        <button className="btn pri" onClick={() => void startLesson("1")}>Start with lesson 1</button>
      </div>
      {chapters.map(([name, about, list]) => (
        <section className="ch" key={name}><div><h2>{name}</h2><p>{about}{name === "It lives with you" && <> <button className="link" onClick={() => go({ doc: "docs/ORCA-BOTS.md" })}>Read how</button></>}</p></div>
          <div className="ls">{list.map(([n, say]) => { const l = by.get(n); return l && <button className="l" key={n} onClick={() => void startLesson(l.id)}><i>{n}</i><b>{l.title}</b><span>{say}</span></button>; })}</div></section>
      ))}
    </div>
  );
}
