// Takes the pictures of the app for the front page, the README and the docs, from real runs.
//
//   GLASSBOX_DATA=$(mktemp -d) ./run --port 4800      (in another window, with an empty folder)
//   node website/scripts/shoot-app.mjs http://127.0.0.1:4800
//
// It plays some lessons, kills a worker of a fleet and runs the stress test, so it takes a few
// minutes. It needs `npm ci` in ui/ and in website/, and Google Chrome.
import { createRequire } from 'node:module';
import { mkdirSync } from 'node:fs';
import path from 'node:path';

const root = path.join(import.meta.dirname, '..', '..');
const { chromium } = createRequire(path.join(root, 'ui/'))('playwright-core');
const sharp = createRequire(path.join(root, 'website/'))('sharp'); // it comes with Next
const app = process.argv[2];
if (!app) throw new Error('say where the app runs: http://127.0.0.1:4800');
const out = path.join(root, 'website', 'public', 'img');
mkdirSync(out, { recursive: true });

const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const call = async (address, body) => {
  const answer = await fetch(`${app}/api/${address}`, body && { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  if (!answer.ok) throw new Error(`${address}: ${answer.status} ${await answer.text()}`);
  return answer.json();
};
const until = async (what, seconds, ok) => {
  for (let i = 0; i < seconds * 2; i++) {
    const seen = await ok();
    if (seen) return seen;
    await pause(500);
  }
  throw new Error(`never happened: ${what}`);
};
const play = async (lesson, variant) => {
  const { session_id, run_ids } = await call('sessions', { lesson, variant });
  await until(`lesson ${lesson} rests`, 60, async () => {
    const runs = await Promise.all(run_ids.map((id) => call(`runs/${id}`)));
    return runs.every((r) => ['needs_you', 'done', 'failed', 'cancelled'].includes(r.state));
  });
  return session_id;
};

const browser = await chromium.launch({ channel: 'chrome' });
/** One view by day and by night, with the same data on both: it goes on until nothing moved in between. */
const shoot = async (day, night, address, ready) => {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  await page.addInitScript(() => { localStorage.setItem('met', 'yes'); localStorage.setItem('theme', 'light'); });
  await page.goto(`${app}/#${address}`);
  await ready?.(page);
  await pause(1500);
  const take = async (theme) => {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    await pause(300); // colours that fade
    return { text: await page.evaluate(() => document.body.innerText), picture: await page.screenshot() };
  };
  const pair = await until(`${day} holds still`, 60, async () => {
    const [light, dark] = [await take('light'), await take('dark')];
    const after = await page.evaluate(() => document.body.innerText);
    return light.text === dark.text && dark.text === after && [light, dark];
  });
  await page.close();
  for (const [i, name] of [day, night].entries()) {
    // Flat colours and text: 256 colours look the same, and take a third of the bytes.
    const { size } = await sharp(pair[i].picture).png({ palette: true, quality: 95, effort: 10 }).toFile(path.join(out, `${name}.png`));
    console.log(`website/public/img/${name}.png ${Math.round(size / 1024)} kB`);
  }
};
// The bar at the top shows dots until its numbers are there.
const withBar = async (page) => {
  await page.getByRole('tablist', { name: 'Parts of the step' }).waitFor();
  await page.waitForFunction(() => !/(Context|Budget|Guards|Health)\s*(…|\.\.\.)/.test(document.body.innerText), null, { timeout: 20000 });
};

await play('2', 1);
await play('9', 0);
await play('3', 0); // paid twice: this is what the alert is about
const trace = await play('3', 1);
await shoot('app-light', 'app-dark', `s=${trace}&step=1`, withBar);
await until('an alert', 20, async () => (await call('alerts')).fired);
await shoot('monitor', 'monitor-dark', 'view=monitor');

await call('fleet', { agents: 12, workers: 4 });
await pause(4000);
await call('fleet/workers/2/kill', {});
await pause(6000);
await shoot('fleet', 'fleet-dark', 'view=fleet');
await call('fleet/stop', {});

await call('stress/run', {});
await until('the end of the stress test', 240, async () => { const { job } = await call('stress'); return job && !job.running; });
await shoot('stress', 'stress-dark', 'view=stress');
await browser.close();
