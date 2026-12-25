// The owner's path on the real lab: its server, its workers, its bank. A kill here is a real SIGKILL.
// Whether money moved is asked of the bank's own rows, never of the screen.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { chromium, type Browser, type Page } from "playwright-core";
import { startLab } from "./lab.ts";

let lab: Awaited<ReturnType<typeof startLab>>, browser: Browser, base: string;
before(async () => { lab = await startLab(); base = lab.url; browser = await chromium.launch({ channel: "chrome" }); });
after(async () => { await browser?.close(); await lab?.close(); });

const get = async (path: string) => (await fetch(base + path)).json();
const hash = (p: Page, k: string) => new URLSearchParams(new URL(p.url()).hash.slice(1)).get(k);
const alive = (pid: number) => { try { process.kill(pid, 0); return true; } catch { return false; } };
const until = async (what: string, ok: () => Promise<boolean>, seconds = 25) => {
  for (const end = Date.now() + seconds * 1000; Date.now() < end; ) { if (await ok()) return; await new Promise((r) => setTimeout(r, 60)); }
  assert.fail(`never happened: ${what}`);
};
type Payment = { reference: string; amount: number };
const paid = async (session: string) => ((await get(`/api/world?session=${session}`)) as { bank: { payments: Payment[] } }).bank.payments.map((p) => p.reference).sort();
type Row = { state: string; step: number; worker: { id: string; pid: number; state: string } | null };

// Opens a lesson from the first page. Another lesson may still be at work: all share one clock, so the app asks.
async function open(name: RegExp) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } }), problems: string[] = [];
  page.setDefaultTimeout(20000);
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
  await page.goto(base);
  await page.getByRole("button", { name }).last().click();
  const stop = page.locator("dialog").getByRole("button", { name: /^Stop/ });
  await until("the lesson is open", async () => { if (await stop.count()) await stop.click(); return !!hash(page, "s"); });
  const s = hash(page, "s")!, run = ((await get(`/api/sessions/${s}`)) as { runs: { id: string }[] }).runs[0]!.id;
  return { page, problems, s, row: async () => (await get(`/api/runs/${run}`)) as Row, run };
}
const line = (page: Page, text: string | RegExp) => page.locator(".steps .s", { hasText: text });
const broken = async (page: Page, what: RegExp, how?: RegExp) => { await page.getByRole("button", { name: /^Break something/ }).click(); await page.getByRole("button", { name: what }).click(); if (how) await page.getByRole("button", { name: how }).click(); };

test("lesson 1: step, read what it saw, kill, approve, clone", async () => {
  const { page, problems, s, row, run } = await open(/closes a month|One month|First run|One run/i);

  // One step, and the exact text the model was given in it.
  await page.getByRole("button", { name: "One step" }).click();
  await line(page, "Started with the mail").click();
  await page.getByRole("tab", { name: /What it saw/ }).click();
  await page.getByRole("button", { name: /^Rules and tools/ }).click();
  await page.getByRole("button", { name: /^Its rules/ }).click();
  const detail = (await get(`/api/runs/${run}/steps/1`)) as { context: { blocks: { layer: string; text_ref: string }[] } };
  const text = await (await fetch(`${base}/api/blobs/${detail.context.blocks.find((b) => b.layer === "rules")!.text_ref}`)).text();
  await page.locator("pre", { hasText: text.split("\n").find((l) => l.trim().length > 12)!.trim() }).first().waitFor();
  await page.keyboard.press("Escape");

  // Kill it in the middle of the work. Another worker goes on from the journal.
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await until("a first payment", async () => (await paid(s)).length > 0);
  const before = (await row()).worker!;
  assert.ok(alive(before.pid));
  await broken(page, /^Kill the worker/);
  await until("the process is gone", async () => !alive(before.pid));
  await line(page, "The worker was killed").waitFor();
  await line(page, "A new worker took over").waitFor();
  const ask = page.getByRole("article", { name: "It asks you" });
  await ask.getByText("£640.00", { exact: true }).waitFor();
  assert.deepEqual(await paid(s), ["INV-201", "INV-202", "INV-203", "INV-204"], "each paid one time, and the big one not yet");

  await ask.getByRole("button", { name: "Approve" }).click();
  await until("the run is done", async () => (await row()).state === "done", 60);
  assert.deepEqual(await paid(s), ["INV-201", "INV-202", "INV-203", "INV-204", "INV-205", "INV-206"]);
  await page.locator(".who .pill", { hasText: "Done" }).waitFor();

  // A payment in the shop leads to the step that made it, and from there to another life of the run.
  await page.getByRole("tab", { name: /^Shop/ }).click();
  assert.equal(await page.getByText(/twice|2 times/).count(), 0);
  await page.locator('[data-row^="bank/"]', { hasText: "INV-205" }).getByRole("button").click();
  await until("the payment opens its step", async () => Number(hash(page, "step")) > 13);
  await page.getByRole("tab", { name: /What it saw/ }).click();
  await page.getByRole("button", { name: /^Exact facts/ }).click();
  await page.getByRole("button", { name: /^Copied by code/ }).click();
  await page.getByRole("button", { name: /without/ }).click();
  await until("the copy is its own session", async () => hash(page, "s") !== s);
  await page.getByText(/first difference|No difference|same so far/i).first().waitFor();
  assert.equal((await paid(s)).length, 6, "the copy pays from its own bank");
  assert.deepEqual(problems, []);
  await page.close();
});

test("lesson 13: a file changes, the bot is told with the next message, and stops promising", async () => {
  const { page, problems, s } = await open(/A bot with a home/);
  const texts = async () => ((await get(`/api/world?session=${s}`)) as { texts: { body: string }[] }).texts.map((t) => t.body);
  await page.locator(".hint").click();
  await until("a first promise", async () => (await texts()).some((t) => /Tuesday/.test(t)));
  assert.equal(await page.locator(".hint").count(), 0, "one press is one message");
  await page.getByRole("tab", { name: /^Home/ }).click();
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  const box = page.getByRole("textbox", { name: /SOUL\.md/ });
  await box.fill(`${(await box.inputValue()).trimEnd()}\nNever promise a delivery date.\n`);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await page.getByText("The model still has the old copy.").waitFor();
  await page.getByRole("tab", { name: /^Chat/ }).click();
  await page.locator(".hint", { hasText: "wrapping paper" }).click();
  await until("a second answer", async () => (await texts()).length === 2);
  assert.doesNotMatch((await texts())[1]!, /Tuesday/);
  assert.deepEqual(problems, []);
  await page.close();
});

test("lesson 16: cases, a change that passes the gate, half of the new runs, and back", async () => {
  const { page, problems, s } = await open(/Getting better|better/i);
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await until("the month of jobs is over", async () => ((await get(`/api/sessions/${s}`)) as { runs: { state: string }[] }).runs.every((r) => ["done", "failed", "cancelled"].includes(r.state)), 75);
  await page.getByRole("button", { name: "Find what went wrong" }).click();
  await page.getByRole("button", { name: "Keep all of these as cases" }).click();
  await page.getByRole("button", { name: "Now try a change" }).click();
  await page.getByRole("button", { name: /^Look before saying done/ }).click();
  await page.getByText("It may ship.").waitFor();
  await page.getByRole("button", { name: "Use it for half of the new jobs" }).click();
  type V = { versions: { version: string; state: string; runs: number; share: number }[] };
  const view = async () => (await get(`/api/improve?session=${s}`)) as V;
  await until("new jobs ran with it", async () => (await view()).versions.some((v) => v.state === "canary" && v.runs > 0));
  await page.getByRole("button", { name: "Take it back" }).click();
  await until("the old version has all new jobs again", async () => (await view()).versions.find((v) => v.version === "v1")!.share === 1);
  assert.deepEqual(problems, []);
  await page.close();
});
