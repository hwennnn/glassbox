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
  await page.addInitScript(() => localStorage.setItem("met", "yes")); // not the first visit: no step opens by itself
  await page.goto(base);
});
afterEach(async () => { await page.close(); });
const until = async (what: string, ok: () => Promise<boolean>) => { for (let i = 0; i < 300; i++) { if (await ok()) return; await page.waitForTimeout(50); } assert.fail(`never happened: ${what}`); };
// All lessons share one clock, so the app asks first when another one is still at work.
const lesson = async (name: RegExp) => {
  await page.locator(".l", { hasText: name }).click();
  const stop = page.locator("dialog").getByRole("button", { name: /^Stop/ });
  await until("the lesson is open", async () => { if (await stop.count()) await stop.click(); return !!hash("s"); });
  await page.getByRole("button", { name: "One step" }).waitFor();
};
const steps = async () => Number(/^\d+/.exec(await page.locator(".totals").innerText().catch(() => ""))?.[0] ?? 0);

test("one step at a time, a step in four parts, and the keys", async () => {
  await lesson(/First run/);
  await page.getByText("An agent works in steps.").waitFor();
  for (const n of [1, 2, 3]) { await page.keyboard.press("n"); await until(`step ${n}`, async () => (await steps()) === n); }
  await page.keyboard.press("k");
  await until("k opens the newest step", async () => hash("step") === "3");
  await page.getByRole("tab", { name: /^Saved/ }).waitFor(); // the address changes at once, the step itself is still on its way
  assert.deepEqual((await page.getByRole("tablist", { name: "Parts of the step" }).getByRole("tab").allInnerTexts()).map((t) => t.split(/\s/)[0]), ["Saw", "Chose", "Did", "Saved"]);
  await page.locator('[data-tip="group-rules"]').click();
  await page.getByRole("button", { name: /^Its rules/ }).click();
  await page.locator("pre", { hasText: "R1  Pay an invoice once" }).waitFor();
  await page.getByRole("button", { name: "Show the raw prompt" }).click();
  await page.locator("pre", { hasText: "Do the next open item" }).waitFor();
  await page.keyboard.press("ArrowUp");
  await until("up opens the step before", async () => hash("step") === "2");
  assert.equal(await page.locator('.tree [aria-current="true"]').count(), 1, "one row is lit");
  await page.keyboard.press("3");
  await until("3 opens the third part", async () => hash("part") === "happened");
  const parts = () => page.locator(".tree .bit").count(), closed = await parts();
  await page.keyboard.press("ArrowRight");
  await until("right opens the parts of the step", async () => (await parts()) > closed);
  await page.keyboard.press("ArrowLeft");
  await until("left closes them", async () => (await parts()) === closed);
  await page.keyboard.press("Escape");
  await until("Esc closes the step", async () => hash("step") === null);
  assert.deepEqual(problems, []);
});

test("one place at a time: one main button, one ring, and a dot in the sidebar", async () => {
  await lesson(/First run/);
  assert.equal(await page.locator(".btn.pri:visible").count(), 1);
  const ringed = () => page.evaluate(() => [...document.querySelectorAll<HTMLElement>("body *")].filter((e) => { const s = getComputedStyle(e); return s.outlineStyle === "solid" && parseFloat(s.outlineWidth) > 0; }).map((e) => e.dataset.tip ?? e.className));
  assert.deepEqual(await ringed(), ["play"]);
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await page.getByRole("button", { name: "Pause", exact: true }).waitFor();
  assert.ok(!(await ringed()).includes("btn line"), "a press with the mouse leaves no ring");
  // From another page the guide points back to Trace: a dot, because a ring there reads as the focus of the keyboard.
  await until("it asks", async () => (await page.getByRole("article", { name: "It asks you" }).count()) > 0);
  const trace = page.locator('.side [data-tip="tab-trace"]');
  await page.locator('.side [data-tip="tab-shop"]').click();
  await page.locator(".shop").first().waitFor();
  assert.deepEqual(await ringed(), []);
  assert.equal(await trace.evaluate((e) => getComputedStyle(e, "::before").opacity), await page.locator(".coach .now").count() ? "1" : "0");
});

test("search: a lesson, a page and an action by a few letters", async () => {
  await page.locator(".l").first().waitFor();
  await page.keyboard.press("/");
  const box = page.locator("dialog").getByRole("combobox");
  await box.fill("killed");
  await page.locator("dialog").getByText("Killed halfway").first().waitFor();
  await page.keyboard.press("Enter");
  await until("the lesson is open", async () => { const stop = page.locator("dialog").getByRole("button", { name: /^Stop/ }); if (await stop.count()) await stop.click(); return !!hash("s"); });
  await page.keyboard.press("ControlOrMeta+k");
  await box.fill("shop");
  await page.keyboard.press("Enter");
  await until("the shop is open", async () => hash("view") === "shop");
  assert.deepEqual(problems, []);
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
  assert.ok(slow < (process.env.CI ? 500 : 120), `slowest frame ${slow} ms`); // a CI runner has no graphics card
});

test("the server goes away and comes back", async () => {
  const other = await start();
  await page.goto(other.url);
  await lesson(/First run/);
  await page.keyboard.press("n");
  await until("a first step", async () => (await steps()) === 1);
  const rows = await page.locator(".tree [role=listitem]").count();
  await other.close();
  await page.getByText("The line to the lab is down").waitFor();
  const again = await start(Number(new URL(other.url).port));
  try {
    await until("the line is back", async () => (await page.getByText("The line to the lab is down").count()) === 0);
    assert.equal(await page.locator(".tree [role=listitem]").count(), rows, "nothing is shown twice after the reconnect");
  } finally { await page.goto("about:blank"); await again.close(); }
});

test("widths: the sidebar folds, a narrow window shows one pane, and nothing scrolls sideways", async () => {
  await lesson(/First run/);
  for (const n of [1, 2]) { await page.keyboard.press("n"); await until(`step ${n}`, async () => (await steps()) === n); }
  await page.keyboard.press("k");
  await page.getByRole("region", { name: "Step 2" }).waitFor();
  const wide = () => page.locator(".side").evaluate((e) => e.getBoundingClientRect().width);
  assert.ok((await wide()) > 150);
  for (const width of [1360, 1100, 800]) {
    await page.setViewportSize({ width, height: 800 });
    await page.waitForTimeout(150);
    assert.ok((await wide()) < 60, `folded at ${width}`);
    for (const view of ["trace", "shop", "bot", "improve", "guide", "lessons"]) {
      await page.locator(`.side [data-tip="tab-${view}"]`).click();
      await until(`${view} is open`, async () => (await page.locator(`.side [data-tip="tab-${view}"][aria-current]`).count()) === 1);
      await page.waitForTimeout(80);
      const over = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      assert.ok(over <= 0, `${view} at ${width} is ${over} px too wide`);
    }
  }
  await page.locator('.side [data-tip="tab-trace"]').click();
  const panes = page.getByRole("tablist", { name: "Pane" });
  await panes.getByRole("tab", { name: "Chat" }).click();
  await until("only the chat", async () => (await page.locator(".cols > .pane").count()) === 1 && (await page.locator(".chat").count()) === 1);
  await panes.getByRole("tab", { name: "Run" }).click();
  await page.getByRole("region", { name: "The run" }).waitFor();
  assert.deepEqual(problems, []);
});

test("text from the server is never page code", async () => {
  await lesson(/First run/);
  await page.goto(`${page.url()}&doc=docs/lessons/1.md`);
  await page.getByText("looks before it pays").waitFor();
  assert.notEqual(await page.title(), "broken into");
  assert.equal(await page.locator('a[href^="javascript"]').count(), 0);
});
