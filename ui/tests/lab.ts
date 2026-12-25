// Starts the real lab on a free port with its own empty data folder, and stops all of it again.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { chromium, type Page } from "playwright-core";

export async function startLab() {
  const root = new URL("../../", import.meta.url).pathname;
  const data = mkdtempSync(join(tmpdir(), "glassbox-ui-"));
  // Port 0: the system picks a free one, and the server prints it.
  const lab = spawn(process.env.PYTHON ?? "python3", ["-m", "lab.server", "--port", "0"], { cwd: root, env: { ...process.env, GLASSBOX_DATA: data, PYTHONUNBUFFERED: "1" }, stdio: ["ignore", "pipe", "inherit"] });
  const url = await new Promise<string>((ok, no) => {
    lab.stdout.on("data", (d) => { const at = /http:\/\/\S+/.exec(String(d)); if (at) ok(at[0]); });
    lab.on("exit", (code) => no(new Error(`the lab stopped with ${code}`)));
  });
  return {
    url,
    close: async () => {
      // SIGINT, so the lab stops its own workers and services before it goes.
      const gone = new Promise((ok) => lab.on("exit", ok));
      lab.kill("SIGINT");
      await gone;
      rmSync(data, { recursive: true, force: true });
    },
  };
}

// One browser on one real lab, for a file of tests. What the shop did is always asked of its own rows.
type Payment = { reference: string; amount: number };
export type Row = { state: string; step: number; worker: { id: string; pid: number; state: string } | null };
export async function walk() {
  const lab = await startLab(), browser = await chromium.launch({ channel: "chrome" }), base = lab.url;
  const get = async <T>(path: string) => (await fetch(base + path)).json() as Promise<T>;
  const paid = async (session: string) => (await get<{ bank: { payments: Payment[] } }>(`/api/world?session=${session}`)).bank.payments.map((p) => p.reference).sort();
  const events = (session: string) => get<{ type: string; run_id: string | null; summary: string }[]>(`/api/events?session=${session}&after=0`);
  // Opens a lesson from the first page. Another one may still be at work: all share one clock, so the app asks.
  const open = async (title: string) => {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } }), problems: string[] = [];
    page.setDefaultTimeout(20000);
    page.on("pageerror", (e) => problems.push(e.message));
    page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
    await page.addInitScript(() => localStorage.setItem("met", "yes"));
    await page.goto(base);
    await page.locator(".l", { hasText: title }).click();
    const s = await arrive(page, null), run = (await get<{ runs: { id: string }[] }>(`/api/sessions/${s}`)).runs[0]!.id;
    return { page, problems, s, run, row: () => get<Row>(`/api/runs/${run}`) };
  };
  return { base, get, paid, events, open, close: async () => { await browser.close(); await lab.close(); } };
}
export const hash = (p: Page, k: string) => new URLSearchParams(new URL(p.url()).hash.slice(1)).get(k);
export const until = async (what: string, ok: () => Promise<boolean>, seconds = 25) => {
  for (const end = Date.now() + seconds * 1000; Date.now() < end; ) { if (await ok()) return; await new Promise((r) => setTimeout(r, 60)); }
  assert.fail(`never happened: ${what}`);
};
// Waits until the address holds another session than `old`, and answers the question about the other lesson.
export async function arrive(page: Page, old: string | null): Promise<string> {
  const stop = page.locator("dialog").getByRole("button", { name: /^Stop/ });
  await until("a new session is open", async () => { if (await stop.count()) await stop.click().catch(() => {}); return !!hash(page, "s") && hash(page, "s") !== old; });
  return hash(page, "s")!;
}
export const alive = (pid: number) => { try { process.kill(pid, 0); return true; } catch { return false; } };
export const smash = async (page: Page, what: RegExp, how?: RegExp) => { await page.getByRole("button", { name: /^Break something/ }).click(); await page.getByRole("button", { name: what }).click(); if (how) await page.getByRole("button", { name: how }).click(); };
