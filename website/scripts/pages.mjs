// Writes content/docs/ from the Markdown in the repository, which stays the one source.
// Runs before `next dev`, `next build` and the type check. content/docs/ is not committed.
//
// A file of docs/ becomes a page. Two pages are one section of a longer file: see `section`.
// A new file needs nothing here: every docs/lessons/NN-name.md is a lesson, and every other new
// docs/NAME.md is a page under "How it works", with its first sentence as the description.
import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const website = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const root = path.join(website, '..');
const out = path.join(website, 'content', 'docs');
const repo = 'https://github.com/hwennnn/glassbox/blob/main';

const lessonFiles = readdirSync(path.join(root, 'docs', 'lessons')).filter((f) => /^\d\d-.+\.md$/.test(f)).sort();

const own = ['README', 'START', 'ONE-STEP', 'BLOCKS', 'TRACES', 'ORCA-BOTS', 'MONITOR', 'STRESS', 'PLAYGROUND', 'ARCHITECTURE', 'LIMITS'];
const others = readdirSync(path.join(root, 'docs')).filter((f) => f.endsWith('.md') && !own.includes(f.slice(0, -3))).sort();

/** One entry per page. `section` is the heading of the part of the file that is the page. */
const pages = [
  { from: 'docs/README.md', to: 'index', about: 'What to read first, and every lesson with its question.' },
  { from: 'docs/START.md', to: 'start', about: 'Start the app with one command, or run a lesson in the terminal.' },
  { from: 'docs/ONE-STEP.md', to: 'one-step', about: 'A single step of the agent, through every phase and file.' },
  ...lessonFiles.map((file) => ({ from: `docs/lessons/${file}`, to: `lessons/${file.slice(0, -3)}` })),
  { from: 'docs/BLOCKS.md', to: 'how/blocks', about: 'What stands in the prompt, and which part changes what the model does.' },
  { from: 'docs/TRACES.md', to: 'how/traces', about: 'From events to spans, and to a table you can ask questions.' },
  { from: 'docs/ORCA-BOTS.md', to: 'how/long-lived-bot', about: 'One message through a chat bot that lives for months.' },
  { from: 'docs/MONITOR.md', to: 'how/monitor', about: 'Which numbers, which alerts, and who waits when there are more agents than workers.' },
  { from: 'docs/STRESS.md', to: 'how/stress', about: 'Every fault, with all protections on and with one off, judged by the bank and not by the agent.' },
  { from: 'docs/PLAYGROUND.md', to: 'how/playground', about: 'Change what the model saw in one step, ask again, and compare the two answers.' },
  ...others.map((file) => ({ from: `docs/${file}`, to: `how/${file.slice(0, -3).toLowerCase()}`, sentence: true })),
  { from: 'docs/ARCHITECTURE.md', to: 'how/architecture', about: 'The processes, the tables, the clock, and what each fault must end in.', without: 'HTTP API' },
  { from: 'docs/ARCHITECTURE.md', to: 'reference/api', section: 'HTTP API', title: 'HTTP API', about: 'Every address of the local server, and the JSON it answers.' },
  { from: 'README.md', to: 'reference/real-or-simulated', section: 'What is real, and what is not', about: 'Which parts are the real thing, and which are stand-ins.' },
  { from: 'docs/LIMITS.md', to: 'reference/limits', about: 'What this lab does not do, and where it can still go wrong.' },
].filter((page) => {
  if (existsSync(path.join(root, page.from))) return true;
  throw new Error(`${page.from} is gone: change website/scripts/pages.mjs`);
});

/** Split at the "## " headings that are not inside a code block. The first part has no heading. */
function parts(text) {
  const found = [{ heading: null, lines: [] }];
  let fence = false;
  for (const line of text.split('\n')) {
    if (line.startsWith('```')) fence = !fence;
    if (!fence && line.startsWith('## ')) found.push({ heading: line.slice(3).trim(), lines: [] });
    else found.at(-1).lines.push(line);
  }
  return found;
}

const isSection = (part, name) => part.heading?.startsWith(name);

/** The address of a link in the site, or on GitHub when the file is not a page. */
function address(target, page) {
  if (/^(https?:|mailto:|#)/.test(target)) return target;
  const [file, hash] = target.split('#');
  const full = path.posix.normalize(path.posix.join(path.posix.dirname(page.from), file));
  if (!existsSync(path.join(root, full))) throw new Error(`${page.from} links to ${target}, which does not exist`);
  const candidates = pages.filter((p) => p.from === full);
  const slug = hash?.toLowerCase();
  const to = candidates.find((p) => p.section && slug?.startsWith(p.section.toLowerCase().replace(/[^\w -]/g, '').replace(/ /g, '-'))) ?? candidates.find((p) => !p.section);
  if (!to) return `${repo}/${full}${hash ? `#${hash}` : ''}`;
  const url = to.to === 'index' ? '/docs' : `/docs/${to.to}`;
  return hash && !to.section ? `${url}#${hash}` : url;
}

/** Prose of GitHub's Markdown as MDX: `<` and `{` are text, links point into the site. */
function prose(line, page) {
  return line
    .split(/(`+[^`]*`+)/)
    .map((piece, i) => (i % 2 ? piece : piece.replace(/[<{]/g, (c) => (c === '<' ? '&lt;' : '\\{'))))
    .join('')
    .replace(/\]\(([^)\s]+)\)/g, (_, target) => `](${address(target, page)})`);
}

function body(lines, page) {
  const result = [];
  let fence = false;
  let source = null; // where the next block is from
  for (const line of lines) {
    if (line.startsWith('```')) {
      if (fence) result.push(line);
      else {
        const language = line.slice(3).trim();
        const title = source ? ` title="${source}"` : '';
        // A picture made of characters is plain text.
        result.push(`\`\`\`${language === 'picture' || !language ? 'text' : language}${title}`);
      }
      fence = !fence;
      source = null;
    } else if (fence) result.push(line);
    else if (/^<!-- .* -->$/.test(line)) {
      const [, kind, a, b] = /^<!-- (\w+) (\S+)(?: (\S+))?/.exec(line) ?? [];
      if (kind === 'code') source = a;
      if (kind === 'run') source = `Recorded run · Lesson ${a}, variant ${b}`;
    } else if (line.trim() === '</details>') result.push('', '</Accordion>', '');
    else if (/^<details><summary>.*<\/summary>$/.test(line.trim())) {
      const title = line.trim().slice('<details><summary>'.length, -'</summary>'.length);
      result.push(`<Accordion title={${JSON.stringify(plain(title.replace(/<[^>]+>/g, '')))}}>`, '');
    } else if (/^\s*<\/?(p|img|picture|source|br)\b/.test(line)) continue; // pictures of the README
    else result.push(prose(line, page));
  }
  return result.join('\n').replace(/\n{3,}/g, '\n\n').trim();
}

const plain = (text) => text.replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').replace(/[*`]/g, '').trim();

function write(page) {
  const text = readFileSync(path.join(root, page.from), 'utf-8');
  let split = parts(text);
  let title = page.title ?? page.section;
  let about = page.about;
  let lines;
  if (page.section) {
    const part = split.find((p) => isSection(p, page.section));
    if (!part) throw new Error(`${page.from} has no section "${page.section}"`);
    lines = part.lines.map((line) => line.replace(/^##(#+ )/, '#$1'));
  } else {
    if (page.without) {
      split = split.filter((p) => !isSection(p, page.without));
    }
    // On the web, read the recorded run first. Keep the command with the optional lab steps.
    if (page.to.startsWith('lessons/')) {
      const intro = split[0].lines;
      const command = intro.findIndex((line) => line.startsWith('`uv run python -m lab.lessons run '));
      const trace = split.find((part) => part.heading === 'Open in the trace');
      if (command < 0 || !trace) throw new Error(`${page.from}: missing lesson command or trace instructions`);
      const [run] = intro.splice(command, 1);
      trace.lines.unshift('', `To try it yourself, [start the local app](../START.md) or run ${run} in a terminal.`);
    }
    lines = split.flatMap((p) => (p.heading ? [`## ${p.heading}`, ...p.lines] : p.lines));
    const at = lines.findIndex((line) => line.startsWith('# '));
    title = plain(lines[at].slice(2));
    lines.splice(0, at + 1);
    // A lesson opens with its question in bold: that is the description.
    const first = lines.findIndex((line) => line.trim());
    if (page.sentence) about = plain(lines[first].split(/(?<=[.?!]["”]?) /)[0]);
    if (!about) {
      if (!/^\*\*.+\*\*$/.test(lines[first])) throw new Error(`${page.from}: the question in bold is missing under the title`);
      about = plain(lines[first]);
      lines.splice(first, 1);
    }
  }
  const file = path.join(out, `${page.to}.mdx`);
  mkdirSync(path.dirname(file), { recursive: true });
  writeFileSync(file, `---\ntitle: ${JSON.stringify(title)}\ndescription: ${JSON.stringify(about)}\nsource: ${page.from}\n---\n\n${body(lines, page)}\n`);
}

const meta = (folder, value) => {
  mkdirSync(path.join(out, folder), { recursive: true });
  writeFileSync(path.join(out, folder, 'meta.json'), `${JSON.stringify(value, null, 2)}\n`);
};

rmSync(out, { recursive: true, force: true });
pages.forEach(write);
const inside = (folder) => pages.filter((p) => p.to.startsWith(`${folder}/`)).map((p) => p.to.slice(folder.length + 1));
meta('', { title: 'Docs', pages: ['---Start here---', 'index', 'one-step', '---Lessons---', '...lessons', '---Run locally---', 'start', '---How it works---', '...how', '---Reference---', '...reference'] });
meta('lessons', { title: 'Lessons', pages: inside('lessons') });
meta('how', { title: 'How it works', pages: inside('how') });
meta('reference', { title: 'Reference', pages: inside('reference') });
console.log(`${pages.length} pages from docs/, ${lessonFiles.length} of them lessons`);
