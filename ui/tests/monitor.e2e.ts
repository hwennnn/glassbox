// The monitor, the alerts and the fleet on the real lab: real workers, a real SIGKILL, and numbers that agree with Explore.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import type { FleetPage, Numbers } from "../src/api/monitor.ts";
import { hash, until, walk } from "./lab.ts";

type Running = Extract<FleetPage, { places: unknown }>;
let lab: Awaited<ReturnType<typeof walk>>;
before(async () => { lab = await walk(); });
after(async () => { await lab?.close(); });
const fleet = () => lab.get<Running>("/api/fleet");

test("a killed worker's job goes on in another lane, a bar opens its steps, and an alert is seen", async () => {
  const { page, problems } = await lab.open("First run");
  await page.getByRole("button", { name: "Fleet", exact: true }).click();
  const agents = page.locator(".fleet-bar input").first();
  await agents.focus();
  await page.keyboard.press("Home");
  await page.getByRole("button", { name: "Start 5 agents" }).click();
  await until("a second worker is at work", async () => { const f = await fleet(); return !!f.fleet && f.blocks.some((b) => b.place === 2); });
  await page.getByRole("button", { name: "Kill worker 2" }).click();
  await until("another worker has its job", async () => { const { blocks } = await fleet(), lost = blocks.find((b) => /killed/.test(b.note ?? "")); return !!lost && blocks.some((b) => b.run_id === lost.run_id && b.place !== 2); }, 40);
  await page.locator(".lane-box path").waitFor({ state: "attached" });
  await until("all jobs are done", async () => (await fleet()).jobs.every((j) => j.state === "done"), 45);

  await page.getByRole("button", { name: "Monitor", exact: true }).click();
  await page.locator(".chart g").first().waitFor();
  await page.getByRole("button", { name: "Rules" }).click();
  const limit = page.getByRole("spinbutton", { name: /^A run costs more/ });
  await limit.fill("0.001");
  await limit.press("Enter");
  await page.locator('.alert[data-state="fired"]').first().waitFor();
  await page.getByRole("button", { name: "Mark all as seen" }).click();
  await until("nothing is new", async () => (await lab.get<{ fired: number }>("/api/alerts")).fired === 0);

  const [bar] = (await lab.get<Numbers>("/api/monitor?clock=sim&seconds=0")).chart.bars;
  await page.locator(".chart").first().locator("g").first().click();
  await until("Explore is open", async () => hash(page, "view") === "explore");
  await page.locator(".totals", { hasText: new RegExp(`^${bar!.sums.steps} steps?`) }).waitFor();
  assert.deepEqual(problems, []);
  await page.close();
});
