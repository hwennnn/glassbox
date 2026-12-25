import { useEffect, useState } from "react";
import { isOver } from "../lib/derive.ts";
import { guideOf, next, orderOf, wayOf, type Seen } from "../lib/guides.ts";
import type { Part } from "../lib/story.ts";
import { Icon } from "./bits.tsx";
import { useLab } from "./context.ts";

// One line: do this now. It moves on by itself, and the place it speaks of gets a ring.
export function Coach() {
  const { snap, lesson, variant, catalog, route, look, run, startLesson } = useLab();
  const s = snap.session!, tips = lesson ? guideOf(lesson.n, variant) : [];
  const runs = s.runs.flatMap((r) => snap.runs[r.id] ?? []);
  const seen: Seen = {
    events: snap.events, runs, asks: runs.flatMap((r) => r.approvals), over: s.runs.length > 0 && s.runs.every(isOver),
    run: s.runs.findIndex((r) => r.id === run?.run.id), step: route.step ? Number(route.step) : null, part: (route.part ?? "saw") as Part, groups: look.groups, cost: look.cost, left: route.left ?? (lesson?.view === "improve" ? "failures" : "chat"), done: look.done,
  };
  const key = `tip:${s.id}`;
  const [at, setAt] = useState(() => Number(sessionStorage.getItem(key) ?? 0));
  const now = next(tips, at, seen);
  useEffect(() => { if (now !== at) setAt(now); sessionStorage.setItem(key, String(now)); }, [now, at, key]);
  if (!lesson || !tips.length) return null;
  const order = orderOf(lesson.n, lesson.variants.length), here = order.indexOf(variant), then = order[here + 1];
  const off = (v: number | undefined) => v !== undefined && lesson.variants[v]!.guards_off.length > 0;
  const good = off(variant) ? order.slice(0, here).findLast((v) => !off(v)) : undefined; // the same run with the protection on
  if (now >= tips.length) {
    const two = good !== undefined ? [good, variant] : [];
    const following = catalog?.lessons[catalog.lessons.findIndex((l) => l.id === lesson.id) + 1];
    return (
      <section className="coach end" aria-label="Guide">
        {two.length > 0 ? <div className="endings">{two.map((v, i) => <p key={v}><span className={i ? "ic bad" : "ic"}><Icon name={i ? "x" : "done"} /></span><span><b>{wayOf(lesson.n, v, lesson.variants[v]!.name)}.</b> {lesson.variants[v]!.expect}</span></p>)}</div>
          : <p className="grow">{then !== undefined ? <><b>You saw it work.</b> {lesson.variants[variant]!.expect}{off(then) && " Now see it fail."}</> : <><b>That was lesson {lesson.n}.</b> {lesson.variants[variant]!.expect}</>}</p>}
        {then !== undefined ? <button className="btn pri" data-tip="next" onClick={() => void startLesson(lesson.id, then)}>{!off(variant) && off(then) ? "Run it without the protection" : `Next: ${lower(wayOf(lesson.n, then, lesson.variants[then]!.name))}`}</button>
          : following && <button className="btn pri" data-tip="next" onClick={() => void startLesson(following.id)}>Next lesson: {following.title}</button>}
      </section>
    );
  }
  const place = tips[now]!.at(seen);
  return (
    <section className="coach" aria-label="Guide">
      {place && <style>{place.split(" ").map((p) => `[data-tip~="${p}"]`).join(",") + "{outline:2px solid var(--accent);outline-offset:2px}"}</style>}
      <span className="dots" role="img" aria-label={`Tip ${now + 1} of ${tips.length}`}>{tips.map((_, i) => <i key={i} className={i <= now ? "on" : ""} />)}</span>
      <p aria-live="polite"><span className="n">Now:</span> {tips[now]!.say}</p>
      <span className="grow" /><button className="n" onClick={() => setAt(now + 1)}>Next tip</button>
    </section>
  );
}
const lower = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);
