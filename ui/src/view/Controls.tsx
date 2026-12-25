import { useState } from "react";
import { api } from "../api/client.ts";
import type { ControlAction, Session } from "../api/types.ts";
import { cost, dayTime, words } from "../lib/format.ts";
import { isOver, runWord } from "../lib/derive.ts";
import { Menu } from "./bits.tsx";
import { useLab } from "./context.ts";

// One line under the buttons says what the button under the pointer or the focus will do.
export function Controls() {
  const { snap, run, act, playAll } = useLab();
  const [say, setSay] = useState<string | null>(null);
  const s = snap.session!;
  const r = run?.run;
  const off = !r || isOver(r) || s.stopped;
  const left = s.runs.filter((x) => !isOver(x));
  const playing = left.some((x) => x.pause_mode === "play") && !s.stopped;
  const which = left.length > 1 ? ` All ${left.length} runs.` : "";
  const ctl = (label: string, action: ControlAction) => () => r && void act(label, () => api.control(r.id, action));
  const read = (e: { target: EventTarget }) => setSay((e.target as HTMLElement).closest<HTMLElement>("[data-say]")?.dataset.say ?? null);
  // A frozen worker may belong to a run that another worker has finished since. It can still be thawed.
  const frozen = s.workers.findLast((w) => w.state === "frozen");
  const guardsOff = Object.values(s.guards).filter((v) => !v).length;
  return (
    <div className="controls" role="toolbar" aria-label="Controls" onMouseOver={read} onMouseLeave={() => setSay(null)} onFocus={read} onBlur={() => setSay(null)}>
      <div className="row">
        {playing
          ? <button className="main" data-say={`Pause: the agent stops at the next phase. Nothing is lost.${which}`} onClick={() => playAll("pause")}>Pause</button>
          : <button className="main" disabled={!left.length || s.stopped} data-say={`Play: the agent goes on by itself until it sleeps, needs you, or is done.${which}`} onClick={() => playAll("play")}>Play</button>}
        <button disabled={off} data-say="Next step: one model call and the actions it asks for, then pause." onClick={ctl("Next step", "step")}>Next step</button>
        <button disabled={off} data-say="Next phase: one part of a step, for example only the policy check, then pause." onClick={ctl("Next phase", "phase")}>Next phase</button>
        <i className="sep" />
        <button disabled={off} data-say="Kill the worker: a real SIGKILL to the process. Another worker takes over when the lease runs out." onClick={ctl("Kill the worker", "kill_worker")}>Kill the worker</button>
        {frozen
          ? <button className="marked" disabled={s.stopped} data-say="Thaw the worker: it moves again from where it stopped, and still thinks the run is its own." onClick={() => void act("Thaw the worker", () => api.control(frozen.run_id, "thaw_worker"))}>Thaw it</button>
          : <button disabled={off} data-say="Freeze the worker: a real SIGSTOP. It does not move and does not die, so nobody is told. Its lease runs out with the clock." onClick={ctl("Freeze the worker", "freeze_worker")}>Freeze it</button>}
        <button disabled={off} data-say="Cancel the run: nothing new starts, and what is under way is settled first." onClick={ctl("Cancel the run", "cancel")}>Cancel</button>
        <i className="sep" />
        <Clock />
        <Faults />
        <Guards key={s.id} session={s} off={guardsOff} />
        <span className="grow" />
        {s.stopped
          ? <button className="main" disabled={!r} data-say="Allow everything again: runs and timers go on from where they stood." onClick={ctl("Allow everything", "start_all")}>Allow everything again</button>
          : <button className="danger" disabled={!r} data-say="Stop everything: the kill switch, outside all runs and for every session. No run, no wake-up and no effect until you allow it again." onClick={ctl("Stop everything", "stop_all")}>Stop everything</button>}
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
    : r.state === "parked" ? `It waits${r.wait_reason ? ` for: ${r.wait_reason}` : ""}${r.wake_at ? `, wakes ${dayTime(r.wake_at)}` : ""}. No worker and no tokens are used.`
    : r.state === "ready" && !run.steps.length ? "Nothing has run yet. Press Play or Next step."
    : isOver(r) && r.state !== "failed" ? `It cost ${cost(r.budget_used)}, in made-up prices.`
    : r.state === "failed" ? (r.wait_reason ?? "")
    : r.pause_mode !== "play" && r.state === "running" ? "Paused." : "";
  return <><b>{runWord(r)}</b>{run.steps.length > 0 && `, step ${run.steps.at(-1)!.step}`}. {next}{r.lease_owner && ` Worker ${r.lease_owner}, lease generation ${r.lease_gen}.`}{snap.session!.faults.some((f) => f.times_left) && ` ${snap.session!.faults.filter((f) => f.times_left).length} fault armed.`}</>;
}

function Clock() {
  const { snap, act } = useLab();
  const id = snap.session!.id;
  const go = (say: string, by: { seconds: number } | { to: "next_wake" }, close: () => void) => () => { close(); void act(say, () => api.advance(id, by)); };
  return (
    <Menu label="Clock" title="Move the simulated clock. Leases, cache entries, bank keys and timers all read it.">
      {(close) => (
        <div className="list">
          <p className="note">One clock for all lessons. What is unfinished in another one moves too.</p>
          <button onClick={go("Moving the clock", { to: "next_wake" }, close)}><b>To the next wake-up</b><span>Jump to the next timer, so the agent wakes now.</span></button>
          <button onClick={go("Moving the clock", { seconds: 360 }, close)}><b>6 minutes</b><span>Longer than a lease and a 5-minute cache entry.</span></button>
          <button onClick={go("Moving the clock", { seconds: 3600 }, close)}><b>1 hour</b><span>Timers inside the hour go off.</span></button>
          <button onClick={go("Moving the clock", { seconds: 90000 }, close)}><b>25 hours</b><span>The bank forgets its idempotency keys after 24.</span></button>
          <button onClick={go("Moving the clock", { seconds: 259200 }, close)}><b>3 days</b><span>Mail arrives, nightly timers go off.</span></button>
        </div>
      )}
    </Menu>
  );
}

function Faults() {
  const { snap, act, catalog } = useLab();
  const s = snap.session!;
  const armed = s.faults.filter((f) => f.times_left > 0);
  const arm = (point: string, close: () => void) => () => { close(); void act("Arming the fault", () => api.fault(s.id, point, {}, 1)); };
  return (
    <Menu label={armed.length ? `Faults: ${armed.length} armed` : "Faults"} mark={armed.length > 0} title="Arm one failure. It strikes once, the next time the run passes that point.">
      {(close) => (
        <div className="list wide">
          {armed.length > 0 && <p className="note">Armed now: {armed.map((f) => `${words(f.point)}${f.match && Object.keys(f.match).length ? ` for ${Object.values(f.match).join(", ")}` : ""}, ${f.times_left} left`).join("; ")}</p>}
          {(catalog?.faults ?? []).map(([p, d]) => <button key={p} onClick={arm(p, close)}><b>{words(p)}</b><span>{d}</span></button>)}
        </div>
      )}
    </Menu>
  );
}

function Guards({ session, off }: { session: Session; off: number }) {
  const { startLesson, lesson, catalog, route } = useLab();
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
              <label key={g} className="check"><input type="checkbox" checked={draft[g]} onChange={(e) => setDraft({ ...draft, [g]: e.target.checked })} /><span><b>{words(g)}</b>{mine.has(g) && <em> this lesson</em>}{changed.includes(g) && <em className="warnt"> changed</em>}<small>{catalog?.guards[g]}</small></span></label>
            ))}
          </fieldset>
          <button className="main" disabled={!changed.length} onClick={() => { close(); void startLesson(session.lesson, Number(route.v ?? 0), draft); }}>Start again with these guards</button>
        </div>
      )}
    </Menu>
  );
}
