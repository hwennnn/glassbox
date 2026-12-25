import { useEffect, useState } from "react";
import { api } from "../api/client.ts";
import type { Lesson, SessionRow } from "../api/types.ts";
import { cameOf, type Came } from "../lib/came.ts";
import { wayOf } from "../lib/guides.ts";
import { useLoad, type Loaded } from "../lib/hooks.ts";
import { Empty, Failed, Icon } from "./bits.tsx";
import { useLab } from "./context.ts";
import { Pic } from "./Pic.tsx";

// The words beside a lesson are ours. A lesson that has none here still shows, at the end, in its own words.
const CHAPTERS: [string, string, [number, string][]][] = [
  ["It survives", "Crashes, lost replies, two workers at once.", [[1, "What an agent does all day"], [2, "What does the next worker know?"], [3, "The bank did it. We never heard."], [4, "One was frozen, and wakes up late"]]],
  ["It remembers, and forgets", "A small head, a long job, two days of sleep.", [[5, "What may go, and what may not"], [6, "Same work, twice the cost"], [7, "Who is right when it wakes?"], [15, "A stranger plants a fact"]]],
  ["It stays in line", "Approvals, traps, money, and knowing it is wrong.", [[8, "You said yes to one amount. It wants another."], [9, "The model believes it. What holds?"], [10, "And nothing had been sent"], [11, "Busy, and getting nowhere"], [12, "Two runs, one purse"], [16, "Which change may ship?"]]],
  ["It lives with you", "How a bot with its own files and memory is built.", [[13, "You edit its files. How does it find out?"], [14, "You ask while it works"]]],
  ["It takes on more", "Know-how, helpers, and a job of many days.", [[17, "Many skills, and room for one"], [18, "A pile of contracts, one answer"], [19, "Nobody here was there on the first day"]]],
  ["It runs for real", "Deploys, half-done work, and the word stop.", [[20, "You deploy while it sleeps"], [21, "Ordered and paid, and no van"], [22, "One bad job stops the good ones"], [23, "Two schedulers, and a weekend off"]]],
];
// Three lessons that show the idea: it survives, it remembers, it stays in line.
const SHORT: [number, string][] = [[2, "Kill it halfway. The next worker goes on."], [5, "Fill its memory. See what may be lost."], [9, "Send it a trap. See what stops it."]];

export function Lessons({ lessons }: { lessons: Loaded<{ lessons: Lesson[] }> }) {
  const { startLesson, go } = useLab();
  const rows = useLoad(lessons.data ? "sessions" : null, 0, api.sessions).data;
  const came = useCame(lessons.data?.lessons ?? null, rows);
  if (!lessons.data) return lessons.error ? <Failed what="The lessons" error={lessons.error} retry={lessons.reload} /> : <Empty title="Reading the lessons…" busy />;
  const by = new Map(lessons.data.lessons.map((l) => [l.n, l]));
  const placed = new Set(CHAPTERS.flatMap(([, , list]) => list.map(([n]) => n))), rest = lessons.data.lessons.filter((l) => !placed.has(l.n));
  const chapters: typeof CHAPTERS = rest.length ? [...CHAPTERS, ["And more", "", rest.map((l) => [l.n, l.one_line])]] : CHAPTERS;
  const played = new Set(rows?.map((r) => r.lesson)), next = lessons.data.lessons.find((l) => !played.has(l.n)), done = lessons.data.lessons.filter((l) => played.has(l.n)).length, fresh = !done;
  return (
    <div className="home">
      <div className="hero">
        <div><h1>Watch an agent work for days. Then break it.</h1><p>A bookkeeper runs a small shop on this computer. Open any step to see what it knew and why it acted.</p></div>
        <div className="hero-do">{next && <button className="btn pri" onClick={() => void startLesson(next.id)}>{fresh ? "Start with lesson 1" : `Go on with lesson ${next.n}`}</button>}{!fresh && <small>{done} of {lessons.data.lessons.length} played</small>}</div>
      </div>
      <section className="five" aria-label="The short way"><h2>Only five minutes? Play these three.</h2>
        <ol>{SHORT.map(([n, say]) => { const l = by.get(n); return l && <li key={n}><button onClick={() => void startLesson(l.id)}><Pic n={n} /><b>{say}</b><small>{played.has(n) ? "Played. Play it again" : `Lesson ${n}`}</small></button></li>; })}</ol></section>
      {chapters.map(([name, about, list]) => (
        <section className="ch" key={name}><div><h2>{name}</h2><p>{about}{name === "It lives with you" && <> <button className="link" onClick={() => go({ doc: "docs/ORCA-BOTS.md" })}>Read how</button></>}</p></div>
          <div className="ls">{list.map(([n, say]) => { const l = by.get(n); return l && <div className="l-box" key={n}><button className="l" onClick={() => void startLesson(l.id)}><Pic n={n} /><span><b><i>{n}</i> {l.title}</b>{say}</span></button>{came.has(n) && <Result l={l} c={came.get(n)!} />}</div>; })}</div></section>
      ))}
    </div>
  );
}
// Under a lesson that was played: how it ended the last time, and the way back to that run.
function Result({ l, c }: { l: Lesson; c: Came }) {
  const { go } = useLab();
  const way = c.variant !== null && l.variants.length > 1 ? wayOf(l.n, c.variant, l.variants[c.variant]!.name) : "";
  const say = c.state === "waits" ? "It waits for your answer." : c.state === "open" ? "Not finished yet. Go on." : c.end.say || "It is over.";
  const tone = c.state !== "over" ? "warn" : c.end.ok === false ? "bad" : c.end.ok ? "good" : "";
  return <button className={`came ${tone}`} title="Open this run again" onClick={() => go({ s: c.session, run: c.run, v: c.variant === null ? undefined : String(c.variant), view: undefined, step: undefined })}><Icon name={c.state === "waits" ? "ask" : c.state === "open" ? "clock" : c.end.ok === false ? "x" : c.end.ok ? "done" : "look"} /><span>{way && <b>{way}. </b>}{say}</span></button>;
}
// Four lessons at a time, so that a full lab does not ask for everything at once.
function useCame(lessons: Lesson[] | null, rows: SessionRow[] | null): Map<number, Came> {
  const [came, set] = useState(new Map<number, Came>());
  useEffect(() => {
    if (!lessons || !rows) return;
    let live = true;
    const todo = lessons.flatMap((l) => { const row = rows.find((r) => r.lesson === l.n); return row ? [{ l, row }] : []; });
    const work = async () => { for (let next = todo.shift(); live && next; next = todo.shift()) { const { l, row } = next, one = await cameOf(l, row).catch(() => null); if (live && one) set((old) => new Map(old).set(l.n, one)); } };
    for (let i = 0; i < 4; i++) void work();
    return () => { live = false; };
  }, [lessons, rows]);
  return came;
}
