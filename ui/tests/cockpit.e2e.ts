// The operator's bar on the real lab: a kill, a squeeze, a stop at the limit and a guard that steps in each show there.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import type { Page } from "playwright-core";
import { arrive, hash, smash, until, walk } from "./lab.ts";

let lab: Awaited<ReturnType<typeof walk>>;
before(async () => { lab = await walk(); });
after(async () => { await lab?.close(); });
const gauge = (page: Page, id: string) => page.locator(`.gauge[data-group="${id}"]`);
const reads = (page: Page, id: string, what: RegExp) => gauge(page, id).filter({ hasText: what }).waitFor();
const play = (page: Page) => page.getByRole("button", { name: "Play", exact: true }).click();

test("a squeeze, and the guard that carried the exact facts through it", async () => {
  const { page, problems, s } = await lab.open("Forgetting safely");
  await reads(page, "context", /Empty/);
  await play(page);
  await reads(page, "context", /squeezed at step \d+/);
  await reads(page, "guards", /[1-9]\d* of \d+ stepped in/);
  await gauge(page, "context").click();
  await page.getByText(/exact facts? stayed, copied by code/).waitFor();
  await page.getByText("OWNER RULE").first().waitFor();
  // The other three stay in reach while a panel is open.
  await gauge(page, "guards").click();
  const pins = page.locator(".guards > li", { hasText: "Exact facts copied by code" });
  await pins.getByText(/Stepped in/).waitFor();
  await pins.getByRole("button", { name: /^step \d+$/ }).first().click();
  await until("the step is open", async () => !!hash(page, "step") && !hash(page, "sheet"));
  // The bar is there on every page of the run.
  for (const view of ["shop", "bot", "explore"]) { await page.locator(`.side [data-tip="tab-${view}"]`).click(); await until(view, async () => hash(page, "view") === view); await reads(page, "context", /squeezed at step/); }
  assert.equal(hash(page, "s"), s);
  assert.deepEqual(problems, []);
  await page.close();
});

test("a kill, by hand, and a limit that stops the next call", async () => {
  const { page, problems, s, run, row } = await lab.open("First run");
  await play(page);
  await until("a first payment", async () => (await lab.paid(s)).length > 0);
  await smash(page, /^Kill the worker/);
  await reads(page, "health", /1 takeover/);
  await page.getByRole("button", { name: "Take control" }).click();
  await page.getByRole("button", { name: /^Take over by hand/ }).click();
  await until("it stands still", async () => ((await lab.get<{ pause_mode: string }>(`/api/runs/${run}`)).pause_mode) === "paused");
  await page.waitForTimeout(500);
  const before = (await row()).step;
  await page.getByRole("button", { name: /^One step One answer/ }).click();
  await until("one step further", async () => (await row()).step > before);
  // It is in your hands until you give it back, also after the page is read again.
  await page.reload();
  await page.getByRole("button", { name: "Take control" }).click();
  await page.getByRole("button", { name: /^Give it back/ }).waitFor();
  await page.getByRole("button", { name: /^Stop this run/ }).waitFor();
  await page.keyboard.press("Escape");
  await gauge(page, "budget").click();
  const { used, held } = (await lab.get<{ budget: { used: number; held: number } }>(`/api/runs/${run}/cockpit`)).budget;
  const box = page.getByLabel(/^Limit of this run/);
  await box.fill("0.0001");
  await page.getByRole("button", { name: "Set", exact: true }).click();
  await page.getByRole("alert").getByText(/the limit cannot be lower/).waitFor();
  await page.getByRole("alert").getByRole("button", { name: "Close" }).click();
  await box.fill((used + held + 0.0005).toFixed(4));
  await page.getByRole("button", { name: "Set", exact: true }).click();
  await until("the limit is set", async () => (await lab.get<{ budget_limit: number }>(`/api/runs/${run}`)).budget_limit < 0.4);
  await play(page);
  await reads(page, "budget", /Stopped at the limit/);
  assert.equal((await row()).state, "failed");
  assert.deepEqual(problems.filter((p) => !/400/.test(p)), [], "besides the refused limit");
  await page.close();
});

// Every kind of words the bar can hold, at three widths, while something waits for your yes. The answer of the lab is changed on its way.
type Json = Record<string, any>;
const STATES: Record<string, (c: Json) => void> = {
  "as it is": () => {},
  "nothing sent": (c) => { c.context.calls = []; },
  "money held": (c) => { c.budget.held = 0.0123; c.budget.used = 0.4567; },
  "stopped at the limit": (c) => { c.budget.refused = { step: 3, summary: "" }; c.health.state = "failed"; },
  "refused for the money of all": (c) => { c.budget.used = 0; c.budget.refused = { step: 1, summary: "", shared: true, free: 0.01, needs: 0.045 }; c.health.state = "failed"; c.health.undone = true; },
  "over the shared limit": (c) => { c.budget.shared = { limit: 0.05, used: 0.0612, held: 0 }; c.health.state = "running"; c.health.worker = { ...c.health.worker, n: 12, state: "frozen" }; c.health.lease_left = 290; },
  "a guard is off": (c) => { c.guards[0].on = false; c.health.state = "running"; c.health.worker = { ...c.health.worker, n: 12, state: "gone" }; c.health.lease_left = 290; },
  "every guard stepped in": (c) => { for (const g of c.guards) g.hits = [{ run_id: "r", step: 1, event_seq: 1, what: "x" }]; c.health.state = "running"; c.health.worker = { ...c.health.worker, n: 12, state: "alive" }; c.health.lease_left = 290; c.health.takeovers = 12; c.health.retries = 12; },
  "asleep until a day": (c) => { c.health.state = "parked"; c.health.wake_at = 1774857600; },
  "asleep until mail": (c) => { c.health.state = "parked"; c.health.wake_at = null; },
  "no progress": (c) => { c.health.state = "running"; c.health.worker = { ...c.health.worker, n: 12, state: "alive" }; c.health.idle_steps = 12; },
};
test("nothing in the bar wraps or is cut, in any state, at any width", async () => {
  const { page, problems } = await lab.open("First run");
  await play(page);
  await page.getByRole("button", { name: "Take control" }).filter({ hasText: "to approve" }).waitFor();
  let change = STATES["as it is"]!;
  await page.route("**/cockpit", async (r) => { const answer = await r.fetch(), body = await answer.json(); change(body); await r.fulfill({ response: answer, json: body }); });
  const bad: string[] = [];
  for (const [name, how] of Object.entries(STATES)) {
    change = how;
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.reload();
    await page.locator('.gauge[data-group="health"] b .long').waitFor({ state: "attached" });
    for (const [width, view] of [[1440, "trace"], [1280, "trace"], [1100, "trace"], [900, "trace"], [390, "trace"], [390, "explore"], [900, "explore"], [1440, "explore"]] as const) {
      await page.setViewportSize({ width, height: 900 });
      if (hash(page, "view") !== view) { await page.evaluate((v) => { const next = new URLSearchParams(location.hash.slice(1)); next.set("view", v); location.hash = next.toString(); }, view); await page.locator(view === "explore" ? ".whose" : ".cockpit:not(:has(.whose))").waitFor(); }
      await page.evaluate(() => new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok))));
      const wrong = await page.evaluate(() => {
        const out: string[] = [], bar = document.querySelector(".cockpit")!, end = bar.getBoundingClientRect(), phone = end.width <= 720;
        if (bar.scrollWidth > bar.clientWidth) out.push("the bar is wider than its room");
        if (end.height > (phone ? 46 : 38)) out.push(`the bar is ${end.height} high`);
        for (const el of bar.querySelectorAll<HTMLElement>(".gauge .name, .gauge b, .gauge small, :scope > .menu > .btn, .whose")) {
          const words = document.createRange(); words.selectNodeContents(el);
          const boxes = [...words.getClientRects()].filter((r) => r.width > 0), room = (el.closest(".gauge") ?? bar).getBoundingClientRect(), text = el.innerText.trim();
          if (!boxes.length) continue;
          const left = Math.min(...boxes.map((r) => r.left)), right = Math.max(...boxes.map((r) => r.right)), top = Math.min(...boxes.map((r) => r.top)), bottom = Math.max(...boxes.map((r) => r.bottom));
          if (el.tagName === "SMALL" && top >= room.bottom - 1) continue; // it did not fit, so it is not there at all
          if (bottom - top > 24) out.push(`"${text}" is on two lines`);
          if (left < room.left - 1 || right > room.right + 1 || bottom > room.bottom + 1 || top < room.top - 1 || right - left > el.getBoundingClientRect().width + 1) out.push(`"${text}" is cut, ${Math.round(left)}-${Math.round(right)} in ${Math.round(room.left)}-${Math.round(room.right)}, own ${Math.round(el.getBoundingClientRect().width)}, fit ${(bar as HTMLElement).dataset.fit}`);
        }
        return out;
      });
      bad.push(...wrong.map((w) => `${name}, ${view} ${width}: ${w}`));
      if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/bar ${name} ${view} ${width}.png`.replaceAll(" ", "-"), clip: { x: 0, y: 0, width, height: 130 } });
    }
  }
  assert.deepEqual(bad, []);
  assert.deepEqual(problems, []);
  await page.close();
});

test("Back to another lesson leaves one bar, with the words of that lesson", async () => {
  const { page, problems, s } = await lab.open("First run");
  await reads(page, "context", /Empty/);
  await page.goto(`${lab.base}/#`);
  await page.locator(".l", { hasText: "Forgetting safely" }).click();
  await arrive(page, s);
  await reads(page, "context", /Empty/);
  while (hash(page, "s") !== s) await page.goBack();
  await page.waitForTimeout(500);
  assert.equal(await page.locator(".cockpit").count(), 1);
  assert.equal(await page.locator(".coach").count(), 1);
  // Fleet is about other runs, so the bar of this one is not there.
  await page.locator('.side [data-tip="tab-fleet"]').click();
  await until("no bar on Fleet", async () => hash(page, "view") === "fleet" && (await page.locator(".cockpit").count()) === 0);
  assert.deepEqual(problems, []);
  await page.close();
});

test("when the lab does not answer the bar says so, asks slowly, and comes back", async () => {
  const { page } = await lab.open("First run");
  let asked = 0, broken = true;
  await page.route("**/cockpit", async (r) => { if (!broken) return r.continue(); asked++; await r.fulfill({ status: 500, json: { error: "broken for a test" } }); });
  await page.reload();
  await reads(page, "budget", /Not read/);
  await play(page);
  await page.waitForTimeout(3000);
  assert.ok(asked <= 3, `it asked ${asked} times in three seconds`);
  await gauge(page, "context").click();
  await page.getByText("broken for a test").waitFor();
  broken = false;
  await page.locator(".panel-of").getByRole("button").first().click();
  await reads(page, "budget", /of \$/);
  await page.close();
});

test("a yes that comes too late is told so, and the clock says why it cannot go on", async () => {
  const { page } = await lab.open("First run");
  await play(page);
  const control = page.getByRole("button", { name: "Take control" });
  await control.filter({ hasText: "to approve" }).waitFor();
  await page.getByRole("button", { name: /^Break something/ }).click();
  await page.getByRole("button", { name: /^Move the clock/ }).click();
  assert.ok(await page.getByRole("button", { name: /^To the next wake-up/ }).isDisabled());
  await page.getByRole("button", { name: /^3 days/ }).click();
  await page.locator(".top").getByText(/30 Mar/).waitFor();
  await control.click();
  await page.locator(".waiting").getByRole("button", { name: "Approve" }).click();
  await page.getByRole("alert").getByText(/It came too late/).waitFor();
  await page.locator('.side [data-tip="tab-monitor"]').click(); // the line is about that page, so it does not come along
  await until("the line is gone", async () => (await page.getByRole("alert").count()) === 0, 5);
  await page.close();
});

test("a question is not called something to approve", async () => {
  const { page } = await lab.open("Did the payment go through?");
  await play(page);
  await page.getByRole("button", { name: "Take control" }).filter({ hasText: "1 question" }).waitFor();
  await page.close();
});
