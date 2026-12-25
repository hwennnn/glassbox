import { useState } from "react";
import { api } from "../api/client.ts";
import type { ControlAction, Session } from "../api/types.ts";
import { dayTime, words } from "../lib/format.ts";
import { runWord } from "../lib/derive.ts";
import { Menu } from "./bits.tsx";
import { useLab } from "./context.ts";

const FAULTS: [string, string][] = [
  ["before_intent", "The worker dies before it writes down what it wants to do. Nothing was sent."],
  ["after_intent", "The worker dies after the intent is saved, before the call is sent."],
  ["service_committed_no_reply", "The service does the work; the worker dies before the answer arrives."],
  ["reply_not_saved", "The answer arrives; the worker dies before it is saved."],
  ["after_result", "The worker dies after the result is saved."],
  ["mid_compaction", "The worker dies while old turns are being summed up."],
  ["before_checkpoint", "The worker dies just before the step is saved."],
  ["after_claim_pause", "The worker freezes after it takes the run, and wakes up late."],
  ["slow", "The next call to a service takes very long."],
  ["error_500", "The next call to a service fails with a server error."],
  ["rate_limited", "The next call to a service is told to wait."],
  ["says_ok_does_nothing", "The service says OK and does nothing."],
  ["lost_reply", "The service does the work and the answer is lost."],
];

// One line under the buttons says what the button under the pointer or the focus will do.
export function Controls() {
  const { snap, run, act, lesson } = useLab();
  const [say, setSay] = useState<string | null>(null);
  const s = snap.session!;
  const r = run?.run;
  const over = r && ["done", "failed", "cancelled"].includes(r.state);
  const off = !r || !!over || s.stopped;
  const playing = r?.pause_mode === "play" && !off;
  const ctl = (label: string, action: ControlAction) => () => r && void act(label, () => api.control(r.id, action));
  const read = (e: { target: EventTarget }) => setSay((e.target as HTMLElement).closest<HTMLElement>("[data-say]")?.dataset.say ?? null);
  const guardsOff = Object.values(s.guards).filter((v) => !v).length;
  return (
    <div className="controls" role="toolbar" aria-label="Controls" onMouseOver={read} onMouseLeave={() => setSay(null)} onFocus={read} onBlur={() => setSay(null)}>
      <div className="row">
        {playing
          ? <button className="main" data-say="Pause: the agent stops at the next phase. Nothing is lost." onClick={ctl("Pause", "pause")}>Pause</button>
          : <button className="main" disabled={off} data-say="Play: the agent goes on by itself until it sleeps, needs you, or is done." onClick={ctl("Play", "play")}>Play</button>}
        <button disabled={off} data-say="Next step: one model call and the actions it asks for, then pause." onClick={ctl("Next step", "step")}>Next step</button>
        <button disabled={off} data-say="Next phase: one part of a step, for example only the policy check, then pause." onClick={ctl("Next phase", "phase")}>Next phase</button>
        <i className="sep" />
        <button disabled={off} data-say="Kill the worker: a real SIGKILL to the process. Another worker takes over when the lease runs out." onClick={ctl("Kill the worker", "kill_worker")}>Kill the worker</button>
        <button disabled={off} data-say="Freeze the worker: it stops moving but does not die. It may wake up later and think it still owns the run." onClick={ctl("Freeze the worker", "freeze_worker")}>Freeze it</button>
        <i className="sep" />
        <Clock />
        <Faults lessonFaults={lesson?.faults ?? []} />
        <Guards key={s.id} session={s} off={guardsOff} />
        <span className="grow" />
        <button className="danger" disabled={s.stopped} data-say="Stop everything: ends all runs, timers and workers of this session. This cannot be taken back." onClick={ctl("Stop everything", "stop_all")}>Stop everything</button>
      </div>
      <p className="say" aria-live="polite">{say ?? <Status />}</p>
    </div>
  );
}

function Status() {
  const { snap, run } = useLab();
  const r = run?.run;
  if (!r) return <>There is no run in this session yet.</>;
  const next = r.state === "needs_you" ? "It waits for your answer in the chat."
    : r.state === "parked" ? `${r.wait_reason ?? "It waits"}${r.wake_at ? `, wakes ${dayTime(r.wake_at)}` : ""}. No worker and no tokens are used.`
    : r.state === "ready" && r.step === 0 ? "Nothing has run yet. Press Play or Next step."
    : r.pause_mode !== "play" && r.state === "running" ? "Paused." : "";
  return <><b>{runWord(r)}</b>{r.step > 0 && `, step ${r.step}`}. {next}{r.lease_owner && ` Worker ${r.lease_owner}, lease generation ${r.lease_gen}.`}{snap.session!.faults.some((f) => f.times_left) && ` ${snap.session!.faults.filter((f) => f.times_left).length} fault armed.`}</>;
}

function Clock() {
  const { snap, act } = useLab();
  const id = snap.session!.id;
  const go = (say: string, by: { seconds: number } | { to: "next_wake" }, close: () => void) => () => { close(); void act(say, () => api.advance(id, by)); };
  return (
    <Menu label="Clock" title="Move the simulated clock. Leases, cache entries, bank keys and timers all read it.">
      {(close) => (
        <div className="list">
          <button onClick={go("Moving the clock", { to: "next_wake" }, close)}><b>To the next wake-up</b><span>Jump to the next timer, so the agent wakes now.</span></button>
          <button onClick={go("Moving the clock", { seconds: 360 }, close)}><b>6 minutes</b><span>Longer than a lease and a 5-minute cache entry.</span></button>
          <button onClick={go("Moving the clock", { seconds: 3600 }, close)}><b>1 hour</b><span>Timers inside the hour go off.</span></button>
          <button onClick={go("Moving the clock", { seconds: 90000 }, close)}><b>25 hours</b><span>The bank forgets its idempotency keys after 24.</span></button>
        </div>
      )}
    </Menu>
  );
}

function Faults({ lessonFaults }: { lessonFaults: { point: string; say: string; match?: unknown; times?: number }[] }) {
  const { snap, act } = useLab();
  const s = snap.session!;
  const rest = FAULTS.filter(([p]) => !lessonFaults.some((f) => f.point === p));
  const armed = s.faults.filter((f) => f.times_left > 0);
  const arm = (point: string, match: unknown, times: number, close: () => void) => () => { close(); void act("Arming the fault", () => api.fault(s.id, point, match, times)); };
  return (
    <Menu label={armed.length ? `Faults: ${armed.length} armed` : "Faults"} mark={armed.length > 0} title="Arm one failure. It strikes once, the next time the run passes that point.">
      {(close) => (
        <div className="list wide">
          {armed.length > 0 && <p className="note">Armed: {armed.map((f) => `${words(f.point)} (${f.times_left})`).join(", ")}</p>}
          {lessonFaults.length > 0 && <h4>For this lesson</h4>}
          {lessonFaults.map((f) => <button key={f.point + f.say} onClick={arm(f.point, f.match ?? null, f.times ?? 1, close)}><b>{words(f.point)}</b><span>{f.say}</span></button>)}
          <h4>Any time</h4>
          {rest.map(([p, d]) => <button key={p} onClick={arm(p, null, 1, close)}><b>{words(p)}</b><span>{d}</span></button>)}
        </div>
      )}
    </Menu>
  );
}

function Guards({ session, off }: { session: Session; off: number }) {
  const { startLesson, lesson } = useLab();
  const [draft, setDraft] = useState(session.guards);
  const changed = Object.keys(draft).filter((g) => draft[g] !== session.guards[g]);
  const mine = new Set(lesson?.guards ?? []);
  const names = Object.keys(draft).sort((a, b) => Number(mine.has(b)) - Number(mine.has(a)));
  return (
    <Menu label={off ? `Guards: ${off} off` : "Guards"} mark={off > 0} title="Switch a protection off and see the failure it prevents. The lesson starts again.">
      {(close) => (
        <div className="list wide">
          <p className="note">A guard is fixed for a whole session, so a change starts the lesson again.</p>
          <fieldset><legend className="sr">Guards</legend>
            {names.map((g) => (
              <label key={g} className="check"><input type="checkbox" checked={draft[g]} onChange={(e) => setDraft({ ...draft, [g]: e.target.checked })} /><span>{words(g)}</span>{mine.has(g) && <em>this lesson</em>}{changed.includes(g) && <em className="warnt">changed</em>}</label>
            ))}
          </fieldset>
          <button className="main" disabled={!changed.length} onClick={() => { close(); void startLesson(session.lesson, draft); }}>Start again with these guards</button>
        </div>
      )}
    </Menu>
  );
}
