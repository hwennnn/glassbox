// The part of Markdown that the lesson pages use, as data. The view turns it into elements one by one, so
// nothing in a page can become HTML of its own: a tag we do not know stays text.
export type Quote = { file: string; name: string; lines: string[] };
export type Block =
  | { kind: "heading"; level: number; text: string }
  | { kind: "text"; text: string }
  | { kind: "list"; ordered: boolean; items: string[] }
  | { kind: "code"; lang: string; text: string; quote: Quote | null }
  | { kind: "table"; rows: string[][] }
  | { kind: "details"; summary: string; body: Block[] };

const LIST = /^\s*([-*]|\d+\.)\s+/;
export function parsePage(source: string): Block[] {
  const lines = source.replace(/\r/g, "").split("\n");
  const out: Block[] = [];
  let marker: string[] | null = null; // the comment above a quoted block says where the quote is from
  let i = 0;
  while (i < lines.length) {
    const line = lines[i]!;
    const comment = /^\s*<!--(.*?)-->\s*$/.exec(line);
    if (comment) { marker = comment[1]!.trim().split(/\s+/); i++; continue; }
    if (/^\s*<!--/.test(line)) { while (i < lines.length && !lines[i]!.includes("-->")) i++; i++; continue; }
    if (!line.trim()) { i++; continue; }
    const fence = /^\s*```(\w*)/.exec(line);
    if (fence) {
      const body: string[] = [];
      for (i++; i < lines.length && !/^\s*```\s*$/.test(lines[i]!); i++) body.push(lines[i]!);
      i++;
      const from = marker?.[0] === "code" && marker[1] ? { file: marker[1], name: marker[2] ?? "", lines: body } : null;
      out.push({ kind: "code", lang: fence[1]!, text: body.join("\n"), quote: from });
      marker = null;
      continue;
    }
    marker = null;
    const heading = /^(#{1,6})\s+(.*)/.exec(line);
    if (heading) { out.push({ kind: "heading", level: heading[1]!.length, text: heading[2]! }); i++; continue; }
    const details = /^\s*<details>\s*<summary>(.*?)<\/summary>/.exec(line);
    if (details) {
      const body: string[] = [];
      for (i++; i < lines.length && !/^\s*<\/details>/.test(lines[i]!); i++) body.push(lines[i]!);
      i++;
      out.push({ kind: "details", summary: details[1]!, body: parsePage(body.join("\n")) });
      continue;
    }
    if (/^\s*\|/.test(line)) {
      const rows: string[][] = [];
      for (; i < lines.length && /^\s*\|/.test(lines[i]!); i++) {
        const cells = lines[i]!.trim().replace(/^\||\|$/g, "").split(/(?<!\\)\|/).map((c) => c.trim().replaceAll("\\|", "|"));
        if (!cells.every((c) => /^:?-+:?$/.test(c))) rows.push(cells);
      }
      out.push({ kind: "table", rows });
      continue;
    }
    if (LIST.test(line)) {
      const items: string[] = [];
      const ordered = /^\s*\d/.test(line);
      for (; i < lines.length && lines[i]!.trim(); i++) {
        if (LIST.test(lines[i]!)) items.push(lines[i]!.replace(LIST, ""));
        else items[items.length - 1] += ` ${lines[i]!.trim()}`;
      }
      out.push({ kind: "list", ordered, items });
      continue;
    }
    const text: string[] = [];
    for (; i < lines.length && lines[i]!.trim() && !/^\s*(```|#{1,6}\s|\||<!--|<\/?details|([-*]|\d+\.)\s)/.test(lines[i]!); i++) text.push(lines[i]!.trim());
    if (!text.length) text.push(lines[i++]!.trim()); // a line we do not know is shown as it is
    out.push({ kind: "text", text: text.join(" ") });
  }
  return out;
}
export const quotesOf = (page: Block[], file: string): Quote[] =>
  page.flatMap((b) => (b.kind === "details" ? quotesOf(b.body, file) : b.kind === "code" && b.quote?.file === file ? [b.quote] : []));

// The numbers of the source lines that a page quotes. A line with only "..." leaves some out, and the
// margin may differ, as in tests/test_docs.py.
export function quotedLines(source: string[], quote: Quote): number[] {
  const out: number[] = [];
  let piece: string[] = [];
  const name = quote.name.split(".").at(-1)!;
  let start = Math.max(0, source.findIndex((l) => new RegExp(`^\\s*(async def|def|class) ${name.replace(/\W/g, "")}\\b`).test(l)));
  const close = () => {
    if (!piece.length) return;
    for (let at = start; at + piece.length <= source.length; at++) {
      if (piece.every((l, k) => l.trim() === source[at + k]!.trim())) {
        for (let k = 0; k < piece.length; k++) out.push(at + k + 1);
        start = at + piece.length;
        break;
      }
    }
    piece = [];
  };
  for (const l of quote.lines) if (l.trim() === "...") close(); else piece.push(l);
  close();
  return out;
}

export type Span = { kind: "text" | "code" | "strong" | "em"; text: string } | { kind: "link"; text: string; to: string };
const INLINE = /`([^`]+)`|\*\*(.+?)\*\*|\*([^*\s][^*]*)\*|\[([^\]]+)\]\(([^)\s]+)\)/g;
export function parseInline(text: string): Span[] {
  const out: Span[] = [];
  let last = 0;
  for (const m of text.matchAll(INLINE)) {
    if (m.index > last) out.push({ kind: "text", text: text.slice(last, m.index) });
    if (m[1] !== undefined) out.push({ kind: "code", text: m[1] });
    else if (m[2] !== undefined) out.push({ kind: "strong", text: m[2] });
    else if (m[3] !== undefined) out.push({ kind: "em", text: m[3] });
    else out.push({ kind: "link", text: m[4]!, to: m[5]! });
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push({ kind: "text", text: text.slice(last) });
  return out;
}
// Where a link goes: out to the web, to another page or file of this repo, or nowhere.
export function target(from: string, to: string): { web: string } | { file: string } | null {
  if (/^https?:\/\//.test(to)) return { web: to };
  if (/^[a-z][a-z0-9+.-]*:|^\/|^#/i.test(to)) return null;
  const parts = from.split("/").slice(0, -1);
  for (const p of to.split("#")[0]!.split("/")) if (p === "..") parts.pop(); else if (p && p !== ".") parts.push(p);
  const file = parts.join("/");
  return /^(docs|lab)\/.+\.(md|py|sql)$/.test(file) ? { file } : null;
}
// "Step 3, Actions" in a page is a place in the trace.
// The pages use shorter names for the four parts of a step.
const PARTS: Record<string, "saw" | "chose" | "happened" | "saved"> = { "what it saw": "saw", context: "saw", "what it chose": "chose", why: "chose", "what happened": "happened", actions: "happened", "what was saved": "saved", saved: "saved", learn: "saw" };
export function place(text: string): { step: number; part: "saw" | "chose" | "happened" | "saved" } | null {
  const m = /^step (\d+), ([a-z ]+?)\.?$/i.exec(text.trim());
  const part = m && PARTS[m[2]!.toLowerCase()];
  return part ? { step: Number(m[1]), part } : null;
}
