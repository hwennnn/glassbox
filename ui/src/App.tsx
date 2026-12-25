import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { api } from "./api/client.ts";
import { EMPTY, LiveSession } from "./api/live.ts";
import type { RunDetail } from "./api/types.ts";
import { isOver } from "./lib/derive.ts";
import { nextRun, wholeOf } from "./lib/whole.ts";
import { orderOf } from "./lib/guides.ts";
import { useLoad, useMedia, useRoute, useStored, useWidth } from "./lib/hooks.ts";
import { buildLine, star, type Told } from "./lib/story.ts";
import { callOf } from "./lib/words.ts";
import { useDetails } from "./lib/details.ts";
import { buildTrace } from "./lib/trace.ts";
import { wayPlayed } from "./lib/came.ts";
import { Agent } from "./view/Agent.tsx";
import { BotPage } from "./view/BotPage.tsx";
import { Cockpit } from "./view/Cockpit.tsx";
import { Coach } from "./view/Coach.tsx";
import { Compare } from "./view/Compare.tsx";
import { Events } from "./view/Events.tsx";
import { Explore } from "./view/Explore.tsx";
import { Fleet } from "./view/Fleet.tsx";
import { Monitor } from "./view/Monitor.tsx";
import { ImproveView } from "./view/ImproveView.tsx";
import { Keys, useKeys } from "./view/Keys.tsx";
import { LabContext, type Lab, type Look, type View } from "./view/context.ts";
import { Lessons } from "./view/Lessons.tsx";
import { Guide } from "./view/Guide.tsx";
import { Palette } from "./view/Palette.tsx";
import { Playground } from "./view/Playground.tsx";
import { ShopPage } from "./view/Shop.tsx";
import { Sidebar } from "./view/Sidebar.tsx";
import { Trace } from "./view/Trace.tsx";
import { Page } from "./view/Page.tsx";
import { StartDialog, type Pending } from "./view/StartDialog.tsx";
import { Step } from "./view/Step.tsx";
import { Stress, StressNote } from "./view/Stress.tsx";
import { TopBar } from "./view/TopBar.tsx";
import { Divider, Empty, Failed, Icon, Sheet } from "./view/bits.tsx";

const NO_SESSION = { subscribe: () => () => {}, get: () => EMPTY };
const CLOSED: Look = { groups: [], cost: false, diff: false, done: [], place: "" };
const NO_ROWS: Lab["rows"] = [], NO_ITEMS: Lab["items"] = [], NO_GUARDS = {};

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
  const [busy, setBusy] = useState<string | null>(null);
  const [look, changeLook] = useState<Look>(CLOSED);
  const [pane, setPane] = useState<"chat" | "run" | "step">("run");
  const narrow = useMedia("(max-width: 1019px)"), small = useMedia("(max-width: 1360px)");
  const [folded, setFolded] = useStored("side", ""), [chat, setChat] = useStored("chat", "open");
  const [chatWidth, setChatWidth] = useWidth("chat", 272, 220, 460), [stepWidth, setStepWidth] = useWidth("step", 452, 360, 860);
  const [finding, setFinding] = useState(false);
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

  // What did not work a while ago is no news. The line goes by itself.
  useEffect(() => { if (!notice) return; const t = setTimeout(() => setNotice(null), 12000); return () => clearTimeout(t); }, [notice]);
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
  const follows = useRef(""); // the run that the page chose by itself. Another one was chosen by you, and stays
  const begin: Lab["startLesson"] = (id, asked, guards) =>
    act("Starting the lesson", async () => {
      const l = list.find((x) => x.id === id), variant = asked ?? (l ? orderOf(l.n, l.variants.length)[0] : 0)!;
      const made = await api.start(id, variant, guards);
      follows.current = made.run_ids[0] ?? "";
      go({ s: made.session_id, run: made.run_ids[0], step: undefined, part: undefined, left: undefined, view: undefined, sheet: undefined, cmp: undefined, v: String(variant), doc: undefined, page: undefined, q: undefined });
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
    setPending({ others, start: () => void begin(id, variant, guards), stopFirst: () => { setBusy("Stopping the other lesson. What is under way is finished first."); void act("Stopping the other lesson", () => stopSessions(others)).finally(() => setBusy(null)).then((ok) => ok && begin(id, variant, guards)); } });
    return false;
  };

  const runs = snap.session?.runs ?? [];
  const runId = runs.some((r) => r.id === route.run) ? route.run! : runs[0]?.id;
  const run = runId ? (snap.runs[runId] ?? null) : null;
  const told = useTold(run);
  const guards = snap.session?.guards;
  const rows = useMemo(() => (run && guards ? buildLine(run, snap.events, guards, told) : NO_ROWS), [run, snap.events, guards, told]);
  const items = useMemo(() => (run ? buildTrace(run, snap.events, rows, guards ?? NO_GUARDS) : NO_ITEMS), [run, snap.events, rows, guards]);
  const details = useDetails(run);
  const view: View = (route.view as View) ?? (!route.s ? "lessons" : lesson?.view === "improve" ? "improve" : "trace");
  const visit = (to: View) => {
    if (route.s || ["lessons", "guide", "explore", "monitor", "fleet", "stress"].includes(to)) return go({ view: to, left: undefined, cmp: undefined });
    // Without an open run these pages have nothing to show, so take the newest one.
    void api.sessions().then((all) => go({ view: to, s: all[0]?.id, left: undefined }), () => go({ view: to }));
  };
  const lab: Lab = {
    snap, route, go, view, visit, items, details, catalog: lessons.data, lesson, variant: (lesson && snap.session ? wayPlayed(lesson, snap.session) : null) ?? Number(route.v ?? 0), run, rows, told, look, atSim, setAt, act, startLesson, stopSessions,
    setLook: (patch) => changeLook((old) => ({ ...old, ...patch })),
    playAll: (action) => void act(action === "play" ? "Play" : "Pause", () => Promise.all(runs.filter((r) => !isOver(r)).map((r) => api.control(r.id, action)))),
    openStep: (id, step, part) => { go({ run: id, step: String(step), part: part ?? "saw", cmp: undefined, view: ["trace", "shop", "bot", "explore"].includes(view) ? route.view : "trace" }); setPane("step"); },
  };
  useKeys(lab, () => setKeys((v) => !v), () => setFinding(true));
  // The very first time, open the most interesting step by itself: nobody knows yet that steps can be opened.
  const whole = wholeOf(runs, snap.events), goesOn = !!whole && !whole.over, onward = view === "trace" && !route.step && atSim === null && runId === follows.current ? nextRun(whole, runs, runId ?? "") : null;
  useEffect(() => { if (onward) { follows.current = onward; go({ run: onward }); } }, [onward]);
  const resting = run && !goesOn && (run.run.state === "needs_you" || isOver(run.run)) ? star(run.steps) : null;
  useEffect(() => { if (resting && !met && run && view === "trace") { setMet("yes"); if (!route.step && !narrow) lab.openStep(run.run.id, resting); } }, [resting, view]);

  // A question to you, or a place in the chat that the guide points at, opens the chat again.
  const asking = run?.approvals.some((a) => a.state === "open") || /^(ask|say)$/.test(look.place);
  useEffect(() => { if (asking) { setChat("open"); if (narrow) setPane("chat"); } }, [asking]);
  useEffect(() => { document.title = `${lesson ? `${lesson.n}. ${lesson.title}` : "Lessons"} · Glassbox`; }, [lesson]);

  const step = route.step && run ? Number(route.step) : null;
  useEffect(() => setNotice(null), [route.s, view]); // what went wrong on another page is not about this one
  const needsRun = !["lessons", "guide", "explore", "monitor", "fleet", "stress"].includes(view);
  const fold = <button className="btn icon" aria-label={chat ? "Fold the chat" : "Open the chat"} title={chat ? "Fold the chat" : "Open the chat"} aria-expanded={!!chat} onClick={() => setChat(chat ? "" : "open")}><Icon name="chat" /></button>;
  let main;
  if (view === "lessons") main = <Lessons lessons={lessons} />;
  else if (view === "guide") main = <Guide />;
  else if (view === "explore") main = <Explore />;
  else if (view === "monitor") main = <Monitor />;
  else if (view === "fleet") main = <Fleet />;
  else if (view === "stress") main = <Stress />;
  else if (!route.s) main = <Empty title="Nothing has run yet." action={<button className="btn pri" onClick={() => go({ view: undefined })}>Choose a lesson</button>}>This page shows what a run did. Start a lesson first.</Empty>;
  else if (snap.error?.gone) main = <Empty title="This run is not in the lab any more." action={<button className="btn pri" onClick={() => go({ s: undefined, run: undefined, step: undefined, view: undefined })}>Choose a lesson</button>}>The lab’s data may have been cleared.</Empty>;
  else if (!snap.session) main = snap.error ? <Failed what="The run" error={snap.error.message} retry={() => void live?.refresh()} /> : <Empty title="Reading the run…" busy />;
  else main = view === "playground" ? <Playground /> : view === "shop" ? <ShopPage /> : view === "bot" ? <BotPage /> : view === "improve" ? <ImproveView /> : route.cmp ? <div className="page"><Compare /></div> : <Trace chat={narrow ? null : fold} />;
  const ready = !!snap.session && needsRun, finds = view === "explore" && route.sql === undefined && !!route.step;
  const withChat = ready && view === "trace" && (narrow ? pane === "chat" : !!chat), withStep = (finds || (ready && view !== "playground" && step !== null && !route.cmp)) && (!narrow || pane === "step" || view !== "trace");
  // The tip stands in the chat while the work goes on. The end card compares two runs and needs the whole width.
  const coach = ready && !snap.session!.stopped ? <Coach key={`tip-${route.s}`} /> : null, tipInChat = withChat && !narrow && (goesOn || !runs.every(isOver));
  const alone = narrow && (withChat || withStep);
  return (
    <LabContext value={lab}>
      <div className="app">
        <Sidebar open={!small && !folded} flip={small ? null : () => setFolded(folded ? "" : "yes")} search={() => setFinding(true)} />
        <div className="stage">
          <TopBar openKeys={() => setKeys(true)} />
          {route.s && snap.session && !["fleet", "stress"].includes(view) && <Cockpit key={`bar-${route.s}`} named={!needsRun} />}
          {route.s && snap.link === "lost" && !snap.error?.gone && <div className="strip" role="status">The line to the lab is down. Trying again every second. The agent goes on without this page.</div>}
          {snap.session?.stopped && <div className="strip" role="status">Everything is stopped: no run, no timer, in any lesson.</div>}
          {busy && <div className="strip" role="status">{busy}</div>}
          {notice && <div className="strip bad" role="alert"><span>{notice}</span><button className="btn" onClick={() => setNotice(null)}>Close</button></div>}
          {ready && <StressNote />}
          {coach && !tipInChat && coach}
          {narrow && ready && view === "trace" && <div className="sides" role="tablist" aria-label="Pane">{([["chat", "Chat"], ["run", "Run"], ["step", step === null ? "Step" : `Step ${step}`]] as const).map(([id, name]) => <button key={id} role="tab" aria-selected={pane === id} disabled={id === "step" && step === null} onClick={() => setPane(id)}>{name}</button>)}</div>}
          <main className="cols" data-view={view}>
            {withChat && <div className="pane" style={narrow ? undefined : { width: chatWidth }}>{tipInChat && coach}<Agent /></div>}
            {withChat && !narrow && <Divider name="Width of the chat" at={chatWidth} set={setChatWidth} sign={1} />}
            {!alone && <div className="pane center">{main}</div>}
            {withStep && !narrow && <Divider name="Width of the step" at={stepWidth} set={setStepWidth} sign={-1} />}
            {withStep && !(narrow && withChat) && <div className="pane" style={narrow ? undefined : { width: stepWidth }}>{run && step !== null ? <Step key={`${run.run.id}/${step}`} runId={run.run.id} step={step} /> : <Empty title={snap.error ? "This step is not in the lab any more." : "Reading the step…"} busy={!snap.error} />}</div>}
          </main>
        </div>
        {route.doc && <Page />}
        {route.sheet === "events" && route.s && <Sheet title="Every event" close={() => go({ sheet: undefined })}><Events /></Sheet>}
        {pending && <StartDialog pending={pending} lessons={list} close={() => setPending(null)} />}
        {keys && <Keys close={() => setKeys(false)} />}
        {finding && <Palette close={() => setFinding(false)} openKeys={() => setKeys(true)} />}
      </div>
    </LabContext>
  );
}
