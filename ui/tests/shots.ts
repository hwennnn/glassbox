// Takes pictures of the main screens in both themes, for looking at. Not a test.
import { mkdirSync } from "node:fs";
import { chromium } from "playwright-core";
import { start } from "../fixtures/server.ts";

const out = new URL("../shots/", import.meta.url).pathname;
mkdirSync(out, { recursive: true });
const own = process.env.BASE ? null : await start();
const base = process.env.BASE ?? own!.url;
const post = (p: string, b: unknown) => fetch(base + p, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(b) }).then((r) => r.json());
const browser = await chromium.launch({ channel: "chrome" });
try {
  const { session_id: s, run_ids } = await post("/api/sessions", { lesson: "killed-halfway" });
  const run = run_ids[0];
  await post(`/api/runs/${run}/control`, { action: "play" });
  await new Promise((r) => setTimeout(r, 11000));
  for (const theme of ["light", "dark"] as const) {
    const page = await browser.newPage({ viewport: { width: 1600, height: 1000 }, colorScheme: theme });
    page.on("console", (m) => m.type() === "error" && console.log(theme, m.text()));
    page.on("pageerror", (e) => console.log(theme, e.message));
    const shot = async (name: string, hash: string, w = 1600, before?: () => Promise<unknown>) => {
      await page.setViewportSize({ width: w, height: w < 1000 ? 900 : w === 1280 ? 800 : 1000 });
      await page.goto(`${base}/#${hash}`);
      await page.waitForTimeout(500);
      await before?.();
      await page.waitForTimeout(150);
      await page.screenshot({ path: `${out}${name}-${theme}.png` });
    };
    const at = `s=${s}&run=${run}`;
    await shot("1-lessons", "");
    await shot("2-trace-approval", at);
    await shot("3-step-crash", `${at}&step=11&tab=phases`);
    await shot("4-step-context", `${at}&step=17&tab=context`, 1600, () => page.locator(".block", { hasText: "Plan" }).first().click());
    await shot("5-context-1280", `${at}&step=18&tab=context`, 1280);
    await shot("6-why", `${at}&step=20&tab=why`);
    await shot("7-actions-1280", `${at}&step=11&tab=actions`, 1280);
    await shot("8-bot", `${at}&view=bot`);
    await shot("9-improve", `${at}&view=improve`);
    await shot("10-narrow", at, 900);
    await shot("11-guards", at, 1280, () => page.getByRole("button", { name: /^Guards/ }).click());
    await page.close();
  }
} finally {
  await browser.close();
  await own?.close();
}
console.log(out);
