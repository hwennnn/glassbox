import type { Lesson } from "../api/types.ts";
import type { Loaded } from "../lib/hooks.ts";
import { Empty, Failed, Icon } from "./bits.tsx";
import { useLab } from "./context.ts";

const CHAPTERS: [string, string, [number, string][]][] = [
  ["It survives", "Crashes, lost replies, two workers at once.", [[1, "What an agent does all day"], [2, "What does the next worker know?"], [3, "The bank did it. We never heard."], [4, "One was frozen, and wakes up late"]]],
  ["It remembers, and forgets", "A small head, a long job, two days of sleep.", [[5, "What may go, and what may not"], [6, "Same work, twice the cost"], [7, "Who is right when it wakes?"], [15, "A stranger plants a fact"]]],
  ["It stays in line", "Approvals, traps, money, and knowing it is wrong.", [[8, "You said £640. It wants £1,640."], [9, "The model believes it. What holds?"], [10, "And nothing had been sent"], [11, "Busy, and getting nowhere"], [12, "Two runs, one purse"], [16, "Which change may ship?"]]],
  ["It lives with you", "How a bot like Orca’s is built.", [[13, "You edit its files. How does it find out?"], [14, "You ask while it works"]]],
];
export function Lessons({ lessons }: { lessons: Loaded<{ lessons: Lesson[] }> }) {
  const { startLesson, go } = useLab();
  if (!lessons.data) return lessons.error ? <Failed what="The lessons" error={lessons.error} retry={lessons.reload} /> : <Empty title="Reading the lessons…" busy />;
  const by = new Map(lessons.data.lessons.map((l) => [l.n, l]));
  return (
    <main className="home">
      <div className="hero">
        <div><h1>Watch an agent work for days. Then break it.</h1><p>A bookkeeper runs a small shop on this computer. Open any step to see what it knew and why it acted.</p><button className="btn pri" onClick={() => void startLesson("1")}>Start with lesson 1</button></div>
        <div className="loop" aria-hidden="true">
          <Demo icon="pay" text="Paid Dockside Paper" small="£240.00" no="10" />
          <Demo icon="x" tone="bad" text="The worker was killed" small="after the bank paid, before it heard" />
          <Demo icon="over" text="A new worker took over" small="asked the bank first, and did not pay again" />
          <Demo icon="pay" text="Paid Lantern Press" small="£180.50" no="11" />
        </div>
      </div>
      {CHAPTERS.map(([name, about, list]) => (
        <section className="ch" key={name}><div><h2>{name}</h2><p>{about}{name === "It lives with you" && <> <button className="link" onClick={() => go({ doc: "docs/ORCA-BOTS.md" })}>Read how</button></>}</p></div>
          <div className="ls">{list.map(([n, say]) => { const l = by.get(n); return l && <button className="l" key={n} onClick={() => void startLesson(l.id)}><i>{n}</i><span><b>{l.title}</b>{say}</span></button>; })}</div></section>
      ))}
    </main>
  );
}
const Demo = ({ icon, text, small, no, tone = "" }: { icon: "pay" | "x" | "over"; text: string; small: string; no?: string; tone?: string }) => <div className={`s ${tone}`}><span className="ic"><Icon name={icon} /></span><span className="t">{text}<small>{small}</small></span><span className="no">{no}</span></div>;
