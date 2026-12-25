// Screen behaviour in a real Chrome, on the stand-in server: fast, and the same every time.
// tests/real.e2e.ts walks the owner's path on the real lab.
import assert from "node:assert/strict";
import { after, afterEach, before, beforeEach, test } from "node:test";
import { chromium, type Browser, type Page } from "playwright-core";
import { start } from "../fixtures/server.ts";

let browser: Browser, page: Page, base: string, own: Awaited<ReturnType<typeof start>>;
let problems: string[] = [];
const get = async (path: string) => (await fetch(base + path)).json();
const hash = (k: string) => new URLSearchParams(new URL(page.url()).hash.slice(1)).get(k);

before(async () => {
  own = await start();
  base = own.url;
  browser = await chromium.launch({ channel: "chrome" });
});
after(async () => { await browser?.close(); await own?.close(); });
beforeEach(async () => {
  problems = [];
  page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.setDefaultTimeout(15000);
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
  await page.goto(base);
});
afterEach(async () => { await page.close(); });
const lesson = async (name: RegExp) => { await page.getByRole("button", { name }).click(); await page.getByRole("button", { name: "Next step" }).first().waitFor(); };
const until = async (what: string, ok: () => Promise<boolean>) => { for (let i = 0; i < 300; i++) { if (await ok()) return; await page.waitForTimeout(50); } assert.fail(`never happened: ${what}`); };

test("lesson 1: one step at a time, and the context of a step", async () => {
  await lesson(/First run/);
  await page.getByText("Nothing has run yet.").waitFor();
  await page.getByRole("button", { name: "Next step" }).hover();
  await page.getByText("one model call and the actions it asks for").waitFor();
  for (const n of [1, 2, 3]) { await page.keyboard.press("n"); await page.getByRole("listitem").nth(n).waitFor(); }
  await page.locator(".step", { hasText: "Read invoice INV-2041" }).click();
  await page.getByRole("tab", { name: /Context/ }).click();
  await page.getByRole("button", { name: /Role and rules/ }).click();
  await page.locator("pre", { hasText: "R1 Pay an invoice once" }).waitFor();
  assert.match(await page.locator(".changes").innerText(), /Since step 2: 1 new block/);
  await page.getByRole("button", { name: "Show the raw prompt" }).click();
  await page.locator(".whole pre", { hasText: "Do the next open item" }).waitFor();
  await page.keyboard.press("k");
  await until("k opens the step before", async () => hash("step") === "2");
  await page.keyboard.press("Escape");
  await until("Esc closes the step", async () => hash("step") === null);
  assert.deepEqual(problems, []);
});

test("kill, resume, approve; the bank has each payment one time", async () => {
  await lesson(/Killed halfway/);
  await page.keyboard.press("n");
  await page.getByRole("button", { name: "Kill the worker" }).click();
  await page.locator(".mark", { hasText: "Killed" }).waitFor();
  await page.locator(".mark", { hasText: "Take-over" }).waitFor();
  await page.getByRole("button", { name: "Play", exact: true }).click();
  const ask = page.getByRole("article", { name: "Your yes is needed" });
  await ask.waitFor();
  const s = hash("s");
  const paid = async () => ((await get(`/api/world?session=${s}`)) as { bank: { payments: { reference: string }[] } }).bank.payments.map((r) => r.reference).sort();
  assert.deepEqual(await paid(), ["INV-0877", "INV-2041", "INV-311"]);
  await ask.getByRole("button", { name: "Approve" }).click();
  await until("the run is done", async () => /^Done/.test(await page.locator(".say").innerText()));
  assert.deepEqual(await paid(), ["INV-0877", "INV-2041", "INV-311", "TB-5590"]);
  assert.equal(await page.getByText("happened twice").count(), 0);
  // A row in the world leads to the step that made it.
  await page.locator('[data-row="bank/P-9003"] button').click();
  await until("the bank row opens step 11", async () => hash("step") === "11" && hash("tab") === "actions");
  await page.getByText("Was unknown, then settled").waitFor();
  assert.deepEqual(problems, []);
});

test("drop a block, fork, and see the first difference; look back in time", async () => {
  await lesson(/Yes to what/);
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await page.getByRole("article", { name: "Your yes is needed" }).waitFor();
  await page.locator(".step", { hasText: "Pay Tidewater Books" }).click();
  await page.getByRole("tab", { name: /Context/ }).click();
  await page.getByRole("button", { name: /Pinned facts/ }).click();
  await page.getByRole("button", { name: "Drop this block and fork from here" }).click();
  await page.getByText("First difference at step 20").waitFor();
  await page.locator("tr.first", { hasText: "without asking" }).waitFor();
  await page.getByRole("button", { name: /Back to the trace/ }).click();
  const slider = page.getByRole("slider", { name: "Point in time" });
  await slider.focus();
  await page.keyboard.press("Home");
  await page.getByText(/Looking back/).waitFor();
  await page.getByText("No payment yet").waitFor();
  await page.keyboard.press("l");
  await page.locator('[data-row="bank/P-9001"]').waitFor();
  assert.deepEqual(problems, []);
});

test("5,000 events: few rows in the page, and the end is reached", async () => {
  const { session_id } = (await (await fetch(`${base}/api/sessions`, { method: "POST", body: JSON.stringify({ lesson: "many-events" }) })).json()) as { session_id: string };
  await page.goto(`${base}/#s=${session_id}`);
  await page.getByLabel("Show").selectOption("raw");
  await page.getByText(/^5,00\d rows/).waitFor();
  const list = page.getByRole("list", { name: "Steps and events" });
  const slow = await list.evaluate(async (el) => {
    let worst = 0, last = performance.now();
    for (let i = 0; i <= 60; i++) { el.scrollTop = (el.scrollHeight * i) / 60; await new Promise((r) => requestAnimationFrame(r)); const now = performance.now(); worst = Math.max(worst, now - last); last = now; }
    return worst;
  });
  assert.ok((await list.getByRole("listitem").count()) < 80);
  await page.getByText("nothing to do (5000)").waitFor();
  assert.ok(slow < 120, `slowest frame ${slow} ms`);
});

test("the server goes away and comes back", async () => {
  const other = await start();
  await page.goto(other.url);
  await lesson(/First run/);
  await page.getByText("Connected", { exact: true }).waitFor();
  await other.close();
  await page.getByText("The line to the lab is down").waitFor();
  const port = Number(new URL(other.url).port);
  const again = await start(port);
  try { 
    await page.getByText("Connected", { exact: true }).waitFor();
    assert.equal(await page.getByText("The line to the lab is down").count(), 0);
    await page.keyboard.press("n");
    await page.locator(".step", { hasText: "Write the plan" }).waitFor();
    assert.equal(await page.locator(".said").count(), 2, "no event is shown twice after the reconnect");
   } finally { await page.goto("about:blank"); await again.close(); }
});

test("a narrow window has tabs, and a bot and an improve view", async () => {
  await lesson(/A bot with a home/);
  await page.getByRole("heading", { name: /In front of the next message/ }).waitFor();
  await page.getByRole("button", { name: "Improve", exact: true }).click();
  await page.getByText("held-out", { exact: true }).first().waitFor();
  await page.setViewportSize({ width: 900, height: 800 });
  await page.getByRole("tab", { name: "Agent and world" }).click();
  await page.getByLabel(/^Write to/).waitFor();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "the page does not scroll sideways");
  assert.deepEqual(problems, []);
});
