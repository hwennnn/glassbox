import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client.ts";
import type { SqlAnswer } from "../api/types.ts";
import { num, plural } from "../lib/format.ts";
import { useLoad, useStored } from "../lib/hooks.ts";
import { Empty } from "./bits.tsx";
import { useLab } from "./context.ts";

// The same steps, asked in SQL. The server only lets a question read, so nothing here can change a run.
export function Sql() {
  const { go } = useLab();
  const q = useLoad("sql", 0, api.sqlSchema);
  const [text, setText] = useStored("sql", "");
  const [answer, setAnswer] = useState<SqlAnswer | null>(null), [error, setError] = useState<string | null>(null), [busy, setBusy] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);
  const ask = async (sql: string) => {
    if (!sql.trim() || busy) return;
    setBusy(true);
    try { setAnswer(await api.sql(sql)); setError(null); } catch (err) { setError((err as Error).message); setAnswer(null); }
    setBusy(false);
  };
  const first = q.data?.questions[0]?.sql;
  // Somebody who opens this for the first time should see an answer, not an empty field.
  useEffect(() => { if (!first) return; if (!text) setText(first); void ask(text || first); }, [first]);
  if (!q.data) return q.error ? <Empty title="This lab cannot be asked in SQL yet." action={<button className="btn line" onClick={() => go({ sql: undefined })}>Back to the filters</button>}>{q.error}</Empty> : <Empty title="Reading the columns…" busy />;
  const { views, questions, limits } = q.data;
  const known = questions.find((x) => x.sql.trim() === text.trim());
  // A name goes in where the cursor is, so that nobody has to type it.
  const insert = (word: string) => { const el = box.current!, [a, b] = [el.selectionStart, el.selectionEnd]; setText(text.slice(0, a) + word + text.slice(b)); requestAnimationFrame(() => { el.focus(); el.setSelectionRange(a + word.length, a + word.length); }); };
  return (
    <div className="finder">
      <aside className="facets" aria-label="Questions and tables">
        <h3>Ready questions</h3>
        {questions.map((x) => <button key={x.title} className="saved-view" aria-pressed={x === known} onClick={() => { setText(x.sql); void ask(x.sql); }}>{x.title}</button>)}
        <h3>Tables</h3>
        {views.map((v) => <details key={v.name} className="cols-of"><summary className="mono">{v.name}</summary><p className="soft">{v.about}.</p>{v.columns.map((c) => <button key={c} className="mono" title="Put it in the question" onClick={() => insert(c)}>{c}</button>)}</details>)}
      </aside>
      <div className="found-steps">
        <div className="asker">
          {known && <p className="lesson-of">{known.teaches}</p>}
          <textarea ref={box} className="mono" value={text} spellCheck={false} rows={Math.min(14, Math.max(4, text.split("\n").length))} aria-label="The question in SQL" onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void ask(text); } }} />
          <div className="row"><button className="btn pri" disabled={busy} onClick={() => void ask(text)}>{busy ? "Asking…" : "Ask"}</button><small>⌘ Enter. It can only read, for {plural(limits.seconds, "second")} and {num(limits.rows)} rows.</small><span className="grow" />{answer && <small role="status">{plural(answer.rows.length, "row")}{answer.more ? ", and there are more" : ""}, {answer.ms} ms</small>}</div>
        </div>
        {error && <p className="note bad" role="alert">{error}</p>}
        {answer && <Answer a={answer} />}
      </div>
    </div>
  );
}
const say = (v: string | number | null, name: string) => (v === null ? "" : typeof v !== "number" ? v : /^(run|step|lesson|event|entry|at)$/.test(name) || !Number.isInteger(v) ? String(v) : num(v));
function Answer({ a }: { a: SqlAnswer }) {
  const { go } = useLab();
  const numeric = useMemo(() => a.columns.map((_, i) => a.rows.some((r) => r[i] !== null) && a.rows.every((r) => r[i] === null || typeof r[i] === "number")), [a]);
  const run = a.columns.indexOf("run"), step = a.columns.indexOf("step");
  // A run and a step together name a place in a trace.
  const toTrace = async (r: SqlAnswer["rows"][number]) => { const id = String(r[run]), found = await api.run(id).catch(() => null); if (found) go({ s: found.run.session_id, run: id, step: step >= 0 && r[step] !== null ? String(r[step]) : undefined, view: "trace", sql: undefined, left: undefined }); };
  if (!a.rows.length) return <Empty title="No rows.">Nothing that happened so far fits. Play a lesson, then ask again.</Empty>;
  const most = Math.max(...a.rows.map((r) => Math.abs(Number(r[1]) || 0)));
  const chart = a.columns.length === 2 && numeric[1] && a.rows.length > 1 && most > 0;
  return (
    <>
      {chart && <figure className="answer-chart"><figcaption>{a.columns[1]} by {a.columns[0]}{a.rows.length > 20 && ", the first 20"}</figcaption>{a.rows.slice(0, 20).map((r, i) => <div key={i}><span>{String(r[0] ?? "none")}</span><div><i style={{ width: `${(Math.abs(Number(r[1])) / most) * 100}%` }} /></div><b>{say(r[1]!, a.columns[1]!)}</b></div>)}</figure>}
      <div className="wide-table"><table className="grid answer">
        <thead><tr>{a.columns.map((c, i) => <th key={i} scope="col" className={numeric[i] ? "num" : ""}>{c}</th>)}{run >= 0 && <th><span className="sr">Trace</span></th>}</tr></thead>
        <tbody>{a.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j} className={numeric[j] ? "num" : ""}>{say(v, a.columns[j]!)}</td>)}{run >= 0 && <td><button className="link" onClick={() => void toTrace(r)}>Trace</button></td>}</tr>)}</tbody>
      </table></div>
    </>
  );
}
