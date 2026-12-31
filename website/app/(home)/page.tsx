import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import Link from 'next/link';
import { ServerCodeBlock } from 'fumadocs-ui/components/codeblock.rsc';
import { Case } from '@/components/case';
import { Machine, Parts } from '@/components/machine';
import { Mark } from '@/components/mark';
import { appName, basePath, repoFile, repoUrl } from '@/lib/shared';
import { source } from '@/lib/source';

const startCommand = `git clone ${repoUrl}.git
cd glassbox && ./run`;

// The output on this page is the block that lesson 3 quotes. tests/test_docs.py compares that
// block with a real run, so it is read from there and not typed a second time.
const lessonFile = 'docs/lessons/03-did-the-payment-go-through.md';
const paidTwice = /<!-- run 3 1 -->\n```text\n([\s\S]*?)```/.exec(
  readFileSync(path.join(process.cwd(), '..', lessonFile), 'utf-8'),
)?.[1];
if (!paidTwice) throw new Error(`${lessonFile} no longer quotes lesson 3, variant 1`);

const pictures = { light: '/img/app-light.png', dark: '/img/app-dark.png' };
const hasPictures = Object.values(pictures).every((file) => existsSync(path.join(process.cwd(), 'public', file)));

const appAlt =
  'The trace of lesson 3: worker 1 was killed after the bank paid, and worker 2 finished the job without paying again';

/** Between two parts of the page: a pane of thick glass, seen from its edge. */
const Edge = ({ broken = false }) => <div className={broken ? 'edge edge-broken' : 'edge'} aria-hidden="true" />;

const learn = [
  {
    title: 'It survives',
    body: 'The process dies in the middle of a payment. The next one has to find out what happened, and must not pay twice.',
    question: 'We never heard back. Pay again?',
    href: '/docs/lessons/03-did-the-payment-go-through',
  },
  {
    title: 'It forgets safely',
    body: 'The context is full and most of it has to go. Amounts and limits must stay, letter for letter.',
    question: 'What may be forgotten?',
    href: '/docs/lessons/05-forgetting-safely',
  },
  {
    title: 'It asks first',
    body: 'A person says yes to one exact payment. The code compares, so a changed amount needs a new yes.',
    question: 'Does your yes cover this?',
    href: '/docs/lessons/08-yes-to-what-exactly',
  },
  {
    title: 'It holds when fooled',
    body: 'An invoice gives the model orders, and the model obeys. The money is safe because the code decides.',
    question: 'The model is fooled. What holds?',
    href: '/docs/lessons/09-the-invoice-that-gives-orders',
  },
  {
    title: 'It stays in its budget',
    body: 'Two runs share one purse. Money is set aside before a call, and the rest is given back after it.',
    question: 'Two runs, one purse. Who may spend?',
    href: '/docs/lessons/12-money-for-one',
  },
  {
    title: 'It gets better, with proof',
    body: 'Four changes look good. A gate with cases that nobody has seen says which one may ship.',
    question: 'Which change may ship, and how sure are you?',
    href: '/docs/lessons/16-getting-better-and-proving-it',
  },
];

// All three are pictures of real runs: website/scripts/shoot-app.mjs takes them.
const views = [
  {
    title: 'Monitor',
    body: 'All runs in one place: which need you, what they cost, and an alert when a bill is paid twice.',
    file: '/img/monitor',
    alt: 'Monitor: three runs wait for you, and an alert says that an invoice was paid twice',
    href: '/docs/how/monitor',
  },
  {
    title: 'Fleet',
    body: 'More agents than workers. Kill a worker, and see who takes over its job.',
    file: '/img/fleet',
    alt: 'Fleet: worker 2 was killed, and worker 1 took its job over',
    href: '/docs/how/monitor',
  },
  {
    title: 'Stress test',
    body: 'Every fault, with all protections on and with one off. The bank is asked, not the agent.',
    file: '/img/stress',
    alt: 'Stress test: a table of faults, and what happened with all protections on and with one off',
    href: '/docs/how/stress',
  },
];

const real = [
  'The processes. A crash is SIGKILL on a real worker',
  'The database, the journal and the leases',
  'The text of each prompt: the bytes that were sent',
  "The checks, which read the services' own database",
];

const lessons = source.getPages().filter((page) => page.slugs[0] === 'lessons').length;

export default function HomePage() {
  return (
    <main className="home flex flex-1 flex-col">
      <section className="hero wrap">
        <h1 className="display">Take a <span>long-running</span> agent apart</h1>
        <div className="hero-words">
          <p>
            {appName} runs an AI agent that works for days, and shows you each step. Then you break it, and
            see how it comes back. <strong>Explore recorded runs from all {lessons} lessons without installing anything.</strong>
          </p>
          <div className="buttons">
            <a href={`${basePath}/lab`} className="button button-first">Explore the lab</a>
            <Link href="/docs" className="button">Read the guide</Link>
            <Link href="/docs/start" className="button">Run locally</Link>
          </div>
        </div>
        <Case>
          <Machine view="wide" />
          <Machine view="tall" />
        </Case>
        <Parts />
      </section>

      <section className="start wrap" aria-labelledby="start">
        <div className="start-row">
          <h2 id="start" className="display">Two lines to start it</h2>
          <ServerCodeBlock lang="bash" code={startCommand} />
          <p>
            You need git, uv and Node 22.12 or newer, on macOS or Linux. No key, no account.{' '}
            <Link href="/docs/start">How to start</Link>
          </p>
        </div>
      </section>

      <Edge />
      <section className="wrap band" aria-labelledby="app">
        <div className="split">
          <h2 id="app" className="display">Open any step</h2>
          <p>
            The agent does the books of a small made-up shop. It pays invoices, asks before big ones, and
            sleeps until a supplier answers. The panel on the right shows one of its steps, in the same
            four parts: saw, chose, did, saved.
          </p>
        </div>
        {hasPictures ? (
          <div className="pane pane-app">
            {/* eslint-disable @next/next/no-img-element */}
            <img src={`${basePath}${pictures.light}`} alt={appAlt} width={2880} height={1800} loading="lazy" className="dark:hidden" />
            <img src={`${basePath}${pictures.dark}`} alt={appAlt} width={2880} height={1800} loading="lazy" className="hidden dark:block" />
            {/* eslint-enable @next/next/no-img-element */}
          </div>
        ) : null}
      </section>

      <Edge />
      <section className="wrap band learn" aria-labelledby="learn">
        <div className="learn-head">
          <h2 id="learn" className="display">What you learn</h2>
          <p>Each guard can be switched off. You see the failure first, and the guard second.</p>
          <Link href="/docs" className="button">All {lessons} lessons</Link>
        </div>
        <div className="learn-strip">
        <ul className="strip">
          {learn.map(({ title, body, question, href }) => (
            <li key={title}>
              <Link href={href}>
                <h3 className="display">{question}</h3>
                <p><strong>{title}.</strong> {body}</p>
              </Link>
            </li>
          ))}
        </ul>
        <div className="torn" aria-hidden="true">
        <svg viewBox="0 0 240 1" preserveAspectRatio="none">
          <path d={`M0 0${Array.from({ length: 120 }, (_, i) => `L${i * 2 + 1} 1L${i * 2 + 2} 0`).join('')}`} />
        </svg>
        </div>
        </div>
      </section>

      <Edge broken />
      <section className="wrap band real" aria-labelledby="real">
        <div>
          <h2 id="real" className="display">The failure is real</h2>
          <p>
            Here the bank paid, and the worker was killed before it read the answer. The next worker
            tried again with a new key, and the invoice was paid <strong className="twice">twice</strong>.
          </p>
        </div>
        <div className="real-run">
          <div className="pane pane-cracked">
            <ServerCodeBlock lang="text" code={paidTwice!} codeblock={{ title: 'Lesson 3, with the guard off' }} />
            <svg viewBox="0 0 200 150" aria-hidden="true">
              <path className="shard" d="M128 92 150 74 200 82V118L160 112ZM128 92 96 104 84 150H118L134 124Z" />
              <path className="crack" d="M128 92 150 74 200 82M128 92 160 112 200 118M128 92 134 124 118 150M128 92 96 104 84 150M150 74 142 40 164 0M160 112 172 150M96 104 58 96 30 118" />
            </svg>
          </div>
          <p className="small">
            A test compares these lines with a real run.{' '}
            <a href={repoFile('tests/test_docs.py')}>tests/test_docs.py</a>
          </p>
        </div>
        <dl className="honest">
          <div>
            <dt className="display">Real</dt>
            <dd><ul>{real.map((line) => <li key={line}>{line}</li>)}</ul></dd>
          </div>
          <div>
            <dt className="display">Simulated</dt>
            <dd>
              The model, the bank and the mail, so it is free and the same every time.{' '}
              <Link href="/docs/reference/real-or-simulated">What is real, and what is not</Link>
            </dd>
          </div>
        </dl>
      </section>

      <Edge />
      <section className="wrap band" aria-labelledby="many">
        <h2 id="many" className="display">Look after many runs</h2>
        <div className="views">
          {views.map(({ title, body, file, alt, href }) => (
            <Link key={title} href={href}>
              <div className="pane">
                {/* eslint-disable @next/next/no-img-element */}
                <img src={`${basePath}${file}.png`} alt={alt} width={2880} height={1800} loading="lazy" className="dark:hidden" />
                <img src={`${basePath}${file}-dark.png`} alt={alt} width={2880} height={1800} loading="lazy" className="hidden dark:block" />
                {/* eslint-enable @next/next/no-img-element */}
              </div>
              <div>
                <h3 className="display">{title}</h3>
                <p>{body}</p>
              </div>
            </Link>
          ))}
        </div>
      </section>

      <footer className="foot wrap">
        <span className="display"><Mark /> {appName}</span>
        <span>Apache 2.0</span>
        <nav aria-label="Footer">
          <Link href="/docs">Docs</Link>
          <Link href="/docs/reference/limits">Limits</Link>
          <a href={repoUrl}>GitHub</a>
        </nav>
      </footer>
    </main>
  );
}
