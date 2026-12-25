import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { api } from "./api/client.ts";
import { EMPTY, LiveSession } from "./api/live.ts";
import { isOver } from "./lib/derive.ts";
import { useLoad, useMedia, useRoute, useStored } from "./lib/hooks.ts";
import { BotView } from "./view/BotView.tsx";
import { Compare } from "./view/Compare.tsx";
import { Controls } from "./view/Controls.tsx";
import { ImproveView } from "./view/ImproveView.tsx";
import { Keys, useKeys } from "./view/Keys.tsx";
import { LabContext, type Lab } from "./view/context.ts";
import { Page } from "./view/Page.tsx";
import { StartDialog, type Pending } from "./view/StartDialog.tsx";
import { LessonList } from "./view/LessonList.tsx";
import { Trace } from "./view/Trace.tsx";
import { TopBar } from "./view/TopBar.tsx";
import { WorldSide } from "./view/WorldSide.tsx";
import { Divider, Empty, Failed } from "./view/bits.tsx";

const NO_SESSION = { subscribe: () => () => {}, get: () => EMPTY };

export function App() {
  const [route, go] = useRoute();
  const lessons = useLoad("lab", 0, api.lab);
  const [live, setLive] = useState<LiveSession | null>(null);
  const [atRaw, setAt] = useState<number | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [side, setSide] = useStored("side", "world");
  const [width, setWidth] = useStored("left", "420");
  const narrow = useMedia("(max-width: 1279px)");
  const keysOpen = useState(false);
  const [pending, setPending] = useState<Pending | null>(null);
  const [pageWidth, setPageWidth] = useStored("page-width", "560");

  useEffect(() => {
    setAt(null);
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
  const begin: Lab["startLesson"] = (id, variant = 0, guards) =>
    act("Starting the lesson", async () => {
      const made = await api.start(id, variant, guards);
      const view = list.find((l) => l.id === id)?.view ?? "run";
      go({ s: made.session_id, view, run: made.run_ids[0], step: undefined, cmp: undefined, v: String(variant), doc: undefined, page: undefined, q: undefined });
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
  const at = atRaw !== null && atRaw < (snap.events.at(-1)?.seq ?? 0) ? atRaw : null;
  const atSim = useMemo(() => (at === null ? null : (snap.events.findLast((e) => e.seq <= at)?.at_sim ?? null)), [at, snap.events]);
  const lab: Lab = {
    snap, route, go, catalog: lessons.data, lesson, at, atSim, setAt, act, startLesson, stopSessions,
    playAll: (action) => void act(action === "play" ? "Play" : "Pause", () => Promise.all(runs.filter((r) => !isOver(r)).map((r) => api.control(r.id, action)))),
    run: runId ? (snap.runs[runId] ?? null) : null,
    openStep: (run, step, tab, session) => { go({ ...(session ? { s: session } : {}), run, step: String(step), cmp: undefined, view: "run", ...(tab ? { tab } : {}) }); setSide("trace"); },
  };
  useEffect(() => { if (route.doc) setSide("world"); }, [route.doc]); // on a narrow window, show the page that was asked for
  useKeys(lab, () => keysOpen[1]((v) => !v));

  const main = useRef<HTMLDivElement>(null);
  const view = route.view ?? "run";
  let body;
  if (!route.s) body = <LessonList lessons={lessons} />;
  else if (snap.error?.gone) body = <Empty title="This session is not in the lab any more." action={<button onClick={() => go({ s: undefined, run: undefined, step: undefined })}>Choose a lesson</button>}>The lab's data may have been cleared.</Empty>;
  else if (!snap.session) body = snap.error ? <Failed what="The session" error={snap.error.message} retry={() => void live?.refresh()} /> : <Empty title="Reading the session…" busy />;
  else {
    const right = view === "bot" ? <BotView /> : view === "improve" ? <ImproveView /> : route.cmp ? <Compare /> : <Trace />;
    body = (
      <>
        <Controls />
        {narrow && (
          <div className="sides" role="tablist" aria-label="Side">
            {[["world", route.doc ? "Lesson page" : "Agent and world"], ["trace", view === "bot" ? "Bot" : view === "improve" ? "Improve" : "Trace"]].map(([id, name]) => (
              <button key={id} role="tab" aria-selected={side === id} onClick={() => setSide(id!)}>{name}</button>
            ))}
          </div>
        )}
        <main ref={main} className={narrow ? "one" : "two"} style={{ "--left": `${route.doc ? pageWidth : width}px` } as React.CSSProperties}>
          {(!narrow || side === "world") && (route.doc ? <Page /> : <WorldSide />)}
          {!narrow && <Divider value={Number(route.doc ? pageWidth : width)} min={340} max={760} onChange={(v) => (route.doc ? setPageWidth : setWidth)(String(v))} />}
          {(!narrow || side === "trace") && <section className="right" aria-label={view === "run" ? "Trace" : view}>{right}</section>}
        </main>
      </>
    );
  }
  return (
    <LabContext value={lab}>
      <div className="app">
        <TopBar lessons={list} openKeys={() => keysOpen[1](true)} />
        {snap.link === "lost" && !snap.error?.gone && <div className="strip warn" role="status">The line to the lab is down. Trying again every second. The agent does not need this page to go on.</div>}
        {snap.session?.stopped && <div className="strip bad" role="status">The kill switch is on: no run, no wake-up and no effect, in any session. Press Allow everything again to go on.</div>}
        {notice && <div className="strip bad" role="alert"><span>{notice}</span><button className="quiet" onClick={() => setNotice(null)}>Close</button></div>}
        {body}
        {pending && <StartDialog pending={pending} lessons={list} close={() => setPending(null)} />}
        {keysOpen[0] && <Keys close={() => keysOpen[1](false)} />}
      </div>
    </LabContext>
  );
}
