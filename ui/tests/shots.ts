// Plays lessons on the real lab and takes pictures of the main screens in both themes, for looking at.
// Not a test. `node tests/shots.ts 3 11` takes only pictures of lessons 3 and 11.
import { mkdirSync } from "node:fs";
import { chromium } from "playwright-core";
import { startLab } from "./lab.ts";

const out = new URL("../shots/", import.meta.url).pathname;
mkdirSync(out, { recursive: true });
const only = process.argv.slice(2).map(Number);
const lab = await startLab();
const call = async (p: string, body?: unknown) => (await fetch(lab.url + p, body ? { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) } : undefined)).json();
type Run = { id: string; state: string; agent: string; steps: { step: number; title: string; badges: string[] }[]; approvals: { id: string; state: string; kind: string; args_hash: string }[] };
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const browser = await chromium.launch({ channel: "chrome" });

// Plays until nothing moves, with a yes to the first `yes` questions.
async function play(lesson: number, variant: number, yes: number, seconds: number) {
  const made = (await call("/api/sessions", { lesson, variant })) as { session_id: string; run_ids: string[] };
  for (const end = Date.now() + seconds * 1000; Date.now() < end; await wait(300)) {
    const runs = (await Promise.all(made.run_ids.map((r) => call(`/api/runs/${r}`)))) as Run[];
    if (runs.every((r) => ["done", "failed"].includes(r.state))) break;
    const open = runs.flatMap((r) => r.approvals).find((a) => a.state === "open" && a.kind === "action");
    if (open && yes-- > 0) await call(`/api/approvals/${open.id}`, { decision: "approve", args_hash: open.args_hash });
    else if (runs.some((r) => r.state === "needs_you")) break;
  }
  return { s: made.session_id, run: made.run_ids[0]!, detail: (await call(`/api/runs/${made.run_ids[0]}`)) as Run };
}
const stepWith = (d: Run, badge: RegExp) => (d.steps.find((s) => s.badges.some((b) => badge.test(b))) ?? d.steps.at(-1))?.step ?? 1;
async function shot(name: string, hash: string, w = 1600, before?: (p: import("playwright-core").Page) => Promise<unknown>) {
  for (const theme of ["light", "dark"] as const) {
    const page = await browser.newPage({ viewport: { width: w, height: w < 1000 ? 900 : w === 1280 ? 800 : 1000 }, colorScheme: theme });
    page.setDefaultTimeout(4000);
    page.on("console", (m) => m.type() === "error" && console.log(name, theme, m.text()));
    page.on("pageerror", (e) => console.log(name, theme, e.message));
    await page.goto(`${lab.url}/#${hash}`);
    await wait(500);
    await before?.(page).catch((e: Error) => console.log(name, theme, e.message.split("\n")[0]));
    await wait(150);
    await page.screenshot({ path: `${out}${name}-${theme}.png` });
    await page.close();
  }
}
const want = (n: number) => !only.length || only.includes(n);
const jobs: [number, () => Promise<unknown>][] = [
  [0, () => shot("00-lessons", "")],
  [1, async () => {
    const { s, run, detail } = await play(1, 0, 0, 30), at = `s=${s}&run=${run}&v=0`, c = stepWith(detail, /compacted/);
    await shot("01-approval", at);
    await shot("01-context", `${at}&step=${c}&tab=context`, 1600, (p) => p.locator(".block").nth(1).click());
    await shot("01-context-1280", `${at}&step=${c - 1}&tab=context`, 1280);
    await shot("01-why", `${at}&step=${c}&tab=why`);
    await shot("01-guards", at, 1280, (p) => p.getByRole("button", { name: /^Guards/ }).click());
    await shot("01-narrow", at, 900);
  }],
  [2, async () => { const { s, run, detail } = await play(2, 0, 1, 25); await shot("02-crash", `s=${s}&run=${run}&v=0&step=${stepWith(detail, /crash/)}&tab=phases`); }],
  [3, async () => {
    const { s, run, detail } = await play(3, 0, 1, 25); await shot("03-paid-twice", `s=${s}&run=${run}&v=0&step=${stepWith(detail, /reconciled/)}&tab=actions`);
  }],
  [12, async () => { const { s, run } = await play(12, 1, 1, 25); await shot("12-two-runs", `s=${s}&run=${run}&v=1`); }],
  [13, async () => {
    const { s, run } = await play(13, 1, 0, 1);
    for (const t of ["When will the book boxes come?"]) { await call("/api/messages", { session: s, to: run, text: t }); await wait(4000); }
    const file = ((await call(`/api/bot/pip?session=${s}`)) as { files: { path: string; text: string }[] }).files.find((f) => f.path === "SOUL.md")!;
    await fetch(`${lab.url}/api/bot/pip/files`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ session: s, path: file.path, text: `${file.text.trimEnd()}\n- Never promise a delivery date.\n` }) });
    await shot("13-bot", `s=${s}&run=${run}&v=1&view=bot`);
    await shot("13-bot-1280", `s=${s}&run=${run}&v=1&view=bot`, 1280);
  }],
  [16, async () => {
    const { s, run } = await play(16, 1, 0, 1);
    await wait(28000);
    const q = `?session=${s}`, found = (await call(`/api/improve/scan${q}`, { session: s })) as { clusters: { id: string }[] };
    for (const c of found.clusters) await call("/api/improve/cases", { session: s, cluster_id: c.id });
    for (const preset of ["just_finish", "four_orders", "read_back"]) {
      const v = (await call("/api/improve/candidates", { session: s, preset })) as { candidates: { id: string }[] };
      await call("/api/improve/gate", { session: s, candidate_id: v.candidates.at(-1)!.id });
    }
    await shot("16-improve", `s=${s}&run=${run}&v=1&view=improve`);
    await shot("16-many-runs", `s=${s}&run=${run}&v=1`);
  }],
];
// Sessions do not touch each other, so the lessons can play side by side.
try { await Promise.all(jobs.filter(([n]) => want(n)).map(([, f]) => f())); } finally { await browser.close(); await lab.close(); }
console.log(out);
