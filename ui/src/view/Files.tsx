import { useState } from "react";
import { api } from "../api/client.ts";
import type { RunDetail } from "../api/types.ts";
import { bytes, plural, when } from "../lib/format.ts";
import { useLoad } from "../lib/hooks.ts";
import { useLab } from "./context.ts";

// The agent's own disk. It can be lost at any time; the journal in the database is what counts.
export function Files({ run }: { run: RunDetail }) {
  const { act, snap } = useLab();
  const id = run.run.id;
  const [open, setOpen] = useState<string | null>("ledger.csv");
  const v = useLoad(id, snap.events.length, () => api.volume(id));
  const files = v.data?.files ?? [], points = [...(v.data?.checkpoints ?? [])].reverse();
  const file = useLoad(open && files.some((f) => f.path === open) ? `${id}/${open}` : null, files.find((f) => f.path === open)?.bytes, () => api.file(id, open!));
  const lost = v.data?.state === "lost", busy = run.run.state === "running";
  const work = (say: string, what: "checkpoint" | "lose") => () => void act(say, () => api.volumeDo(id, what)).then(v.reload);
  return (
    <div className="scroll files">
      {lost && <p className="note bad"><b>The disk is gone.</b> The next worker starts from the newest copy, and the journal fills in the rest.</p>}
      {v.error && <p className="soft">{v.error}</p>}
      {v.data && !files.length && !lost && <p className="soft">{v.data.state === "asleep" ? "The disk is put away while it sleeps." : "Its disk is empty. It writes a ledger when it pays."}</p>}
      <ul>{files.map((f) => <li key={f.path}><button aria-expanded={open === f.path} onClick={() => setOpen(open === f.path ? null : f.path)}><span className="t">{f.path}</span><span className="side-cell">{bytes(f.bytes)} {open === f.path ? "▾" : "▸"}</span></button>{open === f.path && (f.path === "ledger.csv" && file.data?.text ? <Ledger text={file.data.text} /> : <pre tabIndex={0}>{file.data?.text ?? file.error ?? "Reading…"}</pre>)}</li>)}</ul>
      <div className="row">
        <button className="btn line" onClick={work("Saving a copy", "checkpoint")}>Save a copy</button>
        <button className="btn line" data-tip="lose" disabled={lost || busy} onClick={work("Losing the disk", "lose")}>Lose the disk</button>
      </div>
      <p className="soft">{busy && !lost && <><b>To lose the disk, press Pause first:</b> a worker is using it. </>}Losing it is like a machine that dies. The journal is not on this disk.</p>
      {points.length > 0 && <details className="more-in"><summary>{plural(points.length, "copy", "copies")}, the newest from {when(points[0]!.at_sim)}</summary><ul>{points.map((c) => <li key={c.id}><div><span className="t">{c.note}<small>{when(c.at_sim)}, {bytes(c.bytes)}, journal to line {c.journal_seq}</small></span></div></li>)}</ul></details>}
    </div>
  );
}
// Each line ends with the operation that wrote it, so a line is never written twice.
function Ledger({ text }: { text: string }) {
  const rows = text.trim().split("\n").map((l) => { const [line, op = ""] = l.split(/\s+# /); return { cells: line!.split(","), step: op.split(":")[1] }; });
  return <><table className="ledger"><tbody>{rows.map((r, i) => <tr key={i}>{r.cells.map((c, j) => <td key={j}>{c}</td>)}<td>{r.step && `step ${r.step}`}</td></tr>)}</tbody></table><details><summary>Show the raw file</summary><pre tabIndex={0}>{text}</pre></details></>;
}
