import { useState } from "react";
import { api } from "../api/client.ts";
import type { ControlAction } from "../api/types.ts";
import { isOver } from "../lib/derive.ts";
import { day, hour } from "../lib/format.ts";
import { orderOf, wayOf } from "../lib/guides.ts";
import { Choice, Menu } from "./bits.tsx";
import { doing } from "./Agent.tsx";
import { useLab, type View } from "./context.ts";

const TITLE: Record<View, string> = { lessons: "Lessons", trace: "Trace", explore: "Explore", shop: "Shop", bot: "Bot", improve: "Improve", guide: "Guide" };
export function TopBar({ openKeys }: { openKeys: () => void }) {
  const { snap, route, view, atSim, setAt } = useLab();
  const s = route.s && !["lessons", "guide", "explore"].includes(view) ? snap.session : null;
  return (
    <header className="top">
      {s ? <Picker /> : <><b>{TITLE[view]}</b>{view === "explore" && <span className="soft">every step of every run on this computer</span>}</>}
      {s && <Doing />}
      <span className="grow" />
      {s && <Drive />}
      {s && (atSim === null ? <time className="clock">{day(s.clock.now)}, {hour(s.clock.now)}</time> : <button className="btn warn" onClick={() => setAt(null)}>Back to now</button>)}
      <More openKeys={openKeys} />
    </header>
  );
}
// The word beside the lesson: what is it doing, for somebody who looks up from other work.
function Doing() {
  const { snap, rows, lesson, run } = useLab();
  const own = lesson?.view === "bot" ? snap.runs[snap.session!.runs[0]?.id ?? ""] : run;
  if (!own) return null;
  const many = snap.session!.runs.length > 8, over = snap.session!.runs.filter(isOver).length;
  const [word, tone] = many ? [`${over} of ${snap.session!.runs.length} jobs done`, ""] : own.run.state === "done" && rows.some((r) => /^Finished, but/.test(r.text)) ? ["Done, not all right", "warn"] : doing(own.run, lesson?.view === "bot", rows.some((r) => r.text === "Out of money"));
  return <span className={`pill ${tone}`} role="status">{word}</span>;
}
function Picker() {
  const { lesson, variant, catalog, startLesson } = useLab();
  return (
    <Menu className="lesson" name="Lesson" label={lesson ? <><b>Lesson {lesson.n}</b> {lesson.title} ▾</> : <>Choose a lesson ▾</>}>
      {(close) => (
        <div className="picker">
          {lesson && lesson.variants.length > 1 && <><h3>Ways to run it</h3>{orderOf(lesson.n, lesson.variants.length).map((i) => <button key={i} className="pick" aria-current={i === variant ? "true" : undefined} onClick={() => { close(); void startLesson(lesson.id, i); }}>{wayOf(lesson.n, i, lesson.variants[i]!.name)}</button>)}<h3>Lessons</h3></>}
          {catalog?.lessons.map((l) => <button key={l.id} className="pick" aria-current={l.id === lesson?.id ? "true" : undefined} onClick={() => { close(); void startLesson(l.id); }}><i>{l.n}</i>{l.title}</button>)}
        </div>
      )}
    </Menu>
  );
}
// Three buttons drive the agent. Only one of them is the main one, and only while there is something to start.
function Drive() {
  const { snap, run, act, playAll, startLesson, lesson, variant } = useLab();
  const s = snap.session!, r = run?.run;
  const left = s.runs.filter((x) => !isOver(x));
  const playing = left.some((x) => x.pause_mode === "play");
  if (s.stopped) return <button className="btn pri" onClick={() => r && void act("Allow everything", () => api.control(r.id, "start_all"))}>Allow everything again</button>;
  return (
    <>
      {!left.length ? lesson && <button className="btn line" onClick={() => void startLesson(lesson.id, variant)}>Start again</button>
        : playing ? <button className="btn line" onClick={() => playAll("pause")}><svg width="11" height="12" fill="currentColor" aria-hidden="true"><path d="M0 0h4v12H0zM7 0h4v12H7z" /></svg>Pause</button>
          : <button className="btn pri" data-tip="play" onClick={() => playAll("play")}><svg width="11" height="12" fill="currentColor" aria-hidden="true"><path d="M0 0l11 6-11 6z" /></svg>Play</button>}
      <button className="btn line" disabled={!r || isOver(r)} onClick={() => r && void act("One step", () => api.control(r.id, "step"))}>One step</button>
      <Break />
    </>
  );
}

type Open = null | "clock" | "service" | "guard";
const HOW = [["error_500", "It fails", "It answers with an error, and the caller cannot know if something was done."], ["slow", "It is slow", "It works, but takes six minutes. Long enough for the cache to run out."], ["rate_limited", "It says: too many calls", "It refuses politely, and does nothing."], ["says_ok_does_nothing", "It says OK and does nothing", "The agent cannot tell."]] as const;
const JUMPS: [string, string, { seconds: number } | { to: "next_wake" }][] = [["To the next wake-up", "The agent wakes now.", { to: "next_wake" }], ["6 minutes", "Longer than a worker’s lease, and than the cache.", { seconds: 360 }], ["1 hour", "Timers inside the hour go off.", { seconds: 3600 }], ["25 hours", "The bank forgets its keys after 24.", { seconds: 90000 }], ["3 days", "Mail comes in, and nightly work runs.", { seconds: 259200 }]];
function Break() {
  const { snap, run, act, catalog, lesson, variant, startLesson } = useLab();
  const [open, set] = useState<Open>(null);
  const s = snap.session!, r = run?.run, over = !r || isOver(r);
  const frozen = s.workers.findLast((w) => w.state === "frozen");
  const armed = s.faults.filter((f) => f.times_left > 0).length;
  const mine = new Set(lesson?.guards);
  const guards = Object.keys(s.guards).sort((a, b) => Number(mine.has(b)) - Number(mine.has(a)));
  return (
    <Menu label="Break something ▾" tip="break">
      {(shut) => {
        const close = () => { set(null); shut(); };
        const run_ = (say: string, work: () => Promise<unknown>) => () => { close(); void act(say, work); };
        const ctl = (say: string, a: ControlAction) => run_(say, () => api.control(r!.id, a));
        const back = <button className="link" onClick={() => set(null)}>← Back</button>;
        if (open === "clock") return <>{back}{JUMPS.map(([t, d, by]) => <Choice key={t} title={t} onClick={run_("Moving the clock", () => api.advance(s.id, by))}>{d}</Choice>)}<p className="soft">All lessons share this clock.</p></>;
        if (open === "service") return <>{back}{HOW.map(([p, t, d]) => <Choice key={p} title={t} onClick={run_("Breaking the service", () => api.fault(s.id, p, {}, 1))}>{d}</Choice>)}<p className="soft">It happens once, at the next call.</p></>;
        if (open === "guard") return <>{back}<p className="soft">The lesson starts again with this one changed.</p>{guards.map((g) => <Choice key={g} title={`${s.guards[g] ? "Switch off" : "Switch on"}: ${GUARD[g] ?? g.replaceAll("_", " ")}`} onClick={() => { close(); if (lesson) void startLesson(lesson.id, variant, { ...s.guards, [g]: !s.guards[g] }); }}>{catalog?.guards[g]}</Choice>)}</>;
        return (
          <>
            {frozen && <span data-tip="thaw"><Choice title="Wake the frozen worker" onClick={run_("Waking the worker", () => api.control(frozen.run_id, "thaw_worker"))}>It goes on from where it stopped, and thinks the job is still its own.</Choice></span>}
            <Choice title="Kill the worker" disabled={over} onClick={ctl("Killing the worker", "kill_worker")}>Its process dies at once. Another one takes over.</Choice>
            <Choice title="Freeze the worker" disabled={over} onClick={ctl("Freezing the worker", "freeze_worker")}>It stops moving, and nobody is told.</Choice>
            <Choice title="Lose the next reply" disabled={over} onClick={run_("Losing the reply", () => api.fault(s.id, "lost_reply", {}, 1))}>The other side does it, and we never hear.</Choice>
            <span data-tip="clock"><Choice title="Move the clock ▸" onClick={() => set("clock")}>Hours or days pass now.</Choice></span>
            <Choice title="Make a service fail ▸" disabled={over} onClick={() => set("service")}>The next call to the shop goes wrong.</Choice>
            <Choice title="Switch a protection off ▸" onClick={() => set("guard")}>See the damage that it prevents.</Choice>
            {armed > 0 && <p className="soft">{armed === 1 ? "One thing is" : `${armed} things are`} set to go wrong already.</p>}
          </>
        );
      }}
    </Menu>
  );
}
const GUARD: Record<string, string> = { journal: "writing down before acting", idempotency_keys: "the same key for each try", reconcile: "looking before trying again", lease_fencing: "refusing a late worker", pinned_facts: "exact facts copied by code", stable_prefix: "a prompt that starts the same", spill: "long answers kept on disk", approval_binding: "a yes to exactly this", permission_gate: "rules before every call", provenance: "asking who said it", evaluator: "checking the shop, not the words", stuck_detection: "noticing circles", circuit_breaker: "leaving a dead service alone", budget_reserve: "setting money aside first", receipts: "knowing what the model was told", memory_putback: "putting lost notes back", release_gate: "proof before a change ships" };

function More({ openKeys }: { openKeys: () => void }) {
  const { snap, run, act, go, lesson, route } = useLab();
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  const [checked, setChecked] = useState<string | null>(null);
  const s = route.s ? snap.session : null, r = s ? run?.run : undefined;
  const flip = () => { const next = theme === "dark" ? "light" : "dark"; document.documentElement.dataset.theme = next; localStorage.setItem("theme", next); setTheme(next); };
  return (
    <Menu label="•••" name="More" className="btn" right>
      {(close) => (
        <>
          {lesson && s && <Choice title="Read the lesson page" onClick={() => { close(); go({ doc: lesson.page, page: undefined, q: undefined }); }} />}
          {r && s && <>
            <Choice title="Every event" onClick={() => { close(); go({ sheet: "events" }); }}>The raw log, as it was written.</Choice>
            <Choice title="Go one part of a step" disabled={isOver(r)} onClick={() => { close(); void act("One part", () => api.control(r.id, "phase")); }}>Smaller than One step.</Choice>
            <Choice title="Copy this run" onClick={() => { close(); void act("The copy", async () => { const made = await api.volumeDo(r.id, "clone"); go({ s: made.session_id, run: made.run_id, cmp: r.id, step: undefined }); }); }}>A second run goes on from here, in a shop of its own.</Choice>
            <Choice title="Check it against the log" onClick={() => void act("The check", async () => { const c = await api.replay(r.id); setChecked(c.ok ? `The same again: ${c.checkpoints.same} of ${c.checkpoints.of} saved steps, and ${c.prompts.same} of ${c.prompts.of} prompts.` : `Not the same: ${c.differences[0]}`); })}>{checked ?? "Builds every step again from the log, and compares."}</Choice>
            <Choice title="Stop this run" disabled={isOver(r)} onClick={() => { close(); void act("Stopping the run", () => api.control(r.id, "cancel")); }}>What is under way is finished first.</Choice>
            {!s.stopped && <Choice title={<span className="bad">Stop everything</span>} onClick={() => { close(); void act("Stopping everything", () => api.control(r.id, "stop_all")); }}>All lessons, all timers, until you allow it again.</Choice>}
            <hr />
          </>}
          {!s && <Choice title="How a bot like Orca’s is built" onClick={() => { close(); go({ doc: "docs/ORCA-BOTS.md" }); }} />}
          {s && <Choice title="How it works" onClick={() => { close(); go({ doc: "docs/README.md" }); }} />}
          <Choice title={theme === "dark" ? "Light colours" : "Dark colours"} onClick={flip} />
          <Choice title="Keys" onClick={() => { close(); openKeys(); }} />
          {s && <p className="soft">{s.model.mode === "sim" ? "The model is simulated, and so are its prices." : `Live model: ${s.model.name}.`}{r && ` Version ${r.config_version}.`} Run {r?.id}.</p>}
        </>
      )}
    </Menu>
  );
}
