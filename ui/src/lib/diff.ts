// A plain line diff (longest common subsequence). Prompts blocks are short, so the simple table is enough.
export type Line = { op: "same" | "add" | "del"; text: string };
export function diffLines(before: string, after: string): Line[] {
  const a = before.split("\n"), b = after.split("\n");
  if (a.length * b.length > 4_000_000) return [...a.map((text) => ({ op: "del" as const, text })), ...b.map((text) => ({ op: "add" as const, text }))];
  const w = b.length + 1;
  const t = new Uint32Array((a.length + 1) * w);
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--) t[i * w + j] = a[i] === b[j] ? t[(i + 1) * w + j + 1]! + 1 : Math.max(t[(i + 1) * w + j]!, t[i * w + j + 1]!);
  const out: Line[] = [];
  let i = 0, j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) { out.push({ op: "same", text: a[i]! }); i++; j++; }
    else if (j >= b.length || (i < a.length && t[(i + 1) * w + j]! >= t[i * w + j + 1]!)) out.push({ op: "del", text: a[i++]! });
    else out.push({ op: "add", text: b[j++]! });
  }
  return out;
}

// The same diff as two columns. Lines taken away stand beside the lines that came for them; null is a hole.
export function pairs(lines: Line[]): [string | null, string | null][] {
  const out: [string | null, string | null][] = [];
  let gone: string[] = [], came: string[] = [];
  const flush = () => { for (let i = 0; i < Math.max(gone.length, came.length); i++) out.push([gone[i] ?? null, came[i] ?? null]); gone = []; came = []; };
  for (const l of lines) if (l.op === "del") gone.push(l.text); else if (l.op === "add") came.push(l.text); else { flush(); out.push([l.text, l.text]); }
  flush();
  return out;
}
