import { useState } from "react";
import { api } from "../api/client.ts";
import type { BotView, MemoryFact, RecallRow, RunDetail } from "../api/types.ts";
import { diffLines, pairs } from "../lib/diff.ts";
import { cost, num, plural, when, words } from "../lib/format.ts";
import { useLoad, type Loaded } from "../lib/hooks.ts";
import { Chevron } from "./bits.tsx";
import { useLab } from "./context.ts";
import { stamp } from "./Shop.tsx";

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
export function HomeFiles({ v, bot }: { v: BotView; bot: Bot }) {
  const newest = v.files.findLast((x) => x.changed_by !== "start")?.path ?? "SOUL.md";
  return (
    <section><h2>Files<small>what the model holds, beside what is on the disk</small></h2>
      <table className="grid files-of">
        <thead><tr><th scope="col">File</th><th scope="col">Changed by</th><th scope="col">When</th><th scope="col">The model holds</th></tr></thead>
        <tbody>{v.files.map((f) => <File key={f.path} f={f} v={v} bot={bot} first={f.path === "SOUL.md"} show={f.path === newest} />)}</tbody>
      </table>
    </section>
  );
}
function File({ f, v, bot, first, show }: { f: BotView["files"][number]; v: BotView; bot: Bot; first: boolean; show: boolean }) {
  const { snap, act } = useLab();
  const [draft, setDraft] = useState<string | null>(null);
  const [shown, setShown] = useState<boolean | null>(null);
  const hold = v.holds.find((h) => h.key === f.path), next = v.next_update.find((n) => n.key === f.path);
  const old = hold?.state === "stale", open = shown ?? (show || old), flip = () => setShown(!open);
  const save = () => void act("Saving the file", () => api.botFile(snap.session!.id, v.agent, f.path, draft!)).then((ok) => { bot.reload(); if (ok) setDraft(null); });
  return (
    <>
      <tr onClick={flip} aria-selected={false}><td className="wide"><button aria-expanded={open} onClick={(e) => { e.stopPropagation(); flip(); }}><span className="turn"><Chevron /></span>{f.path}</button></td><td className="soft">{f.changed_by === "start" ? "nobody yet" : BY[f.changed_by]}</td><td className="when">{f.changed_by === "start" ? "" : stamp(f.changed_at)}</td><td>{old ? <span className="pill warn">an old copy</span> : !hold || hold.state === "unknown" ? <span className="soft">not told yet</span> : <span className="soft">the same</span>}</td></tr>
      {open && <tr className="opened"><td colSpan={4}>
        {old && <p className="note"><b>The model still has the old copy.</b> {next ? "The change goes in front of your next message." : "Nothing will tell it."}</p>}
        {draft !== null ? <><textarea autoFocus aria-label={`Text of ${f.path}`} rows={Math.max(6, f.lines + 3)} value={draft} onChange={(e) => setDraft(e.target.value)} /><div className="row"><button className="btn pri" disabled={draft === f.text} onClick={save}>Save</button><button className="btn line" onClick={() => setDraft(null)}>Cancel</button></div></>
          : <><Beside left={old ? hold!.held_text : f.text} right={f.text} same={!old} told={!!hold && hold.state !== "unknown"} /><div className="row"><button className="btn line" data-tip={first ? "edit" : undefined} onClick={() => setDraft(f.text.replace(/\n*$/, "\n"))}>Edit</button></div></>}
        {f.loaded_lines < f.lines && <p className="soft">Only the first {f.loaded_lines} of {f.lines} lines are given to the model.</p>}
      </td></tr>}
    </>
  );
}
// Two columns, line by line. A line that only one side has leaves a hole on the other.
function Beside({ left, right, same, told }: { left: string | null; right: string; same: boolean; told: boolean }) {
  if (same || left === null) return <><p className="beside-top"><span>{told ? "The model and the disk have the same text" : "On the disk. The model was not told yet"}</span></p><pre tabIndex={0}>{right || "(empty)"}</pre></>;
  const rows = pairs(diffLines(left, right));
  return (
    <div className="beside" role="table" aria-label="What the model holds, and what is on the disk">
      <div role="row" className="beside-top"><span role="columnheader">The model holds</span><span role="columnheader">On the disk</span></div>
      {rows.map(([a, b], i) => <div key={i} role="row"><span role="cell" className={a === null ? "hole" : b === a ? "" : "del"}>{a ?? ""}</span><span role="cell" className={b === null ? "hole" : a === b ? "" : "add"}>{b ?? ""}</span></div>)}
    </div>
  );
}
const SAID: Record<MemoryFact["trust"], string> = { owner: "you said it", tool: "a service said it", model: "the bot thought it", untrusted: "a stranger said it" };
const STATE: Record<MemoryFact["state"], [string, string]> = { active: ["in use", ""], superseded: ["replaced", ""], disputed: ["set aside", "warn"], quarantined: ["set aside", "warn"], forgotten: ["forgotten", ""] };
type Do = ReturnType<typeof useDo>;
export function Memory({ v, bot }: { v: BotView; bot: Bot }) {
  const go = useDo(bot), { snap } = useLab();
  // A sleeping bot is squeezed when it wakes, so the button alone would seem to do nothing. And the last steps
  // always stay, so with little talk there may be nothing to squeeze.
  const since = snap.events.slice(snap.events.findLastIndex((e) => e.type === "bot.compaction_asked")), wish = since[0]?.type === "bot.compaction_asked";
  const squeezed = since.some((e) => e.type === "phase.compact" && /->/.test(e.summary)), asked = wish && !squeezed && !since.some((e) => e.type === "phase.send");
  const say = !wish ? "" : asked ? "It will be squeezed before its next answer." : squeezed ? "It was squeezed." : "Nothing was old enough to squeeze. The last steps always stay.";
  return (
    <>
      <Facts v={v} go={go} />
      <Tidy v={v} go={go} />
      <section><h2>What the model has in its window</h2>
        <p className="soft">Squeezed, old talk becomes one summary. The copies of the files may go with it, so it is told them again.</p>
        <div className="row"><button className="btn line" data-tip="squeeze" disabled={asked} onClick={() => go("Squeezing its memory", "compact")}>Squeeze it now</button>{say && <small role="status">{say}</small>}</div>
        {v.launch && <details className="more-in"><summary>What it was told at the start, {num(v.launch.parts.reduce((a, p) => a + p.tokens, 0))} tokens</summary>{v.launch.parts.map((p) => <div key={p.title}><h3>{p.title}</h3><pre tabIndex={0}>{p.text}</pre></div>)}<p className="soft">Built once, and never changed.</p></details>}</section>
    </>
  );
}
function Facts({ v, go }: { v: BotView; go: Do }) {
  const m = v.memory;
  if (!m.facts.length) return null;
  const last = m.recalls.at(-1);
  return (
    <section><h2>What it remembers<small>{m.facts.length}</small></h2>
      <table className="grid"><thead><tr><th scope="col">What</th><th scope="col">Value</th><th scope="col">Who said it</th><th scope="col">Now</th><th scope="col">Why</th><th><span className="sr">Forget</span></th></tr></thead>
        <tbody>{m.facts.map((f) => { const [word, tone] = STATE[f.state], bad = f.trust === "untrusted" && f.state === "active"; return <tr key={f.id} className="still"><td>{f.key.replace(/^bank:/, "Account of ")}</td><td><b>{f.value}</b></td><td className={bad ? "bad" : "soft"}>{SAID[f.trust]}</td><td><span className={`pill ${bad ? "bad" : tone}`}>{word}</span></td><td className="soft">{f.decided_by}</td><td className="num">{f.state !== "forgotten" && <button className="link" onClick={() => go("Forgetting it", "forget", { memory_id: f.id })}>Forget</button>}</td></tr>; })}</tbody></table>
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
