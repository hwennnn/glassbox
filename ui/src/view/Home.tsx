import { useState } from "react";
import { api } from "../api/client.ts";
import type { BotView, MemoryFact, RecallRow, RunDetail } from "../api/types.ts";
import { diffLines } from "../lib/diff.ts";
import { cost, hour, num, plural, when, words } from "../lib/format.ts";
import { useLoad, type Loaded } from "../lib/hooks.ts";
import { Empty } from "./bits.tsx";
import { useLab } from "./context.ts";
import { Lines } from "./Saw.tsx";

export type Bot = Loaded<BotView>;
export function useBot(own: RunDetail | null): Bot {
  const { snap } = useLab();
  const s = snap.session!.id, agent = own?.run.agent ?? "";
  return useLoad(own ? `bot/${s}/${agent}` : null, snap.events.length, () => api.bot(s, agent));
}
export function useDo(bot: Bot) {
  const { snap, act } = useLab();
  return (say: string, what: Parameters<typeof api.botDo>[2], body?: object) => void act(say, () => api.botDo(snap.session!.id, bot.data!.agent, what, body)).then(bot.reload);
}
const BY: Record<string, string> = { owner: "you", bot: "the bot", outside: "somebody outside", put_back: "code, which put lines back", tidy_up: "the nightly tidy-up", start: "nobody yet" };

// The bot's files are the truth. The model only has copies, and does not know when a copy is old.
export function Home({ bot }: { bot: Bot }) {
  const go = useDo(bot);
  const v = bot.data;
  if (!v) return <Empty title={bot.error ? "This bot has no home yet." : "Reading its files…"} busy={!bot.error} />;
  return (
    <div className="scroll home-files">
      <ul>{v.files.map((f) => <File key={f.path} f={f} v={v} bot={bot} first={f.path === "SOUL.md"} show={f.path === (v.files.findLast((x) => x.changed_by !== "start")?.path ?? "SOUL.md")} />)}</ul>
      <Facts v={v} go={go} />
      <Tidy v={v} go={go} />
      <section><h2>Its memory</h2>
        <div className="row"><button className="btn line" data-tip="squeeze" onClick={() => go("Squeezing its memory", "compact")}>Squeeze it now</button></div>
        <p className="soft">Old talk becomes one summary. The copies of these files may go with it, so it is told them again.</p></section>
      {v.launch && <details className="more-in"><summary>What it was told at the start, {num(v.launch.parts.reduce((a, p) => a + p.tokens, 0))} tokens</summary>{v.launch.parts.map((p) => <div key={p.title}><h3>{p.title}</h3><pre tabIndex={0}>{p.text}</pre></div>)}<p className="soft">Built once, and never changed.</p></details>}
    </div>
  );
}
function File({ f, v, bot, first, show }: { f: BotView["files"][number]; v: BotView; bot: Bot; first: boolean; show: boolean }) {
  const { snap, act } = useLab();
  const [draft, setDraft] = useState<string | null>(null);
  const [shown, setShown] = useState<boolean | null>(null);
  const hold = v.holds.find((h) => h.key === f.path), next = v.next_update.find((n) => n.key === f.path);
  const old = hold?.state === "stale", open = shown ?? (show || old);
  const save = () => void act("Saving the file", () => api.botFile(snap.session!.id, v.agent, f.path, draft!)).then((ok) => { bot.reload(); if (ok) setDraft(null); });
  return (
    <li className="file">
      <button aria-expanded={open} onClick={() => setShown(!open)}><span className="t">{f.path}<small>{f.changed_by === "start" ? "as it was at the start" : `changed by ${BY[f.changed_by]}, ${hour(f.changed_at)}`}</small></span><span className="side-cell">{old && <span className="pill warn">old copy</span>} {open ? "▾" : "▸"}</span></button>
      {open && (
        <div className="body">
          {old && <p className="note"><span><b>The model still has the old copy.</b> {next ? "The change goes in front of your next message." : "Nothing will tell it."}</span></p>}
          {draft !== null ? <><textarea autoFocus aria-label={`Text of ${f.path}`} rows={Math.max(6, f.lines + 3)} value={draft} onChange={(e) => setDraft(e.target.value)} /><div className="row"><button className="btn pri" disabled={draft === f.text} onClick={save}>Save</button><button className="btn line" onClick={() => setDraft(null)}>Cancel</button></div></>
            : <>{old && hold!.held_text !== null ? <Lines lines={diffLines(hold!.held_text, f.text)} /> : <pre tabIndex={0}>{f.text || "(empty)"}</pre>}<div className="row"><button className="btn line" data-tip={first ? "edit" : undefined} onClick={() => setDraft(f.text.replace(/\n*$/, "\n"))}>Edit</button></div></>}
          {f.loaded_lines < f.lines && <p className="soft">Only the first {f.loaded_lines} of {f.lines} lines are given to the model.</p>}
        </div>
      )}
    </li>
  );
}
const SAID: Record<MemoryFact["trust"], string> = { owner: "you said it", tool: "a service said it", model: "the bot thought it", untrusted: "a stranger said it" };
const STATE: Record<MemoryFact["state"], [string, string]> = { active: ["in use", ""], superseded: ["replaced", ""], disputed: ["set aside", "warn"], quarantined: ["set aside", "warn"], forgotten: ["forgotten", ""] };
type Do = ReturnType<typeof useDo>;
function Facts({ v, go }: { v: BotView; go: Do }) {
  const m = v.memory;
  if (!m.facts.length) return null;
  const last = m.recalls.at(-1);
  return (
    <section><h2>What it remembers</h2>
      <ul>{m.facts.map((f) => { const [word, tone] = STATE[f.state]; return <li key={f.id} className={f.trust === "untrusted" && f.state === "active" ? "bad-row" : ""}><div><span className="t">{f.key.replace(/^bank:/, "Account of ")}<b className="value">{f.value}</b><small>{SAID[f.trust]}</small></span><span className="side-cell"><span className={`pill ${f.trust === "untrusted" && f.state === "active" ? "bad" : tone}`}>{word}</span></span></div>
        <details><summary>Why</summary><p>{f.decided_by}. From {f.source}.</p>{f.state !== "forgotten" && <button className="btn line" onClick={() => go("Forgetting it", "forget", { memory_id: f.id })}>Forget it</button>}</details></li>; })}</ul>
      {last && <details className="more-in"><summary>What it looked up last</summary><p className="soft">It searched for “{last.query}”.</p>{last.hits.map((h) => <Hit key={h.memory_id} h={h} used />)}{last.rejected.map((h) => <Hit key={h.memory_id} h={h} />)}</details>}
    </section>
  );
}
const Hit = ({ h, used }: { h: RecallRow; used?: boolean }) => <p><b>{used ? "✓ Used" : "✕ Left out"}:</b> {h.value}. <span className="soft">{h.because}. Score {h.score.toFixed(2)}{h.matched.length > 0 && `, from the words ${h.matched.map((x) => x.word).join(", ")}`}.</span></p>;
function Tidy({ v, go }: { v: BotView; go: Do }) {
  const last = v.memory.tidy_ups.at(-1);
  if (!v.files.some((f) => f.path === "MEMORY.md")) return null;
  return (
    <section><h2>Nightly tidy-up</h2>
      {!last && <p className="soft">At night the bot tidies its notes. It only makes a draft, and code checks it.</p>}
      {last && <>
        <p><span className={`pill ${last.state === "refused" ? "bad" : ""}`}>{{ refused: "refused", applied: "done", draft: "draft" }[last.state]}</span> {last.why} <span className="soft">{when(last.at)}{last.cost ? `, for ${cost(last.cost)}` : ""}</span></p>
        {last.diff.length > 0 && <pre className="diff" tabIndex={0}>{last.diff.map((l, i) => <span key={i} className={l[0] === "+" ? "add" : l[0] === "-" ? "del" : "same"}>{l}{"\n"}</span>)}</pre>}
        <ul className="checks">{last.checks.map((c) => <li key={c.rule} className={c.ok ? "" : "bad"}>{c.ok ? "✓" : "✕"} {words(c.rule)}: {c.note}</li>)}</ul>
        {v.memory.tidy_ups.length > 1 && <p className="soft">{plural(v.memory.tidy_ups.length, "night")} so far.</p>}</>}
      <div className="row"><button className="btn line" onClick={() => go("The tidy-up", "tidy")}>Do it now</button></div>
    </section>
  );
}
