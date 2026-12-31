// Exercise only the static production export. No lab server, external requests or local app state.
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { createServer } from "node:http";
import path from "node:path";
import { test } from "node:test";
import { chromium } from "playwright-core";
import type { Example } from "../src/lib/recording.ts";

const root = path.resolve(import.meta.dirname, "../../website/out");
const prefix = process.env.DOCS_BASE_PATH ?? "/glassbox";
const types: Record<string, string> = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css",
  ".svg": "image/svg+xml", ".json": "application/json", ".woff2": "font/woff2", ".png": "image/png" };

test("read the published lab, compare both outcomes and follow every recording", async (t) => {
  const problems: string[] = [], requests: string[] = [];
  const server = createServer((req, res) => {
    const route = new URL(req.url!, "http://localhost").pathname;
    const name = decodeURIComponent(route.slice(prefix.length + 1)) || "index.html";
    const file = path.resolve(root, name);
    const found = [file, file + ".html"].find((f) => f.startsWith(root + path.sep) && existsSync(f) && statSync(f).isFile());
    if ((route !== prefix && !route.startsWith(prefix + "/")) || !found) {
      problems.push(route);
      res.writeHead(404).end();
      return;
    }
    requests.push(name);
    // Some hosts decode gzip in the browser. Exercise both delivery modes in every lesson.
    if (name.endsWith("-summary.gz")) res.setHeader("Content-Encoding", "gzip");
    res.writeHead(200, { "Content-Type": types[path.extname(found)] ?? "application/octet-stream" }).end(readFileSync(found));
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => server.close());
  const addr = server.address();
  assert(addr && typeof addr !== "string");
  const origin = "http://127.0.0.1:" + addr.port;
  const site = origin + prefix;
  const browser = await chromium.launch({ channel: "chrome", args: ["--enable-gpu", "--disable-software-rasterizer"] });
  t.after(() => browser.close());
  const p = await browser.newPage({ viewport: { width: 1840, height: 1100 } });
  p.setDefaultTimeout(5000);
  const button = (name: string) => p.getByRole("button", { name, exact: true });
  const snap = async (name: string) => {
    if (process.env.GLASSBOX_EVIDENCE) await p.screenshot({ path: path.join(process.env.GLASSBOX_EVIDENCE, name + ".png") });
  };
  p.on("pageerror", (e) => problems.push(e.message));
  p.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
  await p.route("**/*", (r) => {
    const url = new URL(r.request().url());
    if (url.origin === origin && !url.pathname.includes("/api/") && ["GET", "HEAD"].includes(r.request().method())) return r.continue();
    problems.push(r.request().method() + " " + url.origin + url.pathname);
    return r.abort();
  });
  await p.goto(site + "/");
  await p.evaluate(() => document.fonts.ready);
  await snap("home");
  await p.getByText("Explore the lab", { exact: true }).click();
  await p.locator(".tree").waitFor();
  assert.equal(p.url(), site + "/lab");
  assert.match(await p.title(), /2. Killed halfway/);
  assert.deepEqual(requests.filter((n) => n.endsWith(".gz")), ["recorded/2-2-summary.gz", "recorded/2-2-r1.gz"]);
  assert.match(await p.locator(".story").innerText(), /took over/i);
  await snap("desktop");
  for (const width of [320, 360, 768, 1024, 1280, 390]) {
    await p.setViewportSize({ width, height: 844 });
    if (width < 960) await button("Step 1").waitFor();
    else await p.locator(".inspector").waitFor();
    const overflow = await p.locator(".stage, .record-head, .transport, .compare-actions, .inline-tabs").evaluateAll(
      (els) => els.filter((el) => el.scrollWidth > el.clientWidth + 1).map((el) => el.className));
    assert.deepEqual(overflow, [], "Fits at " + width);
    if (width >= 768) {
      const bars = await p.locator(".bars").boundingBox(), axis = await p.locator(".axis").boundingBox();
      assert(bars && axis && bars.y + bars.height <= axis.y + 1, "Cache chart clears the time axis at " + width);
    }
  }
  await snap("mobile");
  await button("Step 1").click();
  await p.locator(".inspector").waitFor();
  await snap("mobile-step");
  await button("Chat").click();
  await p.locator(".transcript").waitFor();
  await button("Shop").click();
  await p.locator(".shop").waitFor();
  await snap("mobile-shop");
  await button("Trace").click();
  await p.setViewportSize({ width: 1440, height: 940 });
  await p.locator('[data-tip="cost"]').click();
  await p.locator(".costs", { hasText: "cache" }).waitFor();
  await p.locator('[data-tip="group-rules"]').click();
  await p.locator("pre", { hasText: "Pay each invoice once" }).first().waitFor();
  await button("Show the raw prompt").click();
  const prompt = p.locator(".raw + .open pre");
  await prompt.waitFor();
  assert.equal(JSON.parse(await prompt.innerText()).model, "sim");
  await snap("prompt");
  await p.locator("#part-chose").click();
  await p.locator("#part-chose[aria-selected=true]").waitFor();
  await button("Next step").click();
  await p.getByText("Step 2 of 4").waitFor();
  await p.keyboard.press("3");
  await p.locator('#part-happened[aria-selected="true"]').waitFor();
  await p.reload();
  await p.locator('[aria-label="Step 2"] #part-happened[aria-selected="true"]').waitFor();
  await p.keyboard.press("ArrowDown");
  await p.getByText("Step 3 of 4").waitFor();
  await p.keyboard.press("4");
  await p.locator('[aria-label="Step 3"] #part-saved[aria-selected="true"]').waitFor();
  await button("Show the shop as it was after this step").click();
  await p.locator(".shop .note", { hasText: "As it was" }).waitFor();
  await button("Show the final shop").click();
  await button("Trace").click();
  await button("Previous step").click();
  await p.locator('[aria-label="Step 2"] #part-saved').waitFor();
  for (const mode of ["Timeline", "Workers", "Steps"]) {
    await button(mode).click();
    await p.locator('.strip-bar [aria-pressed="true"]', { hasText: mode }).waitFor();
    if (mode === "Workers") await snap("workers");
  }
  await p.locator('[data-group="budget"]').click();
  await p.locator(".panel-of .spent").waitFor();
  await snap("budget");
  await p.keyboard.press("Escape");
  await button("Replay").click();
  await button("Pause").click();
  await button("Resume").click();
  await p.getByText("Step 2 of 4").waitFor();
  await button("Reset").click();
  await p.getByText("Step 1 of 4").waitFor();
  await button("Shop").click();
  const sent = p.locator(".shop section", { hasText: "Mail sent" }).locator("tbody tr");
  await sent.first().waitFor();
  assert.equal(await sent.count(), 1);
  await snap("once");
  await button("Compare runs").click();
  await p.locator("dialog[open]").waitFor();
  await snap("compare");
  await p.locator(".version", { hasText: "No intent is written" }).click();
  await p.getByText("Step 1 of 5").waitFor();
  await button("Shop").click();
  await sent.nth(1).waitFor();
  assert.equal(await sent.count(), 2);
  await snap("twice");
  await sent.first().locator("button").click();
  await p.locator('#part-happened[aria-selected="true"]').waitFor();
  const lessons: Example[] = JSON.parse(readFileSync(path.join(root, "recorded/lessons.json"), "utf8"));
  assert.equal(lessons.length, 23);
  const files = readdirSync(path.join(root, "recorded"));
  for (const l of lessons) {
    assert(existsSync(path.join(root, l.page.replace(/\.md$/, ".html"))));
    for (const [i, v] of l.variants.entries()) {
      const key = l.id + "-" + (i + 1);
      const link = site + "/lab#lesson=" + l.id + "&variant=" + (i + 1);
      await p.goto(link);
      await p.locator(".coach b", { hasText: v.name }).waitFor();
      assert.equal(await p.getByLabel("Choose a lesson").inputValue(), l.id);
      await p.locator(".tree").waitFor();
      await p.locator(".inspector .four").waitFor();
      for (const file of files.filter((f) => f.startsWith(key + "-r") && f !== key + "-r1.gz")) {
        const run = file.slice(key.length + 1, -3);
        const loaded = p.waitForResponse(site + "/recorded/" + file);
        await p.goto(link + "&run=" + run);
        assert((await loaded).ok());
        await p.locator(".inspector .four").waitFor();
      }
    }
  }
  assert.equal(new Set(requests.filter((n) => n.endsWith(".gz"))).size, files.filter((f) => f.endsWith(".gz")).length);
  await p.getByLabel("Choose a lesson").selectOption("12");
  await p.locator('[data-tip="run-1"]').click();
  await p.locator('[data-tip="run-1"][aria-pressed="true"]').waitFor();
  assert.equal(await p.evaluate(() => localStorage.length), 0);
  assert.deepEqual(problems, []);
});
