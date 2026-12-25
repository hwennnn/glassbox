// The owner's path on the real lab: its server, its workers, its bank. A kill here is a real SIGKILL.
// Whether money moved is asked of the bank's own rows, never of the screen.
import assert from "node:assert/strict";
import { spawn, type ChildProcess } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { chromium, type Browser, type Page } from "playwright-core";

const root = new URL("../../", import.meta.url).pathname;
const data = mkdtempSync(join(tmpdir(), "glassbox-ui-"));
let lab: ChildProcess, browser: Browser, base: string;

before(async () => {
  // Port 0: the system picks a free one, and the server prints it.
  lab = spawn(process.env.PYTHON ?? "python3", ["-m", "lab.server", "--port", "0"], { cwd: root, env: { ...process.env, GLASSBOX_DATA: data, PYTHONUNBUFFERED: "1" }, stdio: ["ignore", "pipe", "inherit"] });
  base = await new Promise((ok, no) => {
    lab.stdout!.on("data", (d) => { const url = /http:\/\/\S+/.exec(String(d)); if (url) ok(url[0]); });
    lab.on("exit", (code) => no(new Error(`the lab stopped with ${code}`)));
  });
  browser = await chromium.launch({ channel: "chrome" });
});
after(async () => {
  await browser?.close();
  // SIGINT, so the lab stops its own workers and services before it goes.
  const gone = new Promise((ok) => lab.on("exit", ok));
  lab.kill("SIGINT");
  await gone;
  rmSync(data, { recursive: true, force: true });
});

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
  await until("the run is done", async () => (await row()).state === "done", 40);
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

test("improve: a proposed change goes through the gate", async () => {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.setDefaultTimeout(20000);
  await page.goto(base);
  await page.getByRole("button", { name: /First run/ }).click();
  await page.getByText("Nothing has run yet.").waitFor();
  await page.getByRole("button", { name: "Improve", exact: true }).click();
  await page.getByRole("button", { name: "read the traces again" }).click();
  await page.getByRole("button", { name: "Look before saying done" }).click();
  await page.locator(".cand", { hasText: "Look before saying done" }).waitFor();
  await page.close();
});
