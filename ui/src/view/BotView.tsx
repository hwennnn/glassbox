import { useState } from "react";
import { api } from "../api/client.ts";
import type { BotFile } from "../api/types.ts";
import { dayTime, plural } from "../lib/format.ts";
import { diffLines } from "../lib/diff.ts";
import { useLoad } from "../lib/hooks.ts";
import { Empty, Failed, Id, Section } from "./bits.tsx";
import { DiffLines } from "./ContextTab.tsx";
import { useLab } from "./context.ts";

// The bot's disk beside what its model was told. The gap between the two is what the next message brings.
export function BotView() {
  const { snap, run, act } = useLab();
  const agent = run?.run.agent ?? "bot";
  const b = useLoad(`bot/${agent}`, snap.events.length, () => api.bot(agent));
  const [path, setPath] = useState<string | null>(null);
  if (!b.data) return b.error ? <Failed what="The bot" error={b.error} retry={b.reload} /> : <Empty title="Reading the bot…" busy />;
  const { files, items, mailbox, tasks, triggers } = b.data;
  const file = files.find((x) => x.path === path) ?? files.find((x) => x.disk !== x.held) ?? files[0];
  return (
    <div className="bot">
      <p className="lead">The model's context is a cache nobody controls. The files are the truth; a receipt says what the model was last told. When the two differ, the change rides in front of the next message.</p>
      <Section title="On disk, and what the model holds" count={files.length}>
        <div className="files">
          <ul>{files.map((x) => <li key={x.path}><button aria-current={x === file ? "true" : undefined} onClick={() => setPath(x.path)}><span className="mono">{x.path}</span><Held x={x} /></button></li>)}</ul>
          {file ? <FilePane key={file.path} x={file} save={(text) => act("Saving the file", () => api.botFile(agent, file.path, text)).then((ok) => { b.reload(); return ok; })} /> : <Empty title="The home folder is empty." />}
        </div>
      </Section>
      <div className="cols2">
        <Section title="Items" count={items.length}>
          {!items.length && <p className="none">No open work</p>}
          <ul className="cards">{items.map((i) => <li key={i.id}><p><Id>{i.id}</Id> <b>{i.title}</b> <span className="tag">{i.status}</span> <span className="dim">v{i.version}</span></p><p className="dim">Done means: {i.done_means}</p>{i.warning && <p className="warnt">! {i.warning}</p>}</li>)}</ul>
        </Section>
        <Section title="Mailbox" count={mailbox.length}>
          {!mailbox.length && <p className="none">No mail</p>}
          <ul className="cards">{mailbox.map((m) => <li key={m.id}><p><b>{m.from_addr}</b> <span className="tag">{m.type}</span> <span className={m.state === "acknowledged" ? "tag" : "tag warn"}>{m.state}</span> <time className="dim">{dayTime(m.at)}</time></p><p>{m.text}</p>{m.delivery_id && <p className="dim">Delivery <Id>{m.delivery_id}</Id>, reader generation {m.lease_gen}</p>}</li>)}</ul>
        </Section>
        <Section title="Workers" count={tasks.length}>
          {!tasks.length && <p className="none">No task was handed out</p>}
          <ul className="cards">{tasks.map((t) => <li key={t.id}><p><b>{t.title}</b> <span className="tag">{t.state}</span></p>{t.dispatches.map((d, i) => <p key={d.id} className="dim">Attempt {i + 1}: {d.worker}, {d.state}{d.outcome ? `, ${d.outcome}` : ""} <Id>{d.id}</Id></p>)}</li>)}</ul>
        </Section>
        <Section title="Triggers" count={triggers.length}>
          {!triggers.length && <p className="none">Nothing will wake it</p>}
          <ul className="cards">{triggers.map((t) => <li key={t.id}><p><b>{t.say}</b> <span className="tag">{t.state}</span></p><p className="dim">{t.kind}{t.next_at ? `, next ${dayTime(t.next_at)}` : ""}</p></li>)}</ul>
        </Section>
      </div>
    </div>
  );
}
function Held({ x }: { x: BotFile }) {
  if (x.held === null) return <span className="tag warn">? not told</span>;
  return x.held === x.disk ? <span className="tag">= told</span> : <span className="tag warn">≠ old copy</span>;
}
function FilePane({ x, save }: { x: BotFile; save: (text: string) => Promise<boolean> }) {
  const [draft, setDraft] = useState<string | null>(null);
  const lines = diffLines(x.held ?? "", x.disk);
  const n = lines.filter((l) => l.op !== "same").length;
  return (
    <div className="file">
      <div className="pair">
        <div><header><b>On disk</b> <Id>{x.disk_hash.slice(0, 8)}</Id><span className="grow" />{draft === null ? <button className="textb" onClick={() => setDraft(x.disk)}>Edit as the owner</button> : <><button className="textb" onClick={() => setDraft(null)}>Discard</button><button className="textb" onClick={() => void save(draft).then((ok) => ok && setDraft(null))}>Save</button></>}</header>
          {draft === null ? <pre className="wrap" tabIndex={0}>{x.disk || "(empty)"}</pre> : <textarea aria-label={`Text of ${x.path}`} rows={8} value={draft} onChange={(e) => setDraft(e.target.value)} />}</div>
        <div><header><b>Held by the model</b> {x.held_hash && <Id>{x.held_hash.slice(0, 8)}</Id>}{x.told_at !== null && <span className="dim">told {dayTime(x.told_at)}</span>}</header>
          {x.held === null ? <p className="none">There is no receipt. The model was never told, or a compaction cleared it.</p> : <pre className="wrap" tabIndex={0}>{x.held || "(empty)"}</pre>}</div>
      </div>
      <h4>{x.held === x.disk ? "No difference. The next message brings nothing about this file." : x.held === null ? "The next message brings the whole file" : `${plural(n, "changed line")}. The next message brings them.`}</h4>
      {x.held !== null && x.held !== x.disk && <DiffLines lines={lines} />}
    </div>
  );
}
