// The operator's bar on the real lab: a kill, a squeeze, a stop at the limit and a guard that steps in each show there.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import type { Page } from "playwright-core";
import { hash, smash, until, walk } from "./lab.ts";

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
  await reads(page, "guards", /[1-9]\d* of 17 stepped in/);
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
