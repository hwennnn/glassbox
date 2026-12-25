// Takes the pictures of the app for the front page and the README, light and dark, from a real run.
//
//   GLASSBOX_DATA=$(mktemp -d) ./run --port 4800      (in another window)
//   node website/scripts/shoot-app.mjs http://127.0.0.1:4800
//
// It plays lesson 3 with its guards on, until the agent has a question for you, and opens the step
// that was cut off. It needs `npm ci` in ui/ and Google Chrome.
import { createRequire } from 'node:module';
import { mkdirSync } from 'node:fs';
import path from 'node:path';

const root = path.join(import.meta.dirname, '..', '..');
const { chromium } = createRequire(path.join(root, 'ui/'))('playwright-core');
const app = process.argv[2];
if (!app) throw new Error('say where the app runs: http://127.0.0.1:4800');
const out = path.join(root, 'website', 'public', 'img');
mkdirSync(out, { recursive: true });

const call = async (address, body) => {
  const answer = await fetch(`${app}/api/${address}`, body && { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  if (!answer.ok) throw new Error(`${address}: ${answer.status} ${await answer.text()}`);
  return answer.json();
};
const lesson = process.argv[3] ?? '3', variant = Number(process.argv[4] ?? 1), step = process.argv[5] ?? '1';
const { session_id, run_ids } = await call('sessions', { lesson, variant });
for (let i = 0; ; i++) {
  const run = await call(`runs/${run_ids[0]}`);
  const state = run.state ?? run.run?.state;
  if (['needs_you', 'done', 'failed'].includes(state)) break;
  if (i > 60) throw new Error(`the run is still ${state}`);
  await new Promise((r) => setTimeout(r, 1000));
}

const browser = await chromium.launch({ channel: 'chrome' });
for (const theme of ['light', 'dark']) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  await page.addInitScript((t) => { localStorage.setItem('met', 'yes'); localStorage.setItem('theme', t); }, theme);
  await page.goto(`${app}/#s=${session_id}&step=${step}`);
  await page.getByRole('tablist', { name: 'Parts of the step' }).waitFor();
  // The bar at the top shows dots until its numbers are there.
  await page.waitForFunction(() => !/(Context|Budget|Guards|Health)\s*(…|\.\.\.)/.test(document.body.innerText), null, { timeout: 20000 });
  await page.waitForTimeout(1000);
  await page.screenshot({ path: path.join(out, `app-${theme}.png`) });
}
await browser.close();
console.log(`website/public/img/app-light.png and app-dark.png, from ${session_id}`);
