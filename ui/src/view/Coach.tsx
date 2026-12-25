import { useEffect, useState } from "react";
import { api } from "../api/client.ts";
import { isOver } from "../lib/derive.ts";
import { list } from "../lib/facts.ts";
import { words } from "../lib/format.ts";
import { GUARD, offHere } from "../lib/ways.ts";
import { wholeOf } from "../lib/whole.ts";
import { endOf, givenHere, type End } from "../lib/ends.ts";
import { guideOf, next, orderOf, wayOf, type Seen } from "../lib/guides.ts";
import { useLoad } from "../lib/hooks.ts";
import type { Part } from "../lib/story.ts";
import { Icon } from "./bits.tsx";
import { takenOut } from "../lib/layers.ts";
import { isShort, wayOn } from "../lib/short.ts";
import { RULES } from "../lib/rules.ts";
import { useLab } from "./context.ts";

// One line: do this now. It moves on by itself, and the place it speaks of gets a ring. In the sidebar and on
// tabs a ring reads as the focus of the keyboard, so there the place gets a dot (`--spot` in the styles).
export function Coach() {
  const { snap, lesson, variant, catalog, route, view, look, run, startLesson, setLook, go, visit } = useLab();
  const s = snap.session!, tips = lesson ? guideOf(lesson.n, variant) : [];
  const runs = s.runs.flatMap((r) => snap.runs[r.id] ?? []);
  const whole = wholeOf(s.runs, snap.events);
  const seen: Seen = {
    events: snap.events, runs, world: snap.world, limit: s.budget_limit ?? null, asks: runs.flatMap((r) => r.approvals), over: whole ? whole.over : s.runs.length > 0 && s.runs.every(isOver),
    run: s.runs.findIndex((r) => r.id === run?.run.id), step: route.step ? Number(route.step) : null, part: (route.part ?? "saw") as Part, groups: look.groups, cost: look.cost, left: route.left ?? "failures", view, done: look.done,
  };
  const key = `tip:${s.id}`;
  // A lesson that was over before this page was opened begins with its end: what came out, and what comes next.
  const [at, setAt] = useState(() => (seen.over ? Infinity : Number(sessionStorage.getItem(key) ?? 0)));
  const copy = !!s.runs[0]?.parent_run_id, now = at === Infinity || copy ? tips.length : next(tips, at, seen);
  useEffect(() => { if (now !== at && at !== Infinity) setAt(now); sessionStorage.setItem(key, String(now)); }, [now, at, key]);
  const place = tips[now]?.at(seen) ?? "free"; // after the guide, everything is offered
  useEffect(() => { if (place !== look.place) setLook({ place }); }, [place, look.place, setLook]);
  // Two endings need more than the log: the notes of the bot, and the verdicts of the gate.
  // The tips can be over before the run is: somebody pressed "Next tip" to the end, or a question is still open.
  const waits = seen.asks.some((a) => a.state === "open"), busy = lesson?.view !== "improve" && (waits || (!!whole && !whole.over) || s.runs.some((r) => r.state === "ready" || r.state === "running" || (r.state === "parked" && lesson?.view !== "bot")));
  const over = tips.length > 0 && now >= tips.length && !busy && !copy, bot = runs[0]?.run.agent ?? "";
  const notes = useLoad(over && lesson?.n === 15 ? `notes/${s.id}` : null, snap.events.length, () => api.bot(s.id, bot)).data, improve = useLoad(over && lesson?.n === 16 ? "improve" : null, look.done.join(), api.improve).data;
  const end = endOf(lesson?.n ?? 0, seen, { notes: notes?.files.map((f) => f.text).join("\n") ?? null, improve: improve && { ...improve, candidates: improve.candidates.filter((c) => c.report && givenHere(c.report, s)) } });
  useEffect(() => { if (over && end.say && !(lesson!.n === 16 && end.ok === null)) sessionStorage.setItem(`end:${lesson!.n}.${variant}`, JSON.stringify(end)); }, [over, end.say, end.ok]);
  if (!lesson || !tips.length) return null;
  const order = orderOf(lesson.n, lesson.variants.length), here = order.indexOf(variant), then = order[here + 1];
  const off = (v: number | undefined) => v !== undefined && lesson.variants[v]!.guards_off.length > 0;
  const also = offHere(s.guards, lesson.variants[variant]?.guards_off ?? []);
  // Not every way that goes wrong has a protection off: a setting can do it too. So the ending decides.
  const good = off(variant) || end.ok === false ? order.slice(0, here).findLast((v) => !off(v) && (kept(lesson.n, v)?.ok ?? null) !== false) : undefined;
  if (now >= tips.length && (busy || copy)) return (
    <section className="coach" aria-label="Guide">
      <p aria-live="polite"><span className="now">Now</span> {copy ? `This is a copy of your run, from step ${s.runs[0]!.forked_at_step}${takenOut(s) ? ` without “${takenOut(s)}”` : ""}. ` : ""}{waits ? "It still waits for your answer. Answer it first." : busy ? (s.runs.some((r) => r.pause_mode !== "play" && !isOver(r)) ? "The run is not over. Press Play to see how it ends." : whole ? "The job is not over. Wait for its end." : "The run is not over. Wait for its end.") : endOf(lesson.n, seen, { notes: null, improve: null }).say}</p>
      <span className="grow" />{waits && view !== "trace" && <button className="btn pri" onClick={() => go({ view: "trace" })}>Go to the question</button>}{copy && !route.cmp && <button className="btn line" onClick={() => go({ view: "trace", cmp: s.runs[0]!.parent_run_id!, step: undefined })}>Compare with the first run</button>}
    </section>
  );
  if (now >= tips.length) {
    // The other way was played in a session of its own. What is said of it is what its end card said then.
    const before = good !== undefined ? kept(lesson.n, good) : null, two: [number, End][] = before && end.say ? [[good!, before], [variant, end]] : [];
    const way = wayOn(lesson.n, isShort()), following = way.short ? catalog?.lessons.find((l) => l.n === way.next) : catalog?.lessons[catalog.lessons.findIndex((l) => l.id === lesson.id) + 1];
    return (
      <section className="coach end" aria-label="Guide">
        <div className="grow">{RULES[lesson.n] && <p className="rule"><small>Remember</small> {RULES[lesson.n]}</p>}
        {two.length > 0 ? <div className="endings">{two.map(([v, e]) => <p key={v}><span className={e.ok === false ? "ic bad" : "ic"}><Icon name={e.ok === false ? "x" : e.ok ? "done" : "look"} /></span><span><b>{wayOf(lesson.n, v, lesson.variants[v]!.name)}.</b> {e.say}</span></p>)}</div>
          : <p className="grow"><b>{then === undefined ? (way.short && way.next === null ? "That was the short way." : `That was lesson ${lesson.n}.`) : here === 0 && end.ok && !also.length ? "You saw it work." : `${wayOf(lesson.n, variant, lesson.variants[variant]!.name)}.`}</b> {end.say}{also.length > 0 ? ` ${also.length > 1 ? "These protections were" : "This protection was"} off: ${list(also.map((g) => GUARD[g] ?? words(g)))}.` : then !== undefined && end.ok && off(then) && " Now see it without the protection."}</p>}</div>
        <button className="link" onClick={() => setAt(0)}>The tips again</button>
        {then !== undefined ? <button className="btn pri" data-tip="next" onClick={() => void startLesson(lesson.id, then)}>{!off(variant) && off(then) ? "Run it without the protection" : `Next: ${lower(wayOf(lesson.n, then, lesson.variants[then]!.name))}`}</button>
          : following && <button className="btn pri" data-tip="next" onClick={() => void startLesson(following.id)}>{way.short ? "Next on the short way" : "Next lesson"}: {following.title}</button>}
        {then === undefined && way.short && !following && <button className="btn pri" data-tip="next" onClick={() => visit("lessons")}>See all lessons</button>}
      </section>
    );
  }
  return (
    <section className="coach" aria-label="Guide">
      {place && <style>{place.split(" ").map((p) => `[data-tip~="${p}"]`).join(",") + "{outline:var(--ring-w,2px) solid var(--accent);outline-offset:var(--ring,2px);--spot:1}"}</style>}
      <p aria-live="polite"><span className="now">Now</span> {tips[now]!.say(seen)}</p>
      <span className="grow" /><span className="of" aria-label={`Tip ${now + 1} of ${tips.length}`}>{now + 1} of {tips.length}</span><button className="link" onClick={() => setAt(now + 1)}>Next tip</button>
    </section>
  );
}
const kept = (lesson: number, variant: number) => JSON.parse(sessionStorage.getItem(`end:${lesson}.${variant}`) ?? "null") as End | null;
const lower = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);
