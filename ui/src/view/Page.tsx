import { Fragment, useEffect, useMemo, useRef } from "react";
import { api } from "../api/client.ts";
import { useLoad } from "../lib/hooks.ts";
import { parseInline, parsePage, place, quotedLines, quotesOf, target, type Block } from "../lib/markdown.ts";
import { Empty, Failed, Id } from "./bits.tsx";
import { useLab } from "./context.ts";

// A lesson page, or a source file with the lines the page quotes. It stands beside the trace, so a place
// that the page names can be opened while the page stays.
export function Page() {
  const { route, go } = useLab();
  const path = route.doc!;
  const text = useLoad(path, 0, () => api.source(path));
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { box.current?.scrollTo(0, 0); }, [path]);
  const from = path.endsWith(".md") ? null : route.page;
  return (
    <section className="page" aria-label={path}>
      <header>
        {from && <button className="textb" onClick={() => go({ doc: from, page: undefined, q: undefined })}>Back to the page</button>}
        <Id>{path}</Id><span className="grow" />
        <button onClick={() => go({ doc: undefined, page: undefined, q: undefined })}>Close the page</button>
      </header>
      <div className="page-body" ref={box} tabIndex={0}>
        {text.error ? (/no page/.test(text.error) ? <Empty title="This page is not written yet." /> : <Failed what="The page" error={text.error} retry={text.reload} />)
          : text.data === null ? <Empty title="Reading the page…" busy /> : path.endsWith(".md") ? <Markdown path={path} text={text.data} /> : <Source path={path} text={text.data} page={from ?? null} />}
      </div>
    </section>
  );
}

function Markdown({ path, text }: { path: string; text: string }) {
  const blocks = useMemo(() => parsePage(text), [text]);
  return <article className="md">{blocks.map((b, i) => <Part key={i} b={b} path={path} />)}</article>;
}
function Part({ b, path }: { b: Block; path: string }) {
  const { go } = useLab();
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
      return <figure>{q && <figcaption><button className="textb" onClick={() => go({ doc: q.file, page: path, q: q.name })}>{q.file}</button> {q.name}</figcaption>}<pre tabIndex={0}>{b.text}</pre></figure>;
    }
  }
}
function Words({ text, path }: { text: string; path: string }) {
  const { go, lesson, run, openStep } = useLab();
  return <>{parseInline(text).map((s, i) => {
    if (s.kind === "code") return <code key={i}>{s.text}</code>;
    if (s.kind === "em") return <em key={i}>{s.text}</em>;
    if (s.kind === "strong") {
      const at = place(s.text);
      // Only on the page of the lesson that is open, and only when the run has come that far.
      const here = at && lesson?.page === path && run?.steps.some((x) => x.step === at.step);
      return here ? <button key={i} className="textb strong" onClick={() => openStep(run!.run.id, at.step, at.tab)}>{s.text}</button> : <strong key={i}>{parseInline(s.text).map((x, j) => (x.kind === "code" ? <code key={j}>{x.text}</code> : <Fragment key={j}>{x.text}</Fragment>))}</strong>;
    }
    if (s.kind === "link") {
      const to = target(path, s.to);
      const label = s.text.replaceAll("`", "");
      if (to && "web" in to) return <a key={i} href={to.web} target="_blank" rel="noreferrer noopener">{label}</a>;
      if (to) return <button key={i} className="textb" onClick={() => go({ doc: to.file, page: path, q: undefined })}>{label}</button>;
      return <Fragment key={i}>{label}</Fragment>;
    }
    return <Fragment key={i}>{s.text}</Fragment>;
  })}</>;
}
// A sequence diagram, read from its text: who sends what to whom. A drawing library would be larger than this app.
function Sequence({ text }: { text: string }) {
  const lines = text.split("\n").map((l) => l.trim());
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
      <p className="dim">{marked.size > 0 ? `The marked lines are the ones the lesson page quotes.` : page && lesson.data ? "The lesson page quotes no lines of this file." : ""}</p>
      <pre className="source" ref={box} tabIndex={0}>{lines.map((l, i) => <span key={i} className={marked.has(i + 1) ? "marked" : ""}><i aria-hidden="true">{i + 1}</i>{l || " "}{"\n"}</span>)}</pre>
    </>
  );
}
