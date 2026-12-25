// Takes the picture for shared links to the home page (public/img/home.png) from the page itself.
//
//   npm run dev -- -p 4820      (in another window)
//   node scripts/shoot-home.mjs http://127.0.0.1:4820/glassbox
//
// It needs `npm ci` in ui/ and Google Chrome, like shoot-app.mjs.
import { createRequire } from 'node:module';
import path from 'node:path';

const root = path.join(import.meta.dirname, '..', '..');
const { chromium } = createRequire(path.join(root, 'ui/'))('playwright-core');
const site = process.argv[2];
if (!site) throw new Error('say where the site runs: http://127.0.0.1:4820/glassbox');

const browser = await chromium.launch({ channel: 'chrome' });
const page = await browser.newPage({ viewport: { width: 1200, height: 630 }, colorScheme: 'light' });
await page.goto(site);
await page.addStyleTag({
  content: `
    html { scrollbar-gutter: auto; }
    body { overflow: hidden; }
    #nd-nav, .hero-words, .case-panel, .start, .edge, .band, .foot, nextjs-portal { display: none !important; }
    .hero h1 { font-size: 66px; padding-top: 30px; }
    .case { width: 1040px; margin: -14px auto 0 !important; }`,
});
await page.evaluate(() => document.fonts.ready);
await page.screenshot({ path: path.join(root, 'website', 'public', 'img', 'home.png') });
await browser.close();
