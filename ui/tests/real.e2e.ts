// The owner's path on the real lab: its server, its workers, its bank. A kill here is a real SIGKILL.
// Whether money moved is asked of the bank's own rows, never of the screen.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { alive, arrive, hash, smash, until, walk } from "./lab.ts";

let lab: Awaited<ReturnType<typeof walk>>;
before(async () => { lab = await walk(); });
after(async () => { await lab?.close(); });
const SIX = ["INV-201", "INV-202", "INV-203", "INV-204", "INV-205", "INV-206"];

test("lesson 1: step, read what it saw, kill, approve, and run it again without a block", async () => {
  const { page, problems, s, row, run } = await lab.open("First run");
  const tree = page.locator(".tree");

  // One step, and the exact text the model was given in it.
  await page.getByRole("button", { name: "One step" }).click();
  await tree.locator('[data-tip="step-1"]').click();
  await page.locator('[data-tip="group-rules"]').click();
  const detail = await lab.get<{ context: { blocks: { layer: string; text_ref: string }[] } }>(`/api/runs/${run}/steps/1`);
  const text = await (await fetch(`${lab.base}/api/blobs/${detail.context.blocks.find((b) => b.layer === "rules")!.text_ref}`)).text();
  await page.locator("pre", { hasText: text.split("\n").find((l) => l.trim().length > 12)!.trim() }).first().waitFor();
  await page.keyboard.press("Escape");

  // Between two steps a paused run needs no worker, so the first one leaves. Wait for that: whoever presses Play
  // sooner keeps worker 1, and whoever presses it later gets worker 2, and the tree names the one that died.
  await until("worker 1 has left", async () => (await lab.events(s)).some((e) => e.type === "worker.gone"));

  // Kill it in the middle of the work. Another worker goes on from the journal.
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await until("a first payment", async () => (await lab.paid(s)).length > 0);
  const first = (await row()).worker!;
  assert.ok(alive(first.pid));
  await smash(page, /^Kill the worker/);
  await until("the process is gone", async () => !alive(first.pid));
  await tree.getByText("Worker 2 was killed").waitFor();
  await tree.getByText("Worker 3 took over").waitFor();
  const ask = page.getByRole("article", { name: "It asks you" });
  await ask.getByText("£640.00", { exact: true }).waitFor();
  assert.deepEqual(await lab.paid(s), SIX.slice(0, 4), "each paid one time, and the big one not yet");

  await ask.getByRole("button", { name: "Approve" }).click();
  await until("the run is done", async () => (await row()).state === "done", 60);
  assert.deepEqual(await lab.paid(s), SIX);
  await page.getByRole("status").getByText("Done", { exact: true }).waitFor();

  // A payment in the shop leads to the step that made it, and from there to another life of the run.
  await page.locator('.side [data-tip="tab-shop"]').click();
  assert.equal(await page.locator(".shop").getByText(/twice|2 times/).count(), 0);
  await page.locator(".shop tr", { hasText: "INV-205" }).first().click();
  await until("the payment opens its step", async () => Number(hash(page, "step")) > 13);
  await page.getByRole("tab", { name: /^Saw/ }).click();
  await page.locator('[data-tip="group-facts"]').click();
  await page.getByTitle("See what it does without the exact numbers.").click();
  await arrive(page, s);
  await page.getByText(/They part at step|No difference/).first().waitFor();
  assert.equal((await lab.paid(s)).length, 6, "the copy pays from its own bank");
  assert.deepEqual(problems, []);
  await page.close();
});

test("lesson 13: a file changes, the bot is told with the next message, and stops promising", async () => {
  const { page, problems, s } = await lab.open("A bot with a home");
  const texts = async () => (await lab.get<{ texts: { body: string }[] }>(`/api/world?session=${s}`)).texts.map((t) => t.body);
  await page.locator(".hint").click();
  await until("a first promise", async () => (await texts()).some((t) => /Tuesday/.test(t)));
  await page.locator('.side [data-tip="tab-bot"]').click();
  const soul = page.locator(".files-of button", { hasText: "SOUL.md" });
  await soul.waitFor();
  if ((await soul.getAttribute("aria-expanded")) !== "true") await soul.click();
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  const box = page.getByRole("textbox", { name: /SOUL\.md/ });
  await box.fill(`${(await box.inputValue()).trimEnd()}\nNever promise a delivery date.\n`);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await page.getByText(/old copy/).first().waitFor();
  await page.locator('.side [data-tip="tab-trace"]').click();
  await page.locator(".hint", { hasText: "wrapping paper" }).click();
  await until("a second answer", async () => (await texts()).length === 2);
  assert.doesNotMatch((await texts())[1]!, /Tuesday/);
  assert.deepEqual(problems, []);
  await page.close();
});

test("lesson 16: cases, a change that passes the gate, half of the new runs, and back; then every step in Explore", async () => {
  const { page, problems, s } = await lab.open("Getting better");
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await until("the month of jobs is over", async () => (await lab.get<{ runs: { state: string }[] }>(`/api/sessions/${s}`)).runs.every((r) => ["done", "failed", "cancelled"].includes(r.state)), 75);
  await page.locator('[data-tip="scan"]').click();
  await page.locator('[data-tip="keep"]').click();
  await page.locator('[data-tip="next-change"]').click();
  await page.locator('[data-tip="try-read_back"] button').click();
  await page.getByText("It may ship").first().waitFor();
  // Many cases that changed in the same way are one row, which opens to them.
  const many = page.locator(".fold").first(), rows = page.locator("tr.inside");
  assert.equal(await rows.count(), 0);
  const said = Number(/(\d+) of \d+ mended/.exec(await page.locator("tr", { has: many }).innerText())![1]);
  await many.click();
  assert.equal(await rows.count(), said);
  await page.locator('[data-tip="canary"]').click();
  type V = { versions: { version: string; state: string; runs: number; share: number }[] };
  const view = () => lab.get<V>(`/api/improve?session=${s}`);
  await until("new jobs ran with it", async () => (await view()).versions.some((v) => v.state === "canary" && v.runs > 0));
  await page.getByRole("button", { name: "Take it back" }).click();
  await until("the old version has all new jobs again", async () => (await view()).versions.find((v) => v.version === "v1")!.share === 1);

  // Explore: the rows, the bars and the total of "What went wrong" are one number, and a row opens its step.
  await page.locator('.side [data-tip="tab-explore"]').click();
  await page.getByRole("button", { name: "What went wrong" }).click();
  await until("the filter is in the address", async () => /wrong=1/.test(hash(page, "x") ?? ""));
  const total = (await lab.get<{ total: { steps: number } }>("/api/explore?wrong=1")).total.steps;
  assert.ok(total > 0);
  await page.getByText(new RegExp(`^${total} steps? in`)).waitFor();
  await page.locator(".grid tbody tr").first().click();
  await page.getByRole("button", { name: "Open the trace" }).click();
  await until("the trace is open", async () => hash(page, "view") === "trace" && !!hash(page, "step"));
  await page.goBack();
  await page.locator('[data-tip="sql"]').click();
  await page.getByLabel("The question in SQL").fill("SELECT lesson, count(*) AS steps FROM steps GROUP BY lesson");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await page.locator(".answer td", { hasText: /^16$/ }).first().waitFor();
  await page.getByLabel("The question in SQL").fill("DELETE FROM steps");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await page.getByRole("alert").waitFor();
  assert.deepEqual(problems.filter((p) => !/400/.test(p)), [], "only the refused question is an error");
  await page.close();
});
