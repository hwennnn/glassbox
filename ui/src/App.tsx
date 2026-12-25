import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { api } from "./api/client.ts";
import { EMPTY, LiveSession } from "./api/live.ts";
import type { RunDetail } from "./api/types.ts";
import { isOver } from "./lib/derive.ts";
import { orderOf } from "./lib/guides.ts";
import { useLoad, useMedia, useRoute, useStored } from "./lib/hooks.ts";
import { buildLine, star, type Told } from "./lib/story.ts";
import { callOf } from "./lib/words.ts";
import { Agent } from "./view/Agent.tsx";
import { Coach } from "./view/Coach.tsx";
import { Compare } from "./view/Compare.tsx";
import { Events } from "./view/Events.tsx";
import { ImproveView } from "./view/ImproveView.tsx";
import { Keys, useKeys } from "./view/Keys.tsx";
import { LabContext, type Lab, type Look } from "./view/context.ts";
import { Lessons } from "./view/Lessons.tsx";
import { Line } from "./view/Line.tsx";
import { Page } from "./view/Page.tsx";
import { StartDialog, type Pending } from "./view/StartDialog.tsx";
import { Step } from "./view/Step.tsx";
import { TopBar } from "./view/TopBar.tsx";
import { Empty, Failed, Sheet } from "./view/bits.tsx";

const NO_SESSION = { subscribe: () => () => {}, get: () => EMPTY };
const CLOSED: Look = { groups: [], cost: false, diff: false, done: [] };
const NO_ROWS: Lab["rows"] = [];

// A copy of a run begins with steps of the run it came from. Their events are in another log, so what
// they did is read from the steps themselves.
function useTold(run: RunDetail | null): Told {
  const old = run?.steps.filter((s) => s.inherited_from).map((s) => s.step) ?? [];
  const id = run?.run.id ?? null;
  const q = useLoad(old.length ? `told/${id}` : null, old.length, async () => new Map((await Promise.all(old.map((n) => api.step(id!, n)))).map((d) => [`${id}/${d.step}`, d.ops.map(callOf)])));
  return useMemo(() => q.data ?? new Map(), [q.data]);
}

export function App() {
  const [route, go] = useRoute();
  const lessons = useLoad("lab", 0, api.lab);
  const [live, setLive] = useState<LiveSession | null>(null);
  const [atSim, setAt] = useState<number | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [look, changeLook] = useState<Look>(CLOSED);
  const [side, setSide] = useState<"agent" | "line">("agent");
  const narrow = useMedia("(max-width: 1019px)");
  const [keys, setKeys] = useState(false);
  const [pending, setPending] = useState<Pending | null>(null);
  const [met, setMet] = useStored("met", "");

  useEffect(() => {
    setAt(null);
    changeLook(CLOSED);
    if (!route.s) return setLive(null);
    const next = new LiveSession(route.s);
    setLive(next);
    next.open();
    return () => next.close();
  }, [route.s]);
  const source = live && live.id === route.s ? live : NO_SESSION;
  const snap = useSyncExternalStore(source.subscribe, source.get);

  const act = useCallback(async (say: string, work: () => Promise<unknown>) => {
    setNotice(null);
    try {
      await work();
      void live?.refresh();
      return true;
    } catch (err) {
      setNotice(`${say} did not work. ${(err as Error).message}`);
      return false;
    }
  }, [live]);

  const list = lessons.data?.lessons ?? [];
  const lesson = list.find((l) => l.id === snap.session?.lesson) ?? null;
  const begin: Lab["startLesson"] = (id, asked, guards) =>
    act("Starting the lesson", async () => {
      const l = list.find((x) => x.id === id), variant = asked ?? (l ? orderOf(l.n, l.variants.length)[0] : 0)!;
      const made = await api.start(id, variant, guards);
      go({ s: made.session_id, run: made.run_ids[0], step: undefined, part: undefined, left: undefined, sheet: undefined, cmp: undefined, v: String(variant), doc: undefined, page: undefined, q: undefined });
    });
  // Cancel is only a request: a worker settles what is under way first. So wait until it is over.
  const stopSessions: Lab["stopSessions"] = async (rows) => {
    const ids = new Set(rows.map((r) => r.id));
    for (const r of rows) for (const run of (await api.session(r.id)).runs) if (!isOver(run)) await api.control(run.id, "cancel");
    for (let i = 0; i < 40; i++) {
      if (!(await api.sessions()).some((s) => ids.has(s.id) && s.moving > 0)) return;
      await new Promise((ok) => setTimeout(ok, 250));
    }
    throw new Error("One of them is still settling its last action. Try again in a moment.");
  };
  const startLesson: Lab["startLesson"] = async (id, variant, guards) => {
    const others = await api.sessions().then((all) => all.filter((s) => s.moving > 0), () => []);
    if (!others.length) return begin(id, variant, guards);
    setPending({ others, start: () => void begin(id, variant, guards), stopFirst: () => void act("Stopping the other lesson", () => stopSessions(others)).then((ok) => ok && begin(id, variant, guards)) });
    return false;
  };

  const runs = snap.session?.runs ?? [];
  const runId = runs.some((r) => r.id === route.run) ? route.run! : runs[0]?.id;
  const run = runId ? (snap.runs[runId] ?? null) : null;
  const told = useTold(run);
  const guards = snap.session?.guards;
  const rows = useMemo(() => (run && guards ? buildLine(run, snap.events, guards, told) : NO_ROWS), [run, snap.events, guards, told]);
  const lab: Lab = {
    snap, route, go, catalog: lessons.data, lesson, variant: Number(route.v ?? 0), run, rows, told, look, atSim, setAt, act, startLesson, stopSessions,
    setLook: (patch) => changeLook((old) => ({ ...old, ...patch })),
    playAll: (action) => void act(action === "play" ? "Play" : "Pause", () => Promise.all(runs.filter((r) => !isOver(r)).map((r) => api.control(r.id, action)))),
    openStep: (id, step, part) => { go({ run: id, step: String(step), part: part ?? "saw", cmp: undefined }); setSide("line"); },
  };
  useKeys(lab, () => setKeys((v) => !v));
  // The very first time, open the most interesting step by itself: nobody knows yet that steps can be opened.
  const resting = run && (run.run.state === "needs_you" || isOver(run.run)) ? star(run.steps) : null;
  useEffect(() => { if (resting && !met && run) { setMet("yes"); if (!route.step && !narrow) lab.openStep(run.run.id, resting); } }, [resting]);

  let body;
  if (!route.s) body = <Lessons lessons={lessons} />;
  else if (snap.error?.gone) body = <Empty title="This run is not in the lab any more." action={<button className="btn pri" onClick={() => go({ s: undefined, run: undefined, step: undefined })}>Choose a lesson</button>}>The lab's data may have been cleared.</Empty>;
  else if (!snap.session) body = snap.error ? <Failed what="The run" error={snap.error.message} retry={() => void live?.refresh()} /> : <Empty title="Reading the run…" busy />;
  else if (lesson?.view === "improve" && !route.step) body = <><Coach key={route.s} /><main className="main one"><ImproveView /></main></>;
  else {
    const step = route.step && run ? Number(route.step) : null;
    const wide = step === null && !route.cmp;
    body = (
      <>
        <Coach key={route.s} />
        {narrow && <div className="sides" role="tablist" aria-label="Side">{([["agent", "The agent"], ["line", "What it did"]] as const).map(([id, name]) => <button key={id} role="tab" aria-selected={side === id} onClick={() => setSide(id)}>{name}</button>)}</div>}
        <main className={narrow ? "main one" : "main"}>
          {(!narrow || side === "agent") && <Agent />}
          {(!narrow || side === "line") && (
            <section className="panel" aria-label="What it did">
              <div className={wide ? "right wide" : "right"}>
                {!(narrow && !wide) && <Line wide={wide} />}
                {route.cmp ? <div className="d"><Compare /></div> : step !== null && <Step key={`${run!.run.id}/${step}`} runId={run!.run.id} step={step} />}
              </div>
            </section>
          )}
        </main>
      </>
    );
  }
  return (
    <LabContext value={lab}>
      <div className={route.s ? "app" : "app front"}>
        <TopBar openKeys={() => setKeys(true)} />
        {route.s && snap.link === "lost" && !snap.error?.gone && <div className="strip" role="status">The line to the lab is down. Trying again every second. The agent goes on without this page.</div>}
        {snap.session?.stopped && <div className="strip" role="status">Everything is stopped: no run, no timer, in any lesson.</div>}
        {notice && <div className="strip bad" role="alert"><span>{notice}</span><button className="btn" onClick={() => setNotice(null)}>Close</button></div>}
        {body}
        {route.doc && <Page />}
        {route.sheet === "events" && route.s && <Sheet title="Every event" close={() => go({ sheet: undefined })}><Events /></Sheet>}
        {pending && <StartDialog pending={pending} lessons={list} close={() => setPending(null)} />}
        {keys && <Keys close={() => setKeys(false)} />}
      </div>
    </LabContext>
  );
}
