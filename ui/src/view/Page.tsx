import { createContext, Fragment, useContext, useEffect, useMemo, useRef } from "react";
import { api } from "../api/client.ts";
import { useLoad } from "../lib/hooks.ts";
import { parseInline, parsePage, place, quotedLines, quotesOf, target, type Block } from "../lib/markdown.ts";
import { Empty, Failed, Sheet } from "./bits.tsx";
import { useLab } from "./context.ts";

// A lesson page, or a source file with the lines the page quotes. It stands beside the trace, so a place
// that the page names can be opened while the page stays.
type To = { doc: string; page?: string; q?: string };
export function Page() {
  // After it closes, the keyboard is back where it was.
  useEffect(() => { const from = document.activeElement as HTMLElement | null; return () => { requestAnimationFrame(() => { if (document.activeElement === document.body && from?.isConnected) from.focus({ preventScroll: true }); }); }; }, []);
  const { route, go } = useLab();
  const path = route.doc!;
  const from = path.endsWith(".md") ? null : route.page;
  return (
    <Sheet title={path.endsWith(".md") ? "" : path} close={() => go({ doc: undefined, page: undefined, q: undefined })} back={from && <button className="btn line" onClick={() => go({ doc: from, page: undefined, q: undefined })}>← Back to the page</button>}>
      <Reader path={path} go={(to) => go({ page: undefined, q: undefined, ...to })} />
    </Sheet>
  );
}
const Turn = createContext<(to: To) => void>(() => {});
// The page itself. It stands in the side sheet and in the guide, so the place around it says where a link goes.
export function Reader({ path, go }: { path: string; go: (to: To) => void }) {
  const { route } = useLab();
  const text = useLoad(path, 0, () => api.source(path));
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { box.current?.scrollTo(0, 0); }, [path]);
  const from = path.endsWith(".md") ? null : route.page;
  const body = text.error ? (/no page/.test(text.error) ? <Empty title="This page is not written yet." /> : <Failed what="The page" error={text.error} retry={text.reload} />)
    : text.data === null ? <Empty title="Reading the page…" busy /> : path.endsWith(".md") ? <Markdown path={path} text={text.data} /> : <Source path={path} text={text.data} page={from ?? null} />;
  return <Turn value={go}><div className="page-body" ref={box} tabIndex={0}>{body}</div></Turn>;
}

function Markdown({ path, text }: { path: string; text: string }) {
  const blocks = useMemo(() => parsePage(text), [text]);
  return <article className="md">{blocks.map((b, i) => <Part key={i} b={b} path={path} />)}</article>;
}
function Part({ b, path }: { b: Block; path: string }) {
  const go = useContext(Turn);
  const words = (t: string) => <Words text={t} path={path} />;
  switch (b.kind) {
    case "heading": { const H = `h${Math.min(b.level + 1, 6)}` as "h2"; return <H>{words(b.text)}</H>; }
    case "text": return <p>{words(b.text)}</p>;
    case "list": { const L = b.ordered ? "ol" : "ul"; return <L>{b.items.map((t, i) => <li key={i}>{words(t)}</li>)}</L>; }
    case "table": return <div className="wide-table"><table><thead><tr>{b.rows[0]!.map((c, i) => <th key={i}>{words(c)}</th>)}</tr></thead><tbody>{b.rows.slice(1).map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{words(c)}</td>)}</tr>)}</tbody></table></div>;
    case "details": return <details><summary>{words(b.summary)}</summary>{b.body.map((x, i) => <Part key={i} b={x} path={path} />)}</details>;
    case "code": {
      if (b.lang === "mermaid") return <Sequence text={b.text} />;
      const q = b.quote;
      return <figure>{q && <figcaption><button className="link" onClick={() => go({ doc: q.file, page: path, q: q.name })}>{q.file}</button> {q.name}</figcaption>}<pre tabIndex={0}>{b.text}</pre></figure>;
    }
  }
}
function Words({ text, path }: { text: string; path: string }) {
  const { lesson, run, openStep } = useLab();
  const go = useContext(Turn);
  return <>{parseInline(text).map((s, i) => {
    if (s.kind === "code") return <code key={i}>{s.text}</code>;
    if (s.kind === "em") return <em key={i}>{s.text}</em>;
    if (s.kind === "strong") {
      const at = place(s.text);
      // Only on the page of the lesson that is open, and only when the run has come that far.
      const here = at && lesson?.page === path && run?.steps.some((x) => x.step === at.step);
      return here ? <button key={i} className="link strong" onClick={() => openStep(run!.run.id, at.step, at.part)}>{s.text}</button> : <strong key={i}>{parseInline(s.text).map((x, j) => (x.kind === "code" ? <code key={j}>{x.text}</code> : <Fragment key={j}>{x.text}</Fragment>))}</strong>;
    }
    if (s.kind === "link") {
      const to = target(path, s.to);
      const label = s.text.replaceAll("`", "");
      if (to && "web" in to) return <a key={i} href={to.web} target="_blank" rel="noreferrer noopener">{label}</a>;
      if (to) return <button key={i} className="link" onClick={() => go({ doc: to.file, page: path, q: undefined })}>{label}</button>;
      return <Fragment key={i}>{label}</Fragment>;
    }
    return <Fragment key={i}>{s.text}</Fragment>;
  })}</>;
}
// A sequence diagram, read from its text: who sends what to whom. A drawing library would be larger than this app.
function Sequence({ text }: { text: string }) {
  const lines = text.split("\n").map((l) => l.trim());
  if (lines[0]?.startsWith("flowchart")) return <Flow lines={lines.slice(1)} />;
  if (lines[0] !== "sequenceDiagram") return <pre tabIndex={0}>{text}</pre>;
  const names = new Map(lines.flatMap((l) => { const m = /^participant (\w+)(?: as (.*))?/.exec(l); return m ? [[m[1]!, m[2] ?? m[1]!] as const] : []; }));
  const who = (id: string) => (names.get(id) ?? id).replace(/ \(.*/, "");
  return (
    <table className="sequence"><thead><tr><th>From</th><th>To</th><th>What</th></tr></thead><tbody>{lines.map((l, i) => {
      const send = /^(\w+)\s*-+>>?\+?-?\s*(\w+):\s*(.*)/.exec(l), note = /^Note [^:]*:\s*(.*)/.exec(l);
      if (note) return <tr key={i}><td colSpan={3}><b>{note[1]}</b></td></tr>;
      return send && <tr key={i}><td>{who(send[1]!)}</td><td>{send[1] === send[2] ? "itself" : who(send[2]!)}</td><td>{send[3]}</td></tr>;
    })}</tbody></table>
  );
}
// A flow drawn with arrows, as one line for each arrow. A name stands in full where it is first used.
function Flow({ lines }: { lines: string[] }) {
  const names = new Map<string, string>();
  const name = (s: string) => { const m = /^(\w+)[[({]*([^\])}]*)/.exec(s.trim()); if (!m) return s; if (m[2]) names.set(m[1]!, m[2].replaceAll('"', "")); return names.get(m[1]!) ?? m[1]!; };
  const rows = lines.flatMap((l) => { const m = /^(.*?)\s*--(?:\s*"?(.*?)"?\s*--)?>\s*(.*)$/.exec(l); return m ? [[name(m[1]!), name(m[3]!), m[2] ?? ""] as const] : []; });
  return <table className="sequence"><thead><tr><th>From</th><th>To</th><th>How</th></tr></thead><tbody>{rows.map((r, i) => <tr key={i}>{r.map((x, j) => <td key={j}>{x}</td>)}</tr>)}</tbody></table>;
}

function Source({ path, text, page }: { path: string; text: string; page: string | null }) {
  const { route } = useLab();
  const lesson = useLoad(page, 0, () => api.source(page!));
  const lines = useMemo(() => text.replace(/\n$/, "").split("\n"), [text]);
  const quotes = useMemo(() => (lesson.data ? quotesOf(parsePage(lesson.data), path) : []), [lesson.data, path]);
  const marked = useMemo(() => new Set(quotes.flatMap((q) => quotedLines(lines, q))), [quotes, lines]);
  const first = useMemo(() => { const q = quotes.find((x) => x.name === route.q) ?? quotes[0]; return q ? quotedLines(lines, q)[0] : undefined; }, [quotes, lines, route.q]);
  const box = useRef<HTMLPreElement>(null);
  useEffect(() => { if (first) box.current?.children[first - 1]?.scrollIntoView({ block: "center" }); }, [first]);
  return (
    <>
      <p className="soft">{marked.size > 0 ? `The marked lines are the ones the lesson page quotes.` : page && lesson.data ? "The lesson page quotes no lines of this file." : ""}</p>
      <pre className="source" ref={box} tabIndex={0}>{lines.map((l, i) => <span key={i} className={marked.has(i + 1) ? "marked" : ""}><i aria-hidden="true">{i + 1}</i>{l || " "}{"\n"}</span>)}</pre>
    </>
  );
}
