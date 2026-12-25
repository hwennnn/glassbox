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

test("lesson 1: step, read a context, kill, resume, approve, fork", async () => {
  const problems: string[] = [];
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.setDefaultTimeout(20000);
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
  await page.goto(base);
  await page.getByRole("button", { name: /First run/ }).click();
  await page.getByText("Nothing has run yet.").waitFor();
  const s = hash(page, "s")!;
  const run = ((await get(`/api/sessions/${s}`)) as { runs: { id: string }[] }).runs[0]!.id;
  const row = async () => (await get(`/api/runs/${run}`)) as { state: string; step: number; worker: { id: string; pid: number } | null };

  // One step, and what the model was given in it.
  await page.getByRole("button", { name: "Next step" }).click();
  const first = page.locator(".step", { hasText: "I start with the mail" });
  await first.click();
  await page.getByRole("tab", { name: /Context/ }).click();
  const detail = (await get(`/api/runs/${run}/steps/1`)) as { context: { blocks: { title: string; text_ref: string }[] } };
  const block = detail.context.blocks[0]!;
  await page.locator(".block", { hasText: block.title }).first().click();
  const text = await (await fetch(`${base}/api/blobs/${block.text_ref}`)).text();
  await page.locator("pre", { hasText: text.split("\n").find((l) => l.trim().length > 12)!.trim() }).first().waitFor();
  await page.keyboard.press("Escape");

  // Kill it in the middle of the work. Another worker goes on from the journal.
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await until("a first payment", async () => (await paid(s)).length > 0);
  const before = (await row()).worker!;
  assert.ok(alive(before.pid));
  await page.getByRole("button", { name: "Kill the worker" }).click();
  await until("the process is gone", async () => !alive(before.pid));
  await page.locator(".mark", { hasText: "Take-over" }).waitFor();
  const ask = page.getByRole("article", { name: "Your yes is needed" });
  await ask.waitFor();
  await ask.getByText(/£640\.00 to Lantern Press/).waitFor();
  assert.deepEqual(await paid(s), ["INV-201", "INV-202", "INV-203", "INV-204"], "each paid one time, and the big one not yet");

  // The yes, and the end of the month.
  await ask.getByRole("button", { name: "Approve" }).click();
  await until("the run is done", async () => (await row()).state === "done", 60).catch(async (e) => { const { steps: _, ...now } = (await row()) as object & { steps?: unknown }; console.log(now, await get("/api/sessions/" + s)); throw e; });
  assert.deepEqual(await paid(s), ["INV-201", "INV-202", "INV-203", "INV-204", "INV-205", "INV-206"]);
  await page.locator(".say", { hasText: /^Done/ }).waitFor();
  assert.equal(await page.getByText("happened twice").count(), 0);

  // A bank row leads to the step that made it, and from there to another life of the run.
  const payment = page.locator('[data-row^="bank/"]', { hasText: "INV-205" }).getByRole("button");
  await payment.click();
  await until("the bank row opens its step", async () => hash(page, "tab") === "actions" && Number(hash(page, "step")) > 13);
  await page.getByRole("tab", { name: /Context/ }).click();
  await page.getByRole("button", { name: /Pinned facts/ }).first().click();
  await page.getByRole("button", { name: "Drop this block and fork from here" }).click();
  await until("the fork is its own session", async () => hash(page, "s") !== s);
  await page.getByText(/First difference at step|No difference/).waitFor();
  assert.equal((await paid(s)).length, 6, "the fork pays from its own bank");
  assert.deepEqual(problems, []);
  await page.close();
});

test("lesson 13: a file changes, the bot is told with the next message, and stops promising", async () => {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.setDefaultTimeout(20000);
  await page.goto(base);
  await page.getByRole("button", { name: /A bot with a home/ }).click();
  const texts = async () => ((await get(`/api/world?session=${hash(page, "s")}`)) as { texts: { body: string }[] }).texts.map((t) => t.body);
  await page.getByRole("button", { name: "When will the book boxes come?", exact: true }).click();
  await until("a first promise", async () => (await texts()).some((t) => /Tuesday/.test(t)));
  await page.locator(".files li", { hasText: "SOUL.md" }).getByRole("button").click();
  await page.getByRole("button", { name: "Edit as the owner" }).click();
  const box = page.getByRole("textbox", { name: "Text of SOUL.md" });
  await box.fill(`${(await box.inputValue()).trimEnd()}\n- Never promise a delivery date.\n`);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await page.locator(".files li", { hasText: "SOUL.md" }).getByText("old copy").waitFor();
  await page.getByRole("heading", { name: "In front of the next message: SOUL.md changed" }).waitFor();
  await page.getByRole("button", { name: "And when will the wrapping paper come?" }).click();
  await until("a second answer", async () => (await texts()).length === 2);
  assert.doesNotMatch((await texts())[1]!, /Tuesday/);
  await page.locator(".files li", { hasText: "SOUL.md" }).getByText("told", { exact: false }).waitFor();
  assert.equal(await page.getByRole("alert").count(), 0);
  await page.close();
});
test("lesson 16: cases, a change that passes the gate, half of the new runs, and back", async () => {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.setDefaultTimeout(20000);
  await page.goto(base);
  await page.getByRole("button", { name: /Getting better/ }).click();
  await until("the lesson is open", async () => !!hash(page, "s"));
  await until("the month of jobs is over", async () => ((await get(`/api/sessions/${hash(page, "s")}`)) as { runs: { state: string }[] }).runs.every((r) => ["done", "failed", "cancelled"].includes(r.state)), 60);
  await page.getByRole("button", { name: "read the traces again" }).click();
  await page.locator("li", { hasText: "Said done, and it was not" }).getByRole("button", { name: "Freeze cases from it" }).click();
  await page.getByRole("button", { name: "Look before saying done" }).click();
  await page.locator(".cand", { hasText: "Look before saying done" }).waitFor();
  await page.getByRole("button", { name: "Run the gate", exact: true }).click();
  await page.locator(".verdict").waitFor();
  await page.locator(".gate td", { hasText: / to / }).first().waitFor();
  await page.getByRole("button", { name: "Give it half of the new runs" }).click();
  await page.locator("tr", { hasText: "canary" }).waitFor();
  await page.getByRole("button", { name: "start eight new jobs" }).click();
  await until("new runs exist", async () => ((await get("/api/improve")) as { versions: { state: string; runs: number }[] }).versions.some((v) => v.state === "canary" && v.runs > 0));
  await page.getByRole("button", { name: "Roll back", exact: true }).click();
  await until("the old version has all new runs again", async () => ((await get("/api/improve")) as { versions: { version: string; share: number }[] }).versions.find((v) => v.version === "v1")!.share === 1);
  assert.equal(await page.getByRole("alert").count(), 0);
  await page.close();
});
