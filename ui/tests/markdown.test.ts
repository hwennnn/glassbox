import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { test } from "node:test";
import { parseInline, parsePage, place, quotedLines, quotesOf, target, type Block } from "../src/lib/markdown.ts";
import { PAGE, SOURCE } from "../fixtures/extras.ts";

const root = new URL("../../", import.meta.url);
const read = (path: string) => readFileSync(new URL(path, root), "utf8");

test("a link leads to the web, to a page or a source file, or nowhere", () => {
  const from = "docs/lessons/03-x.md";
  assert.deepEqual(target(from, "https://example.com/a"), { web: "https://example.com/a" });
  assert.deepEqual(target(from, "../../lab/ops.py#L3"), { file: "lab/ops.py" });
  assert.deepEqual(target(from, "02-y.md"), { file: "docs/lessons/02-y.md" });
  for (const bad of ["javascript:alert(1)", "data:text/html,x", "JavaScript:alert(1)", "/etc/passwd", "../../data/lab.db", "../../../../x.md", "#here"]) assert.equal(target(from, bad), null, bad);
});

test("the author's comments never show, and a tag stays text", () => {
  const all = JSON.stringify(parsePage(PAGE));
  assert.doesNotMatch(all, /only the author sees|<!--/);
  assert.match(all, /<img src=x/);
});

test("the quoted lines are found in the source, with the left-out ones left out", () => {
  const [quote] = quotesOf(parsePage(PAGE), "lab/ops.py");
  assert.deepEqual(quotedLines(SOURCE.split("\n"), quote!), [5, 6, 8]);
});

test("a place in a page is a step and one of its four parts", () => {
  assert.deepEqual(place("Step 3, What happened"), { step: 3, part: "happened" });
  assert.equal(place("Step 3"), null);
});

test("every real lesson page is understood, and every quote is found", () => {
  const files = readdirSync(new URL("docs/lessons/", root)).filter((f) => f.endsWith(".md")).map((f) => `docs/lessons/${f}`);
  assert.ok(files.length >= 12);
  const flat = (bs: Block[]): Block[] => bs.flatMap((b) => (b.kind === "details" ? [b, ...flat(b.body)] : [b]));
  for (const f of files) {
    const blocks = flat(parsePage(read(f)));
    for (const b of blocks) {
      if (b.kind === "text") {
        assert.doesNotMatch(b.text, /^(#|```|\||<)/, `${f}: ${b.text.slice(0, 60)}`);
        for (const s of parseInline(b.text)) if (s.kind === "link") assert.ok(target(f, s.to), `${f}: ${s.to}`);
      }
      if (b.kind === "code" && b.quote) assert.ok(quotedLines(read(b.quote.file).split("\n"), b.quote).length >= b.quote.lines.filter((l) => l.trim() && l.trim() !== "...").length, `${f}: ${b.quote.name}`);
    }
  }
});
