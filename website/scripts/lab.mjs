// Build the recorded lab with the website's dependencies. The local app and its HTTP client stay out.
import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { gunzipSync, gzipSync } from 'node:zlib';
import { build } from 'esbuild';
import { lab } from '../../ui/src/api/adapt.ts';
import { outcome } from '../../ui/src/lib/recording.ts';

const site = path.resolve(import.meta.dirname, '..');
const base = process.env.DOCS_BASE_PATH ?? '/glassbox';
const input = path.join(site, 'recordings');
const destination = path.join(site, process.argv.includes('--dev') ? 'public' : 'out');
const output = path.join(destination, 'recorded');
const approved = JSON.parse(readFileSync(path.join(input, 'review.json'), 'utf8'));
function read(key) {
  const data = key === 'lessons' ? readFileSync(path.join(input, 'lessons.json'))
    : gunzipSync(readFileSync(path.join(input, key + '.json.gz')));
  if (createHash('sha256').update(data).digest('hex') !== approved[key]) throw Error(`Unreviewed recording: ${key}`);
  return JSON.parse(data);
}
const lessons = read('lessons');
if (lessons.length !== 23 || lessons.some((l, i) => l.number !== i + 1)) throw Error('Expected lessons 1–23');
const catalog = lab({
  lessons: lessons.map(l => ({
    ...l, look_at: [], faults: [], variants: l.variants.map(v => ({ ...v, expect: '' })),
  })),
  guards: {}, faults: { crash: {}, service: {} }, live_model: null,
});
mkdirSync(output, { recursive: true });
let variants = 0, runs = 0, steps = 0;
for (const lesson of catalog.lessons) {
  lesson.ends = lesson.variants.map((_, i) => {
    const key = `${lesson.n}-${i + 1}`;
    const { summary, ...details } = read(key);
    if (summary.session.model !== 'sim' || summary.session.lesson !== lesson.n) throw Error(`Invalid session: ${key}`);
    variants++;
    const save = (name, value) => {
      const bytes = gzipSync(JSON.stringify(value), { level: 9 });
      writeFileSync(path.join(output, `${key}-${name}.gz`), bytes);
    };
    for (const run of summary.runs) {
      const data = details[run.id];
      if (!/^r\d+$/.test(run.id) || !data.steps.length || data.steps.length !== run.steps.length) throw Error(`Missing steps: ${key}`);
      for (const [index, step] of data.steps.entries()) {
        if (step.run_id !== run.id || step.step !== run.steps[index].step || (step.call && step.call.mode !== 'sim'))
          throw Error(`Unexpected step: ${key}`);
        const refs = step.context ? [step.context.request_ref, ...step.context.blocks.map(b => b.text_ref)] : [];
        if (step.call) refs.push(step.call.reply_ref);
        for (const ref of refs) {
          if (createHash('sha256').update(data.texts[ref]).digest('hex') !== ref) throw Error(`Missing or edited text: ${key}`);
        }
        steps++;
      }
      save(run.id, data);
      runs++;
    }
    save('summary', summary);
    return outcome(summary);
  });
}
writeFileSync(path.join(output, 'lessons.json'), JSON.stringify(catalog.lessons));
console.log(`Recorded lab: ${lessons.length} lessons, ${variants} variants, ${runs} runs, ${steps} steps`);

await build({
  entryPoints: [path.join(site, '../ui/src/recorded.tsx')],
  bundle: true, minify: true, jsx: 'automatic', target: 'es2022', format: 'esm',
  outdir: output, entryNames: 'viewer',
  define: { 'process.env.NODE_ENV': '"production"', __SITE__: JSON.stringify(base) },
  alias: { react: path.join(site, 'node_modules/react'), 'react-dom': path.join(site, 'node_modules/react-dom') },
  plugins: [{
    name: 'offline',
    setup(b) {
      b.onResolve({ filter: /\/api\/client\.ts$/ }, () => ({ path: 'offline', namespace: 'offline' }));
      b.onLoad({ filter: /.*/, namespace: 'offline' }, () => ({
        contents: 'export const api = {}; export function blobText() { throw Error("Missing recording"); }',
      }));
    },
  }],
});
const js = 'viewer.js', css = 'viewer.css';
const version = (name) => createHash('sha256').update(readFileSync(path.join(output, name))).digest('hex').slice(0, 12);
if (readdirSync(output).length !== runs + variants + 3) throw Error('Unexpected files in the generated recorded lab');
if (/\/api\/|EventSource|WebSocket/.test(readFileSync(path.join(output, js), 'utf8'))) throw Error('Live client in static lab');
writeFileSync(path.join(destination, 'lab.html'), `<!doctype html>
<html lang="en" data-theme="dark"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'none'">
<title>Explore the lab · Glassbox</title>
<link rel="stylesheet" href="${base}/recorded/${css}?v=${version(css)}">
<script type="module" src="${base}/recorded/${js}?v=${version(js)}"></script></head>
<body><div id="root"><p>Opening the recorded simulation… <a href="${base}/docs">Read the guide</a></p></div></body></html>`);
