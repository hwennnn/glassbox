// The Playground on the real lab: another prompt gives another answer, the shop never hears of it, and the real run is a fork.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { hash, until, walk } from "./lab.ts";

let lab: Awaited<ReturnType<typeof walk>>;
before(async () => { lab = await walk(); });
after(async () => { await lab?.close(); });

test("a block is switched off, the answer changes, nothing is paid, and then it is played for real", async () => {
  const { page, problems, s, run, row } = await lab.open("First run");
  await page.getByRole("button", { name: "Play", exact: true }).click();
  // The first steps are enough. It stands still, so that nothing but the Playground could pay in the meantime.
  await until("three steps are done", async () => (await row()).step >= 4);
  await fetch(`${lab.base}/api/runs/${run}/control`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "pause" }) });
  let last = -1;
  await until("it stands still", async () => { const n = (await lab.events(s)).length, still = n === last; last = n; await new Promise((ok) => setTimeout(ok, 700)); return still; });
  const paid = await lab.paid(s), events = (await lab.events(s)).length;
  await page.goto(`${lab.base}/#s=${s}&run=${run}&step=1&view=trace`);
  await page.getByRole("button", { name: "Try this step with another prompt" }).click();
  await page.getByRole("button", { name: "Ask again" }).click();
  await page.getByText("the same answer").first().waitFor();
  // The message with the work in it: without it, the model has nothing to do.
  const blocks = page.locator(".play-blocks").first();
  await blocks.getByRole("switch", { name: "Current task" }).click();
  for (const own of await blocks.getByRole("switch", { name: /^Step/ }).all()) await own.click();
  await page.getByRole("button", { name: "Ask again" }).click();
  await page.locator(".play-now .new", { hasText: "it does something else" }).waitFor();
  assert.equal(await page.locator(".play-tries button").count(), 2);
  if (process.env.SHOTS) {
    await page.screenshot({ path: `${process.env.SHOTS}/play-light.png` });
    await page.evaluate(() => { document.documentElement.dataset.theme = "dark"; });
    await page.screenshot({ path: `${process.env.SHOTS}/play-dark.png` });
  }
  assert.deepEqual(await lab.paid(s), paid);
  assert.equal((await lab.events(s)).length, events, "the run has no new event");
  await page.locator(".play-tries button", { hasText: "nothing changed" }).click();
  await page.locator(".play-now .new", { hasText: "the same answer" }).waitFor();
  await page.locator(".play-tries button", { hasText: "without" }).click();
  await page.getByRole("button", { name: "Play it for real from here" }).click();
  await until("the copy is compared with the first run", async () => hash(page, "cmp") === run && hash(page, "s") !== s);
  await page.locator(".compare", { hasText: "not the rules of the shop" }).waitFor();
  assert.deepEqual(problems, []);
  await page.close();
});

test("a text is edited, a block is put back, and a step without an answer says so", async () => {
  type Gone = { no: number; tokens: number; text: string | null };
  const { page, problems, run } = await lab.open("Forgetting safely");
  await page.getByRole("button", { name: "Play", exact: true }).click();
  let step = 0;
  await until("a step was left without something", async () => {
    const { steps } = await lab.get<{ steps: { step: number; cost: number }[] }>(`/api/runs/${run}`);
    for (const s of steps.filter((x) => x.cost > 0)) {
      const { dropped = [] } = await lab.get<{ dropped?: Gone[] }>(`/api/playground/${run}/${s.step}`);
      if (dropped.some((d) => d.text !== null)) { step = s.step; return true; }
    }
    return false;
  }, 40);
  const s = hash(page, "s")!, at = (n: number) => page.goto(`${lab.base}/#s=${s}&run=${run}&step=${n}&view=playground`);
  const now = page.locator(".play-now"), tokens = async (box: string) => Number(/[\d,]+/.exec(await page.locator(box).locator(".play-nums dd").first().innerText())![0].replace(",", ""));
  await at(step);
  await page.locator('.play-blocks [aria-label^="Put back"]:enabled').first().click();
  await page.getByRole("button", { name: "Ask again" }).click();
  await now.locator(".play-nums").waitFor();
  assert.ok((await tokens(".play-now")) > (await tokens(".play-two > div:first-child")), "the block is in the prompt again");
  assert.ok(await page.getByRole("button", { name: "Play it for real from here" }).isDisabled());
  await page.getByText("cannot go along into the real run").waitFor();
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/play-back.png` });

  await page.getByRole("button", { name: "Undo all changes" }).click();
  await page.locator(".play-name", { hasText: "Current task" }).click();
  await page.getByRole("textbox", { name: "Text of Current task" }).fill("TASK: Say hello.");
  await page.locator(".play-name .new", { hasText: "edited" }).waitFor();
  await page.getByRole("button", { name: "Ask again" }).click();
  await page.locator(".play-tries button", { hasText: "Current task edited" }).waitFor();
  await page.getByText("may have none for what you wrote").waitFor();
  assert.notEqual(await tokens(".play-now"), await tokens(".play-two > div:first-child"));
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/play-edit.png` });
  await page.getByRole("button", { name: "Back to the first text" }).click();
  await page.locator(".play-name .new").waitFor({ state: "detached" });

  await page.setViewportSize({ width: 390, height: 844 });
  await at(step);
  await page.reload();
  const ask = page.getByRole("button", { name: "Ask again" });
  await ask.click();
  await now.locator(".play-nums").waitFor();
  await page.waitForTimeout(200);
  // Seen means that nothing lies over it: the page itself is asked what is at that point.
  assert.ok(await now.locator("h2").evaluate((e) => { const r = e.getBoundingClientRect(); return e.contains(document.elementFromPoint(r.x + 5, r.y + r.height / 2)); }), "the answer is in view on a phone");
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/play-phone.png` });
  await at(99);
  await page.getByText(`Run ${run} has no step 99.`).waitFor();
  await page.waitForTimeout(500);
  assert.deepEqual(problems, []);
  await page.close();
});
