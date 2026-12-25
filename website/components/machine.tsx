import Link from 'next/link';
import type { CSSProperties, ReactNode } from 'react';
import { project, teeth, type Camera, type Vector } from '@/lib/project';

// The bookkeeper's machine: four thick panes of glass, one for each part of a step, in the order of
// the app. One model, drawn twice: along the page on a wide screen, and down the page on a phone.

const W = 290;
const H = 290;
const THICK = 17;
const CUT = 20; // the corners of a pane are cut off
const SHAFT: Vector = [W / 2, 240];
const WHEEL: Vector = [W / 2, 122];
const TURN = 2 * Math.PI;

const outline: Vector[] = [
  [CUT, 0], [W - CUT, 0], [W, CUT], [W, H - CUT], [W - CUT, H], [CUT, H], [0, H - CUT], [0, CUT],
];
const bolts: Vector[] = [[24, 24], [W - 24, 24], [W - 24, H - 24], [24, H - 24]];

type Part = { id: string; name: string; note: string[]; href: string };

const parts: Part[] = [
  { id: 'saw', name: 'Saw', note: ['the prompt,', 'block by block'], href: '/docs/how/blocks' },
  { id: 'chose', name: 'Chose', note: ['what the model', 'answered'], href: '/docs/how/playground' },
  { id: 'did', name: 'Did', note: ['one payment,', 'made once'], href: '/docs/lessons/03-did-the-payment-go-through' },
  { id: 'saved', name: 'Saved', note: ['what the next', 'worker can read'], href: '/docs/lessons/02-killed-halfway' },
];

const story =
  'One step of the agent as a machine of glass, taken apart into four panes. An invoice of £120 under a lens, a dial that points to pay, an arm that holds out one coin, and a printed strip of what was saved. A key drives it: that is the worker.';

type View = {
  size: Vector;
  camera: Camera;
  apart: number; // between two panes, along z
  middle: number; // where the closed case stands, along z
  labels: Vector[]; // on the page, from the corner of each pane
  list: Vector; // where the four names stand, one below the other, when the case is closed
  key: number; // how far the key stands before the first pane
  worker: Vector; // the name of a worker, from the middle of its key
  fallen: Vector; // where the key of a killed worker lies, from its first place
};

const views: Record<'wide' | 'tall', View> = {
  wide: {
    size: [1360, 720],
    camera: { origin: [128, 292], x: [0.8, 0.2], y: [0, 1], z: [0.955, -0.27] },
    apart: 316,
    middle: 370,
    labels: [[66, 356], [66, 356], [66, 356], [204, 396]],
    list: [868, 226],
    key: 170,
    worker: [-58, -46],
    fallen: [-6, 90],
  },
  tall: {
    size: [390, 1190],
    camera: { origin: [46, 104], x: [0.74, 0.12], y: [0, 0.8], z: [-0.04, 0.92] },
    apart: 280,
    middle: 330,
    labels: [[226, 70], [237, 70], [248, 150], [259, 70]],
    list: [268, 460],
    key: 292,
    worker: [-28, -36],
    fallen: [168, 34],
  },
};

export function Machine({ view: name }: { view: keyof typeof views }) {
  const view = views[name];
  const { at, p, line, poly, rect, circle, arc, bar, sides, lay, shift } = project(view.camera);
  const between = 74; // two panes of the closed case
  const zOf = (i: number) => i * view.apart;
  /** How far a thing moves when the case closes. */
  const closing = (i: number, z = zOf(i)) => {
    const [x, y] = shift(view.middle + (i - 1.5) * between - z);
    return { '--x': `${x}px`, '--y': `${y}px` } as CSSProperties;
  };

  // Moved along z, a shape stays the same shape in this projection. So each one is written down once.
  const Use = ({ of, z, className }: { of: string; z: number; className?: string }) => (
    <use href={`#${name}-${of}`} transform={`translate(${shift(z).join(' ')})`} className={className} />
  );
  const shapes = (
    <defs>
      <path id={`${name}-wheel`} d={poly(teeth(...WHEEL, 86, 95, 30))} />
      <path id={`${name}-pinion`} d={poly(teeth(...SHAFT, 17, 24, 10, 0.1))} />
      <g id={`${name}-pane`}>
        <path className="g-face" d={poly(outline, THICK)} />
        <path className="g-through" d={line([outline[5], outline[6], outline[7], outline[0]], THICK)} />
        {sides(outline, 0, THICK).map(({ facing, d }) => (
          <path key={d} className={`g-${facing}`} d={d} />
        ))}
        <path className="g-face" d={poly(outline)} />
        <path className="g-shine" d={poly([[W * 0.62, 0], [W * 0.78, 0], [W * 0.3, H], [W * 0.14, H]]) + poly([[W * 0.83, 0], [W * 0.87, 0], [W * 0.39, H], [W * 0.35, H]])} />
        <path className="g-rim" d={poly(outline)} />
        <path className="m-white" d={bolts.map(([x, y]) => circle(x, y, 6.5)).join('')} />
      </g>
    </defs>
  );

  const Pane = ({ z }: { z: number }) => <Use of="pane" z={z} />;

  /** A flat wheel: its side is the same outline, set back a few times. */
  const Gear = ({ of, z }: { of: 'wheel' | 'pinion'; z: number }) => (
    <>
      {[9, 6, 3].map((back) => <Use key={back} of={of} z={z + back} className="m-ink" />)}
      <Use of={of} z={z} className="m-white" />
    </>
  );

  const Pinion = ({ z }: { z: number }) => (
    <>
      <Gear of="pinion" z={z} />
      <path className="m-ink" d={circle(...SHAFT, 6, z)} />
    </>
  );

  const Bar = ({ c, r, z0, z1, tone = 'm-white' }: { c: Vector; r: number; z0: number; z1: number; tone?: string }) => (
    <>
      <path className={tone} d={bar(...c, r, z0, z1)} />
      <path className={tone} d={circle(...c, r, z0)} />
    </>
  );

  const Words = ({ x, y, z, children, size = 14, className = '', anchor }: { x: number; y: number; z: number; children: ReactNode; size?: number; className?: string; anchor?: 'middle' | 'end' }) => (
    <text transform={lay(x, y, z)} fontSize={size} textAnchor={anchor} className={`m-words ${className}`}>{children}</text>
  );

  /** The key that winds the machine is a worker: any one of them fits. */
  const Key = ({ z }: { z: number }) => {
    const [x, y] = SHAFT;
    const wing = (s: number) =>
      `M${p(x + s * 7, y - 7, z)}C${p(x + s * 26, y - 34, z)} ${p(x + s * 62, y - 34, z)} ${p(x + s * 62, y, z)}C${p(x + s * 62, y + 34, z)} ${p(x + s * 26, y + 34, z)} ${p(x + s * 7, y + 7, z)}Z`;
    const back = shift(9);
    return (
      <>
        <Bar c={SHAFT} r={8} z0={z + 6} z1={z + 74} />
        {[-1, 1].map((s) => (
          <g key={s}>
            <path className="k-side" d={wing(s)} transform={`translate(${back.join(' ')})`} />
            <path className="k-side" d={wing(s)} transform={`translate(${back.map((n) => n / 2).join(' ')})`} />
            <path className="k-face" d={wing(s)} />
            <path className="k-hole" d={circle(x + s * 39, y, 10, z)} />
          </g>
        ))}
        <Bar c={SHAFT} r={11} z0={z - 6} z1={z + 9} tone="k-face" />
      </>
    );
  };

  const saw = zOf(0);
  const chose = zOf(1);
  const did = zOf(2);
  const saved = zOf(3);
  const page = (x: number, y: number, z: number, key: number) => (
    <path key={key} className="m-white" d={rect(x, y, 138, 172, z)} />
  );
  const spokes = [0, 1, 2, 3, 4].map((i) => {
    const a = (i / 5) * TURN + 0.5;
    const b = a + TURN / 5;
    const gap = 0.13;
    const [cx, cy] = WHEEL;
    const on = (r: number, t: number): Vector => [cx + r * Math.cos(t), cy + r * Math.sin(t)];
    return `${arc(...WHEEL, 72, a + gap, b - gap, did - 34)}L${p(...on(26, b - gap * 2.6), did - 34)}L${p(...on(26, a + gap * 2.6), did - 34)}Z`;
  });

  // The printed strip hangs from a roller on the last pane, out of the case.
  const strip = { x: 52, w: 186, top: 46, z: saved - 52, end: H + 78 };
  const torn: Vector[] = Array.from({ length: 13 }, (_, i) => [strip.x + strip.w - (i * strip.w) / 12, strip.end + (i % 2 ? 7 : 0)] as Vector);
  const row = (n: number) => strip.top + 42 + n * 31;
  // The roller lies across the pane. Its outline: the two ends, and the lines that touch both.
  const round = (x: number) =>
    Array.from({ length: 28 }, (_, i) => at(x, 40 + 23 * Math.sin((i / 28) * TURN), saved - 29 + 23 * Math.cos((i / 28) * TURN)));
  const path = (points: Vector[]) => `M${points.map((q) => q.map((n) => n.toFixed(1)).join(' ')).join('L')}Z`;
  const across = ([x, y]: Vector) => x * view.camera.x[1] - y * view.camera.x[0];
  const ends = [round(26), round(W - 26)];
  const touch = ends.map((end) => [...end].sort((a, b) => across(a) - across(b))).map((e) => [e[0], e[e.length - 1]]);
  const entry = (n: number, left: string, right: string, className = '') => (
    <g className={className}>
      <Words x={strip.x + 10} y={row(n)} z={strip.z} size={13}>{left}</Words>
      <Words x={strip.x + strip.w - 10} y={row(n)} z={strip.z} size={13} anchor="end">{right}</Words>
      <path className="m-rule" d={line([[strip.x + 10, row(n) + 10], [strip.x + strip.w - 10, row(n) + 10]], strip.z)} />
    </g>
  );

  const guides = (i: number) => (
    <path className="guide" d={[...bolts, SHAFT].map((b) => `M${p(...b, zOf(i) + THICK)}L${p(...b, zOf(i + 1))}`).join('')} />
  );

  const hit: Vector = [234, 184];
  const crack = [
    [hit, [206, 150], [214, 118], [186, 72], [192, 0]],
    [hit, [252, 158], [290, 140]],
    [hit, [262, 196], [290, 214]],
    [hit, [226, 222], [236, 252], [222, 290]],
    [hit, [196, 194], [160, 214], [108, 206], [62, 236], [0, 226]],
    [[206, 150], [160, 140], [122, 154]],
    [[226, 222], [186, 236], [172, 262]],
    [[252, 158], [248, 112], [270, 78]],
  ] as Vector[][];

  const shards = [
    [hit, [226, 222], [186, 236], [160, 214], [196, 194]],
    [hit, [252, 158], [290, 140], [290, 214], [262, 196]],
  ] as Vector[][];

  return (
    <svg viewBox={`0 0 ${view.size.join(' ')}`} className={`machine machine-${name}`} role="group" aria-label={story}>
      {shapes}
      <g aria-hidden="true">
        <g className="layer layer-saved" style={closing(3)}>
          <Pane z={saved} />
          {guides(2)}
          <path className="m-white" d={path(ends[0])} />
          <path className="m-white" d={path([touch[0][0], touch[1][0], touch[1][1], touch[0][1]])} />
          <path className="m-ink" d={path(ends[1])} />
          <path className="m-paper" d={`M${p(strip.x, 40, strip.z)}L${p(strip.x + strip.w, 40, strip.z)}L${torn.map(([x, y]) => p(x, y, strip.z)).join('L')}Z`} />
          {entry(0, 'saw', '1,442 tokens')}
          {entry(1, 'chose', 'pay £120.00')}
          {entry(2, 'did', 'about to pay')}
          {entry(3, 'bank', 'paid £120.00', 'if-alive')}
          {entry(4, 'saved', '4 changes', 'if-alive')}
          {entry(3, 'worker 1', 'killed', 'if-killed broken')}
          {entry(4, 'worker 2', 'same key', 'if-killed later')}
          {entry(5, 'bank', 'paid once', 'if-killed latest')}
        </g>

        <g className="layer layer-did" style={closing(2)}>
          <Pane z={did} />
          <path className="crack shard" d={shards.map((c) => poly(c, did)).join('')} />
          <path className="crack" d={crack.map((c) => line(c, did)).join('')} />
          {guides(1)}
          <Bar c={WHEEL} r={9} z0={did - 30} z1={did} />
          <Gear of="wheel" z={did - 34} />
          <path className="m-tint" d={spokes.join('')} />
          <Pinion z={did - 34} />
          <path className="m-ink" d={poly([[WHEEL[0] - 12, WHEEL[1] + 6], [WHEEL[0] + 2, WHEEL[1] - 14], [W + 6, 44], [W + 8, 62]], did - 44)} />
          <Bar c={WHEEL} r={15} z0={did - 50} z1={did - 40} />
          <Bar c={[W + 24, 52]} r={42} z0={did - 60} z1={did - 48} tone="m-coin" />
          <path className="m-thin" d={circle(W + 24, 52, 34, did - 60)} />
          <Words x={W + 24} y={60} z={did - 60} size={23} anchor="middle" className="m-type">£120</Words>
        </g>

        <g className="layer layer-chose" style={closing(1)}>
          <Pane z={chose} />
          {guides(0)}
          <Gear of="wheel" z={chose - 24} />
          <Pinion z={chose - 24} />
          <Bar c={WHEEL} r={80} z0={chose - 44} z1={chose - 26} />
          <path className="m-thin" d={circle(...WHEEL, 73, chose - 44)} />
          <path
            className="m-line"
            d={Array.from({ length: 36 }, (_, i) => {
              const a = (i / 36) * TURN;
              const r = i % 3 ? 69 : 64;
              return `M${p(WHEEL[0] + 73 * Math.cos(a), WHEEL[1] + 73 * Math.sin(a), chose - 44)}L${p(WHEEL[0] + r * Math.cos(a), WHEEL[1] + r * Math.sin(a), chose - 44)}`;
            }).join('')}
          />
          <Words x={WHEEL[0]} y={WHEEL[1] - 40} z={chose - 44} size={22} anchor="middle" className="m-type">pay</Words>
          <Words x={WHEEL[0] + 38} y={WHEEL[1] + 40} z={chose - 44} size={18} anchor="middle" className="m-type m-quiet">ask</Words>
          <Words x={WHEEL[0] - 36} y={WHEEL[1] + 40} z={chose - 44} size={18} anchor="middle" className="m-type m-quiet">wait</Words>
          <path className="m-ink" d={poly([[WHEEL[0] - 5, WHEEL[1] + 24], [WHEEL[0] - 7, WHEEL[1]], [WHEEL[0], WHEEL[1] - 36], [WHEEL[0] + 7, WHEEL[1]], [WHEEL[0] + 5, WHEEL[1] + 24]], chose - 50)} />
          <Bar c={WHEEL} r={9} z0={chose - 56} z1={chose - 46} />
        </g>

        <g className="layer layer-saw" style={closing(0)}>
          <Pane z={saw} />
          <path className="guide" d={`M${p(...SHAFT, 0)}L${p(...SHAFT, -view.key)}`} />
          <Pinion z={saw - 24} />
          {page(94, 18, saw - 10, 0)}
          {page(84, 24, saw - 20, 1)}
          {page(74, 30, saw - 30, 2)}
          <Words x={86} y={58} z={saw - 30} size={19} className="m-type">INV-301</Words>
          <Words x={86} y={78} z={saw - 30} size={12}>Dockside Paper</Words>
          <path className="m-rule" d={[96, 110, 124, 138].map((y, i) => line([[86, y], [[196, 172, 186, 150][i], y]], saw - 30)).join('')} />
          <path className="m-ink" d={poly([[196, 196], [206, 188], [W - 18, H - 32], [W - 30, H - 20]], saw - 44)} />
          <Bar c={[172, 166]} r={48} z0={saw - 58} z1={saw - 44} tone="m-ink" />
          <path className="m-white" d={circle(172, 166, 48, saw - 58)} />
          <path className="m-lens" d={circle(172, 166, 39, saw - 58)} />
          <Words x={172} y={175} z={saw - 58} size={24} anchor="middle" className="m-type">£120</Words>
        </g>

        {[1, 2].map((n) => {
          const [x, y] = at(...SHAFT, -view.key);
          return (
            <g key={n} className={`layer key-${n}`} style={{ ...closing(0), '--fx': `${view.fallen[0]}px`, '--fy': `${view.fallen[1]}px` } as CSSProperties}>
              <g className="key-body"><Key z={-view.key} /></g>
              <text x={x + view.worker[0]} y={y + view.worker[1]} className="tag-note">worker {n}</text>
            </g>
          );
        })}
      </g>

      {parts.map((part, i) => {
        const [x, y] = at(0, 0, zOf(i));
        const [lx, ly] = [x + view.labels[i][0], y + view.labels[i][1]];
        return (
          <Link
            key={part.id}
            href={part.href}
            className="tag"
            aria-label={`${part.name}: ${part.note.join(' ')}`}
            style={{ '--x': `${view.list[0] - lx}px`, '--y': `${view.list[1] + i * 58 - ly}px` } as CSSProperties}
          >
            <path className="tag-hit" d={poly(outline, zOf(i))} />
            <g className="tag-words">
              <rect className="tag-ring" x={lx - 8} y={ly - 28} width={136} height={82} rx={3} />
              <text x={lx} y={ly} className="tag-name">{part.name}</text>
              {part.note.map((words, n) => (
                <text key={words} x={lx} y={ly + 20 + n * 17} className="tag-note">{words}</text>
              ))}
            </g>
          </Link>
        );
      })}
    </svg>
  );
}

/** The names in the drawing as text. home.css shows them when the text is large and the drawing is not. */
export function Parts() {
  return (
    <dl className="case-parts">
      {parts.map(({ id, name, note }) => (
        <div key={id}>
          <dt className="display">{name}</dt>
          <dd>{note.join(' ')}</dd>
        </div>
      ))}
    </dl>
  );
}
