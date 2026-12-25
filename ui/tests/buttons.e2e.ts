// Every button that breaks something, on the real lab. A crash here is a real SIGKILL, a freeze a real SIGSTOP.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { alive, arrive, smash, until, walk } from "./lab.ts";

let lab: Awaited<ReturnType<typeof walk>>;
before(async () => { lab = await walk(); });
after(async () => { await lab?.close(); });
const happened = (s: string, re: RegExp) => until(String(re), async () => (await lab.events(s)).some((e) => re.test(`${e.type} ${e.summary}`)), 40);
const play = (page: import("playwright-core").Page) => page.getByRole("button", { name: "Play", exact: true }).click();

test("freeze and wake: the late worker is turned away, and nothing is paid twice", async () => {
  const { page, problems, s, row } = await lab.open("First run");
  await play(page);
  await until("a first payment", async () => (await lab.paid(s)).length > 0);
  const old = (await row()).worker!;
  await smash(page, /^Freeze the worker/);
  await until("another worker has the job", async () => { const w = (await row()).worker; return !!w && w.id !== old.id; }, 40);
  assert.ok(alive(old.pid), "a frozen process is not a dead one");
  await smash(page, /^Wake the frozen worker/);
  await happened(s, /^worker\.thaw/);
  await until("it is gone", async () => !alive(old.pid));
  await page.getByRole("article", { name: "It asks you" }).waitFor();
  const paid = await lab.paid(s);
  assert.equal(new Set(paid).size, paid.length);
  assert.deepEqual(problems, []);
  await page.close();
});

test("a lost reply, a service that fails, a lost disk and a jump of the clock", async () => {
  const { page, problems, s, row } = await lab.open("First run");
  await smash(page, /^Lose the next reply/);
  await smash(page, /^Make a service fail/, /^It fails/);
  await page.getByRole("button", { name: /^Break something/ }).click();
  await page.getByText(/2 things are set to go wrong/).waitFor();
  await page.keyboard.press("Escape");
  await play(page);
  await happened(s, /^fault\.lost_reply/);
  await happened(s, /^fault\.error_500/);
  await page.getByRole("article", { name: "It asks you" }).waitFor();
  await page.locator('.side [data-tip="tab-bot"]').click();
  await page.getByRole("button", { name: "Save a copy" }).click();
  await page.locator('[data-tip="lose"]').click();
  await page.getByText("The disk is gone.").waitFor();
  await page.locator('.side [data-tip="tab-trace"]').click();
  await page.getByRole("article", { name: "It asks you" }).getByRole("button", { name: "Approve" }).click();
  await happened(s, /^volume\.wake/);
  await until("it sleeps, or is done", async () => ["parked", "done"].includes((await row()).state), 60);
  if ((await row()).state === "parked") await smash(page, /^Move the clock/, /^To the next wake-up/);
  await until("it is done", async () => (await row()).state === "done", 60);
  assert.deepEqual(await lab.paid(s), ["INV-201", "INV-202", "INV-203", "INV-204", "INV-205", "INV-206"]);
  assert.deepEqual(problems, []);
  await page.close();
});

test("copy a run, check it against the log, stop it, and start again", async () => {
  const { page, problems, s, row } = await lab.open("First run");
  await play(page);
  await page.getByRole("article", { name: "It asks you" }).waitFor();
  const before = await lab.paid(s);
  await page.getByRole("button", { name: "More" }).click();
  await page.getByRole("button", { name: /^Check it against the log/ }).click();
  await page.getByText(/^The same again: \d+ of \d+ saved steps/).or(page.getByRole("button", { name: /The same again/ })).first().waitFor();
  await page.getByRole("button", { name: /^Copy this run/ }).click();
  const copy = await arrive(page, s);
  assert.notEqual(copy, s);
  assert.deepEqual(await lab.paid(s), before, "the copy has a shop of its own");
  await page.goto(`${lab.base}/#s=${s}`);
  await page.getByRole("button", { name: "Take control" }).click();
  await page.getByRole("button", { name: /^Stop this run/ }).click();
  await until("it is stopped", async () => (await row()).state === "cancelled");
  await page.getByRole("button", { name: "Start again" }).click();
  await arrive(page, s);
  await page.getByRole("button", { name: "Play", exact: true }).waitFor();
  assert.deepEqual(problems, []);
  await page.close();
});

test("a protection switched off, and the memory of a bot squeezed by hand", async () => {
  const { page, problems, s } = await lab.open("A bot with a home");
  const answers = async () => (await lab.events(s)).filter((e) => e.type === "message" && /will be here/.test(e.summary)).length;
  const ask = async (n: number) => { await page.getByLabel(/^Write to/).fill("When will the book boxes come?"); await page.keyboard.press("Enter"); await until(`answer ${n}`, async () => (await answers()) === n); };
  const to = (view: string) => page.locator(`.side [data-tip="tab-${view}"]`).click();
  const squeeze = async () => { await to("bot"); await page.locator('[data-tip="squeeze"]').click(); await page.getByText("It will be squeezed before its next answer.").waitFor(); await to("trace"); };
  await ask(1);
  await squeeze();
  await ask(2);
  await to("bot");
  await page.getByText(/^Nothing was old enough to squeeze/).waitFor();
  await to("trace");
  for (const n of [3, 4, 5]) await ask(n);
  await squeeze();
  await ask(6);
  await happened(s, /^phase\.compact .*->/);
  await smash(page, /^Switch a protection off/, /^Switch off: knowing what the model was told/);
  const next = await arrive(page, s);
  assert.equal((await lab.get<{ guards: Record<string, boolean> }>(`/api/sessions/${next}`)).guards.receipts, false);
  assert.deepEqual(problems, []);
  await page.close();
});
