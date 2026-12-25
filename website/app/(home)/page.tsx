import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import Link from 'next/link';
import { ServerCodeBlock } from 'fumadocs-ui/components/codeblock.rsc';
import { ArrowRight, Check } from 'lucide-react';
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
    file: '/img/monitor.png',
    alt: 'Monitor: three runs wait for you, and an alert says that an invoice was paid twice',
    href: '/docs/how/monitor',
  },
  {
    title: 'Fleet',
    body: 'More agents than workers. Kill a worker, and see who takes over its job.',
    file: '/img/fleet.png',
    alt: 'Fleet: worker 2 was killed, and worker 1 took its job over',
    href: '/docs/how/monitor',
  },
  {
    title: 'Stress test',
    body: 'Every fault, with all protections on and with one off. The bank is asked, not the agent.',
    file: '/img/stress.png',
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
    <main className="flex flex-1 flex-col">
      <section className="relative overflow-hidden glassbox-hero-glow">
        <div className="pointer-events-none absolute inset-0 glassbox-grid-bg" aria-hidden="true" />
        <div className="relative mx-auto flex w-full max-w-4xl flex-col items-center px-6 pb-14 pt-16 text-center md:pt-24">
          <p className="mb-6 inline-flex items-center gap-2 rounded-full border bg-fd-card px-3 py-1 text-xs text-fd-muted-foreground">
            <span className="size-1.5 rounded-full bg-fd-primary" />
            Open source · on your computer · no key needed
          </p>
          <h1 className="text-balance text-4xl font-semibold tracking-tight md:text-6xl">
            Take a <span className="whitespace-nowrap">long-running</span> agent apart
          </h1>
          <p className="mt-6 max-w-2xl text-lg text-fd-muted-foreground md:text-xl">
            {appName} runs an AI agent that works for days, and shows you each step: what it was told,
            what it decided, what was saved. Then you break it, and see how it comes back.
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <Link
              href="/docs/start"
              className="inline-flex items-center gap-2 rounded-lg bg-fd-primary px-5 py-2.5 text-sm font-medium text-fd-primary-foreground transition hover:opacity-90"
            >
              Start <ArrowRight className="size-4" />
            </Link>
            <Link
              href="/docs"
              className="inline-flex items-center rounded-lg border bg-fd-card px-5 py-2.5 text-sm font-medium transition hover:bg-fd-accent"
            >
              The {lessons} lessons
            </Link>
          </div>
          <div className="mt-6 w-full max-w-xl text-left">
            <ServerCodeBlock lang="bash" code={startCommand} />
          </div>
        </div>
      </section>

      {hasPictures ? (
        <section className="mx-auto w-full max-w-6xl px-6 pb-20">
          {/* eslint-disable @next/next/no-img-element */}
          <img
            src={`${basePath}${pictures.light}`}
            alt="The trace of lesson 3: worker 1 was killed after the bank paid, and worker 2 finished the job without paying again"
            width={2880}
            height={1800}
            className="h-auto w-full rounded-xl border shadow-lg dark:hidden"
          />
          <img
            src={`${basePath}${pictures.dark}`}
            alt="The trace of lesson 3: worker 1 was killed after the bank paid, and worker 2 finished the job without paying again"
            width={2880}
            height={1800}
            className="hidden h-auto w-full rounded-xl border shadow-lg dark:block"
          />
          {/* eslint-enable @next/next/no-img-element */}
          <p className="mt-4 text-center text-sm text-fd-muted-foreground">
            The agent does the books of a small made-up shop. It pays invoices, asks before big ones,
            and sleeps until a supplier answers.
          </p>
        </section>
      ) : null}

      <section className="border-t bg-fd-card/40">
        <div className="mx-auto w-full max-w-5xl px-6 py-24">
          <h2 className="text-center text-2xl font-semibold tracking-tight md:text-3xl">What you learn</h2>
          <div className="mt-12 grid gap-x-10 gap-y-12 sm:grid-cols-2 lg:grid-cols-3">
            {learn.map(({ title, body, question, href }) => (
              <Link key={title} href={href} className="group">
                <h3 className="font-medium group-hover:text-fd-primary">{title}</h3>
                <p className="mt-2 text-sm text-fd-muted-foreground">{body}</p>
                <p className="mt-2 text-sm">{question}</p>
              </Link>
            ))}
          </div>
          <p className="mx-auto mt-14 max-w-2xl text-center text-sm text-fd-muted-foreground">
            Each guard can be switched off. You see the failure first, and the guard second.
          </p>
        </div>
      </section>

      <section className="border-t">
        <div className="mx-auto w-full max-w-6xl px-6 py-24">
          <h2 className="text-center text-2xl font-semibold tracking-tight md:text-3xl">Look after many runs</h2>
          <div className="mt-12 grid gap-10 lg:grid-cols-3">
            {views.map(({ title, body, file, alt, href }) => (
              <Link key={title} href={href} className="group">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={`${basePath}${file}`} alt={alt} width={2880} height={1800} loading="lazy" className="h-auto w-full rounded-lg border shadow-sm" />
                <h3 className="mt-4 font-medium group-hover:text-fd-primary">{title}</h3>
                <p className="mt-2 text-sm text-fd-muted-foreground">{body}</p>
              </Link>
            ))}
          </div>
        </div>
      </section>

      <section className="border-t">
        <div className="mx-auto grid w-full max-w-6xl gap-10 px-6 py-24 lg:grid-cols-[1fr_1.7fr] lg:items-center">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight md:text-3xl">The failure is real</h2>
          <p className="mt-4 text-fd-muted-foreground">
            Here the bank paid, and the worker was killed before it read the answer. The next worker
            tried again with a new key, and the invoice was paid twice.
          </p>
          <ul className="mt-6 space-y-2 text-sm">
            {real.map((line) => (
              <li key={line} className="flex gap-2">
                <Check className="mt-0.5 size-4 shrink-0 text-fd-primary" aria-hidden="true" />
                {line}
              </li>
            ))}
          </ul>
          <p className="mt-6 text-sm text-fd-muted-foreground">
            The model, the bank and the mail are simulated, so it is free and the same every time.{' '}
            <Link href="/docs/reference/real-or-simulated" className="font-medium text-fd-primary hover:underline">
              What is real, and what is not
            </Link>
          </p>
        </div>
        <div className="glassbox-hero-code min-w-0 text-left">
          <ServerCodeBlock lang="text" code={paidTwice!} codeblock={{ title: 'Lesson 3, with the guard off' }} />
          <p className="mt-3 text-sm text-fd-muted-foreground">
            A test compares these lines with a real run.{' '}
            <a href={repoFile('tests/test_docs.py')} className="font-medium text-fd-primary hover:underline">
              tests/test_docs.py
            </a>
          </p>
        </div>
        </div>
      </section>

      <footer className="border-t">
        <div className="mx-auto flex w-full max-w-5xl flex-wrap items-center justify-between gap-4 px-6 py-8 text-sm text-fd-muted-foreground">
          <span>{appName} · Apache 2.0</span>
          <div className="flex gap-5">
            <Link href="/docs" className="hover:text-fd-foreground">
              Docs
            </Link>
            <Link href="/docs/reference/limits" className="hover:text-fd-foreground">
              Limits
            </Link>
            <a href={repoUrl} className="hover:text-fd-foreground">
              GitHub
            </a>
          </div>
        </div>
      </footer>
    </main>
  );
}
