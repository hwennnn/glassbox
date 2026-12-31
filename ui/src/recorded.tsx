import { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { runWord } from "./lib/derive.ts";
import { day, hour } from "./lib/format.ts";
import { choose, snapshot, type Example, type Recording, type Summary } from "./lib/recording.ts";
import { TextSource, useLoad, useMedia, useRoute, type Route } from "./lib/hooks.ts";
import { RULES } from "./lib/rules.ts";
import { buildLine, star, type Part } from "./lib/story.ts";
import { buildTrace } from "./lib/trace.ts";
import { differsBy } from "./lib/ways.ts";
import { Agent } from "./view/Agent.tsx";
import { Empty, Failed, Icon } from "./view/bits.tsx";
import { Gauges } from "./view/Cockpit.tsx";
import { LabContext, type Lab, type Look } from "./view/context.ts";
import { Mark } from "./view/Sidebar.tsx";
import { ShopPage } from "./view/Shop.tsx";
import { Step } from "./view/Step.tsx";
import { Trace } from "./view/Trace.tsx";
import "./styles/tokens.css";
import "./styles/app.css";
import "./styles/cockpit.css";
import "./styles/recorded.css";

declare const __SITE__: string;
const base = __SITE__;
const PARTS: Part[] = ["saw", "chose", "happened", "saved"];
const CLOSED: Look = { groups: [], cost: false, diff: false, done: [], place: "" };
const unavailable = () => { throw Error("Live experiments require the local app."); };

async function read<T>(file: string): Promise<T> {
  const response = await fetch(`${base}/recorded/${file}`, { credentials: "omit" });
  if (!response.ok) throw Error("Check your connection and try again.");
  // Some static hosts serve .gz as a file and others set Content-Encoding and decompress it for us.
  const bytes = new Uint8Array(await response.arrayBuffer());
  const body = bytes[0] === 31 && bytes[1] === 139
    ? new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip")) : bytes;
  return new Response(body).json();
}

function Viewer() {
  const catalog = useLoad("lessons", 0, () => read<Example[]>("lessons.json"));
  if (catalog.error) return <Failed what="The lessons" error={catalog.error} retry={catalog.reload} />;
  return catalog.data ? <Lessons lessons={catalog.data} /> : <Empty busy title="Opening the lab…" />;
}

function Lessons({ lessons }: { lessons: Example[] }) {
  const [route, navigate] = useRoute();
  const choice = choose(lessons, route.lesson, route.variant);
  const { key, lesson } = choice;
  const summary = useLoad(key, 0, () => read<Summary>(`${key}-summary.gz`));
  const snap = useMemo(() => summary.data && snapshot(summary.data), [summary.data]);
  const runs = snap?.session?.runs;
  // A URL can select a run in this recording, never supply a filename.
  const run = runs?.find((r) => r.id === route.run) ?? runs?.[0];
  const file = run ? `${key}-${run.id}.gz` : null;
  const record = useLoad(file, 0, () => read<Recording>(file!));
  const select = (id: string, variant?: number) => navigate({
    lesson: id, variant: variant === undefined ? undefined : String(variant + 1),
    run: undefined, step: undefined, part: undefined, mode: undefined, pane: undefined,
    view: undefined, sheet: undefined, at: undefined,
  });
  const error = summary.error || record.error;
  if (error) return <><Failed what="The recording" error={error} retry={summary.error ? summary.reload : record.reload} />
    <a className="link" href={`${base}/docs`}>Read the guide</a></>;
  if (!summary.data || !snap || !run || !record.data) return <Empty busy title={`Opening ${lesson.title}…`} />;
  return <Player key={file} {...{ lessons, route, navigate, select, choice, snap }} id={run.id}
    guards={summary.data.guards} record={record.data} />;
}

type Props = {
  lessons: Example[]; route: Route; navigate: Lab["go"]; select: (id: string, variant?: number) => void;
  choice: ReturnType<typeof choose>; snap: ReturnType<typeof snapshot>; id: string; record: Recording;
  guards: Summary["guards"];
};
function Player({ lessons, route, navigate, select, choice, snap, id, record, guards }: Props) {
  const { lesson, variant, order } = choice;
  const [look, setLook] = useState(CLOSED);
  const [playing, setPlaying] = useState(false);
  const [paused, setPaused] = useState(false);
  const [folded, fold] = useState(false);
  const narrow = useMedia("(max-width: 959px)");
  const roomy = useMedia("(min-width: 1200px)");
  const session = snap.session!, run = snap.runs[id]!, steps = run.steps;
  const details = useMemo(() => new Map(record.steps.map((s) => [s.step, s])), [record]);
  const rows = useMemo(() => buildLine(run, snap.events, session.guards), [run, snap, session]);
  const items = useMemo(() => buildTrace(run, snap.events, rows, session.guards), [run, snap, rows, session]);
  const view = route.view === "shop" ? "shop" : "trace";
  const current = steps.find((s) => String(s.step) === route.step)?.step ?? star(steps)!;
  const index = steps.findIndex((s) => s.step === current);
  const pane = route.pane ?? (view === "shop" ? "shop" : route.step ? "step" : "trace");
  const showStep = narrow ? pane === "step" : pane !== "closed" && view === "trace";
  const showChat = narrow ? pane === "chat" : view === "trace" && (roomy ? !folded : folded);
  const at = route.at && snap.events.some((e) => String(e.at_sim) === route.at) ? Number(route.at) : null;
  const comparison = useRef<HTMLDialogElement>(null);
  const end = lesson.ends[variant]!, way = lesson.variants[variant]!;
  const other = order.find((i) => i !== variant);
  const doc = (page: string) => `${base}/${page.replace(/\.md$/, "")}`;
  const visit = (target: "trace" | "shop" | "chat" | "step") => {
    setPlaying(false);
    setPaused(false);
    navigate({ view: target === "shop" ? "shop" : undefined, pane: target, at: undefined, sheet: undefined });
  };
  const go: Lab["go"] = (patch, replace) => {
    setPlaying(false);
    setPaused(false);
    if (patch.doc) {
      const related = lessons.find((l) => l.page === patch.doc);
      location.assign(doc((related ?? lesson).page));
      return;
    }
    if (patch.view === "shop") patch.pane = "shop";
    if ("step" in patch) patch.pane = patch.step ? "step" : patch.run ? "trace" : "closed";
    if (patch.pane === "closed") patch.step = String(current);
    if (patch.run && patch.step) patch.view = undefined;
    navigate(patch, replace);
  };
  const openStep: Lab["openStep"] = (run, step, part = "saw") =>
    go({ run, step: String(step), part, view: undefined, sheet: undefined, at: undefined });
  const jump = (to: number) => {
    if (steps[to]) openStep(id, steps[to].step, PARTS.find((p) => p === route.part));
  };
  const replay = (play: boolean) => {
    setLook(CLOSED);
    navigate({ step: String(steps[0]!.step), part: "saw", pane: "step", sheet: undefined, at: undefined, view: undefined, mode: undefined });
    setPaused(false);
    setPlaying(play);
  };
  useEffect(() => {
    document.title = `${lesson.n}. ${lesson.title} · Glassbox`;
  }, [lesson]);
  useEffect(() => {
    if (!playing) return;
    const timer = window.setTimeout(() => {
      const next = steps[index + 1];
      if (!next) return setPlaying(false);
      navigate({ step: String(next.step) }, true);
      if (index + 2 === steps.length) setPlaying(false);
    }, 2300);
    return () => clearTimeout(timer);
  }, [playing, steps, index, navigate]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || document.querySelector(".sheet") || comparison.current?.open ||
        (e.target as HTMLElement).matches("select, input, textarea, pre, .chat")) return;
      const part = PARTS[Number(e.key) - 1];
      if (e.key === "ArrowDown" || e.key === "j") jump(index + 1);
      else if (e.key === "ArrowUp" || e.key === "k") jump(index - 1);
      else if (part) openStep(id, current, part);
      else if (e.key === "Escape") go({ step: undefined, pane: "closed" });
      else return;
      e.preventDefault();
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  });

  const lab: Lab = {
    recorded: true, snap, route: { ...route, run: id, step: showStep || pane !== "closed" ? String(current) : undefined },
    go, view, lesson, variant, run, rows, items, details, told: new Map(), look, openStep, catalog: null,
    setLook: (patch) => setLook((prev) => ({ ...prev, ...patch })),
    atSim: at, setAt: (n) => navigate({ at: n === null ? undefined : String(n) }),
    act: unavailable, playAll: unavailable, startLesson: unavailable, stopSessions: unavailable, visit: unavailable,
  };
  const tabs = (["trace", "shop"] as const).map((tab) =>
    <button className="item" key={tab} aria-current={view === tab && (!narrow || !showStep && !showChat) ? "page" : undefined}
      onClick={() => visit(tab)}><Icon name={tab === "trace" ? "note" : "pay"} />{tab === "trace" ? "Trace" : "Shop"}</button>);
  const links = <><a href={doc(lesson.page)}>Lesson guide</a><a href={`${base}/docs/start`}>Run locally</a></>;
  const logo = <a className="logo" href={`${base}/`}><Mark />Glassbox</a>;
  const foldButton = <button className="btn icon" aria-label={showChat ? "Hide chat" : "Show chat"} aria-expanded={showChat} onClick={() => fold(!folded)}><Icon name="chat" /></button>;
  return <TextSource value={async (ref) => record.texts[ref] ?? unavailable()}>
    <LabContext value={lab}>
      <div className="app recording">
        <nav className="side" aria-label="Pages">{logo}<div><h2>This run</h2>{tabs}</div>
          <div><h2>Learn</h2>{links}<a href={`${base}/docs`}>All guides</a></div>
          <span className="grow" /><small>↑ ↓ &nbsp; Move by step<br />1–4 &nbsp; Inspect a step</small>
        </nav>
        <div className="stage">
          <div className="mini">{logo}<span className="grow" />{links}</div>
          <header className="record-head">
            <select aria-label="Choose a lesson" value={lesson.id} onChange={(e) => select(e.target.value)}>
              {lessons.map((l) => <option key={l.id} value={l.id}>Lesson {l.n} · {l.title}</option>)}
            </select>
            <span className={`pill ${run.run.state === "done" ? "good" : run.run.state === "failed" ? "bad" : ""}`}>{runWord(run.run)}</span>
            <span className="record-label" title="The shop, agent and owner are simulated. Prices are fictional.">Recorded simulation</span>
            <span className="grow" />
            <div className="transport">
              <button className="btn line" onClick={() => replay(false)}>Reset</button>
              <button className="btn line" onClick={() => {
                if (playing || paused && index < steps.length - 1) { setPaused(playing); setPlaying(!playing); }
                else replay(true);
              }}>{playing ? "Pause" : paused && index < steps.length - 1 ? "Resume" : "Replay"}</button>
              <button className="btn line" disabled={!index} onClick={() => jump(index - 1)} aria-label="Previous step">←</button>
              <span role="status">Step {current} of {steps.length}</span>
              <button className="btn line" disabled={index === steps.length - 1} onClick={() => jump(index + 1)} aria-label="Next step">→</button>
            </div>
            <span className="clock">{day(session.clock.now)}, {hour(session.clock.now)}</span>
          </header>
          <Gauges seen={{ ...record.cockpit, guards }} />
          <section className="coach end" aria-label="Recorded outcome">
            <div className="grow"><p className="rule"><small>Remember</small> {RULES[lesson.n]}</p>
              <p><b>{way.name}.</b> {end.say}</p></div>
            {other !== undefined && <div className="compare-actions">
              <button className="link" onClick={() => { setPlaying(false); comparison.current?.showModal(); }}>Compare runs</button>
              <button className="btn pri" onClick={() => select(lesson.id, other)}>{lesson.n === 2 ? (variant ? "See it without the journal" : "See it with the journal") : variant === order[0] ? "See another version" : "Back to the first version"}</button>
            </div>}
          </section>
          <nav className="inline-tabs" aria-label="Run views">{tabs}
            {narrow && <><button aria-current={showChat ? "page" : undefined} onClick={() => visit("chat")}>Chat</button>
              <button aria-current={showStep ? "page" : undefined} onClick={() => visit("step")}>Step {current}</button></>}
          </nav>
          {view === "shop" && at !== null && <button className="btn link" onClick={() => visit("shop")}>Show the final shop</button>}
          <main className="cols">
            {showChat && <div className="pane transcript"><Agent /></div>}
            {(!narrow || !showChat && !showStep) && <div className="pane center">
              {view === "shop" ? <ShopPage /> : <Trace chat={narrow ? null : foldButton} />}
            </div>}
            {showStep && <div className="pane inspector"><Step key={current} runId={id} step={current} /></div>}
          </main>
        </div>
        <dialog ref={comparison} aria-labelledby="compare-title">
          <form method="dialog"><button className="btn line">Close</button></form>
          <h2 id="compare-title">Compare recorded runs</h2><p>{lesson.one_line}</p>
          {order.map((v) => <button key={v} className="version" aria-current={v === variant || undefined}
            onClick={() => { comparison.current?.close(); if (v !== variant) select(lesson.id, v); }}>
            <b>{lesson.variants[v]!.name}{v === variant ? " · current" : " →"}</b>
            <small>{differsBy(lesson.variants[v]!)}</small><span>{lesson.ends[v]!.say}</span>
          </button>)}
        </dialog>
      </div>
    </LabContext>
  </TextSource>;
}

createRoot(document.getElementById("root")!).render(<Viewer />);
