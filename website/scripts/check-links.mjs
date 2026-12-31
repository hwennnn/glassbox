// After a build: every link inside the site leads to a page, and every #part to a heading on it.
// Links to other sites are counted, not opened: a check must not fail because somebody else is down.
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import path from 'node:path';

const out = path.join(import.meta.dirname, '..', 'out');
const base = process.env.DOCS_BASE_PATH ?? '/glassbox';

const files = readdirSync(out, { recursive: true }).map(String).filter((f) => f.endsWith('.html'));
const pages = new Map(files.map((f) => [f, readFileSync(path.join(out, f), 'utf-8')]));
const idsOf = new Map();
const ids = (file) => {
  if (!idsOf.has(file)) idsOf.set(file, new Set([...pages.get(file).matchAll(/\sid="([^"]+)"/g)].map((m) => m[1])));
  return idsOf.get(file);
};
/** The file that serves an address, as GitHub Pages looks it up. */
const fileOf = (address) =>
  [address, `${address}.html`, path.join(address, 'index.html')].find((f) => existsSync(path.join(out, f)) && statSync(path.join(out, f)).isFile());

const broken = [];
let inside = 0;
const outside = new Set();
for (const [file, html] of pages) {
  const text = html.replace(/<script\b.*?<\/script>/gs, '');
  // The guide must work from the export alone, including a visitor landing on a lesson.
  if (file === 'index.html' && !text.includes(`href="${base}/docs">Read the guide</a>`)) {
    broken.push('The home page has no direct link to the guide');
  }
  if (file === 'index.html' && !text.includes(`href="${base}/lab" class="button button-first">Explore the lab</a>`)) {
    broken.push('The home page has no primary link to the recorded lab');
  }
  if (file.startsWith('docs/lessons/')) {
    const article = text.match(/<article\b.*?<\/article>/s)?.[0] ?? '';
    const recording = article.indexOf('Recorded run');
    const command = article.indexOf('uv run python -m lab.lessons run ');
    if (recording < 0 || command < recording || !article.includes('id="questions"')) {
      broken.push(`${file}: expected a recorded run before the local command and questions`);
    }
  }
  for (const [, raw] of text.matchAll(/\s(?:href|src)="([^"]+)"/g)) {
    const link = raw.replace(/&amp;/g, '&');
    if (/^(data|mailto):/.test(link)) continue;
    if (/^https?:/.test(link)) {
      outside.add(link);
      continue;
    }
    inside += 1;
    const [address, hash] = link.split('#');
    let target = file;
    if (address) {
      const bare = decodeURI(address.split('?')[0]);
      if (bare !== base && !bare.startsWith(`${base}/`)) {
        broken.push(`${file}: ${link} is outside ${base}`);
        continue;
      }
      target = fileOf(bare.slice(base.length).replace(/^\//, '') || 'index.html');
    }
    if (!target) broken.push(`${file}: ${link} leads nowhere`);
    else if (hash && target.endsWith('.html') && !ids(target).has(decodeURIComponent(hash))) broken.push(`${file}: ${link} names no heading`);
  }
}
// llms.txt is for programs, and they follow its links too.
for (const [, link] of readFileSync(path.join(out, 'llms.txt'), 'utf-8').matchAll(/\]\((\/[^)]+)\)/g)) {
  inside += 1;
  if (!link.startsWith(`${base}/`) || !fileOf(link.slice(base.length + 1))) broken.push(`llms.txt: ${link} leads nowhere`);
}
if (pages.size < 10) broken.push(`only ${pages.size} pages in out/`);
console.log(`${pages.size} pages, ${inside} links inside the site, ${outside.size} to other sites (not opened)`);
if (broken.length) {
  console.error([...new Set(broken)].join('\n'));
  process.exit(1);
}
