// Screen behaviour in a real Chrome, on the stand-in server: fast, and the same every time.
// tests/real.e2e.ts walks the owner's path on the real lab.
import assert from "node:assert/strict";
import { after, afterEach, before, beforeEach, test } from "node:test";
import { chromium, type Browser, type Page } from "playwright-core";
import { start } from "../fixtures/server.ts";

let browser: Browser, page: Page, base: string, own: Awaited<ReturnType<typeof start>>;
let problems: string[] = [];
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
const lesson = async (name: RegExp) => { await page.getByRole("button", { name }).last().click(); await page.getByRole("button", { name: "One step" }).waitFor(); };
const until = async (what: string, ok: () => Promise<boolean>) => { for (let i = 0; i < 300; i++) { if (await ok()) return; await page.waitForTimeout(50); } assert.fail(`never happened: ${what}`); };

test("one step at a time, a step in four parts, and the keys", async () => {
  await lesson(/First run/);
  await page.getByText("An agent works in steps.").waitFor();
  for (const n of [1, 2, 3]) { await page.keyboard.press("n"); await until(`step ${n}`, async () => (await page.getByRole("heading", { name: /^What it did/ }).innerText()).includes(`${n} step`)); }
  await page.keyboard.press("k");
  await until("k opens the newest step", async () => hash("step") === "3");
  assert.deepEqual(await page.locator(".flow b").allInnerTexts(), ["What it saw", "What it chose", "What happened", "What was saved"]);
  await page.getByRole("button", { name: /^Rules and tools/ }).click();
  await page.getByRole("button", { name: /^Its rules/ }).click();
  await page.locator("pre", { hasText: "R1  Pay an invoice once" }).waitFor();
  await page.getByRole("switch", { name: "Show cost" }).click();
  await page.getByText("was read from the cache").waitFor();
  await page.getByRole("button", { name: "Show the raw prompt" }).click();
  await page.locator("pre", { hasText: "Do the next open item" }).waitFor();
  await page.keyboard.press("k");
  await until("k opens the step before", async () => hash("step") === "2");
  await page.keyboard.press("3");
  await until("3 opens the third part", async () => hash("part") === "happened");
  await page.keyboard.press("Escape");
  await until("Esc closes the step", async () => hash("step") === null);
  assert.deepEqual(problems, []);
});

test("one place at a time: one main button, and one ring", async () => {
  await lesson(/First run/);
  assert.equal(await page.locator(".btn.pri:visible").count(), 1);
  const rings = () => page.evaluate(() => [...document.querySelectorAll<HTMLElement>("[data-tip]")].filter((e) => getComputedStyle(e).outlineStyle === "solid").length);
  assert.equal(await rings(), 1);
  await page.getByRole("button", { name: "Play", exact: true }).click();
  const pause = page.getByRole("button", { name: "Pause", exact: true });
  await pause.waitFor();
  assert.equal(await pause.evaluate((e) => getComputedStyle(e).outlineStyle), "none", "a press with the mouse leaves no ring");
});

test("5,000 events: few rows in the page, and the end is reached", async () => {
  const { session_id } = (await (await fetch(`${base}/api/sessions`, { method: "POST", body: JSON.stringify({ lesson: "many-events" }) })).json()) as { session_id: string };
  await page.goto(`${base}/#s=${session_id}&sheet=events`);
  await page.getByText(/^5,00\d events/).waitFor();
  const list = page.locator(".events");
  const slow = await list.evaluate(async (el) => {
    let worst = 0, last = performance.now();
    for (let i = 0; i <= 60; i++) { el.scrollTop = (el.scrollHeight * i) / 60; await new Promise((r) => requestAnimationFrame(r)); const now = performance.now(); worst = Math.max(worst, now - last); last = now; }
    return worst;
  });
  assert.ok((await list.getByRole("button").count()) < 80);
  await page.getByText("nothing to do (5000)").waitFor();
  assert.ok(slow < 120, `slowest frame ${slow} ms`);
});

test("the server goes away and comes back", async () => {
  const other = await start();
  await page.goto(other.url);
  await lesson(/First run/);
  await page.keyboard.press("n");
  await until("a first step", async () => (await page.locator(".steps .s").count()) === 1);
  const said = await page.locator(".chat .me").count();
  await other.close();
  await page.getByText("The line to the lab is down").waitFor();
  const again = await start(Number(new URL(other.url).port));
  try {
    await until("the line is back", async () => (await page.getByText("The line to the lab is down").count()) === 0);
    assert.equal(await page.locator(".chat .me").count(), said, "no event is shown twice after the reconnect");
  } finally { await page.goto("about:blank"); await again.close(); }
});

test("a narrow window shows one side at a time, and never scrolls sideways", async () => {
  await lesson(/A bot with a home/);
  await page.setViewportSize({ width: 800, height: 800 });
  await page.getByRole("tab", { name: "The agent" }).click();
  await page.getByLabel(/^Write to/).waitFor();
  await page.getByRole("tab", { name: "What it did" }).click();
  await page.getByRole("heading", { name: /^What it did/ }).waitFor();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "the page does not scroll sideways");
  assert.deepEqual(problems, []);
});
