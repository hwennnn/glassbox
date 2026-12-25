// A parallel projection, and the few solids that the drawing of the machine is made of.
// x and y lie in the plane of a glass pane, z is the axis along which the panes come apart.

export type Vector = readonly [number, number];
export type Camera = { origin: Vector; x: Vector; y: Vector; z: Vector };

const round = (n: number) => Math.round(n * 10) / 10;
const cross = (a: Vector, b: Vector) => a[0] * b[1] - a[1] * b[0];

export function project(camera: Camera) {
  const at = (x: number, y: number, z = 0): Vector => [
    camera.origin[0] + x * camera.x[0] + y * camera.y[0] + z * camera.z[0],
    camera.origin[1] + x * camera.x[1] + y * camera.y[1] + z * camera.z[1],
  ];
  const p = (x: number, y: number, z = 0) => at(x, y, z).map(round).join(' ');

  const line = (points: Vector[], z = 0) => `M${points.map(([x, y]) => p(x, y, z)).join('L')}`;
  const poly = (points: Vector[], z = 0) => `${line(points, z)}Z`;
  const rect = (x: number, y: number, w: number, h: number, z = 0) =>
    poly([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], z);

  /** The path of an arc, without its first point. A parallel projection keeps Bézier curves true. */
  const sweep = (cx: number, cy: number, r: number, from: number, to: number, z: number) => {
    const n = Math.ceil(Math.abs(to - from) / (Math.PI / 2) - 1e-6);
    const step = (to - from) / n;
    const k = ((4 / 3) * Math.tan(step / 4)) * r;
    let d = '';
    for (let i = 0; i < n; i++) {
      const a = from + i * step;
      const b = a + step;
      d += `C${p(cx + r * Math.cos(a) - k * Math.sin(a), cy + r * Math.sin(a) + k * Math.cos(a), z)} ${p(cx + r * Math.cos(b) + k * Math.sin(b), cy + r * Math.sin(b) - k * Math.cos(b), z)} ${p(cx + r * Math.cos(b), cy + r * Math.sin(b), z)}`;
    }
    return d;
  };
  const arc = (cx: number, cy: number, r: number, from: number, to: number, z = 0) =>
    `M${p(cx + r * Math.cos(from), cy + r * Math.sin(from), z)}${sweep(cx, cy, r, from, to, z)}`;
  const circle = (cx: number, cy: number, r: number, z = 0) => `${arc(cx, cy, r, 0, 2 * Math.PI, z)}Z`;

  /** The outline of a round bar along z, from its near end z0 to its far end z1. */
  const bar = (cx: number, cy: number, r: number, z0: number, z1: number) => {
    // Where the outline leaves the near circle: there its tangent runs along z.
    const a = Math.atan2(cross(camera.y, camera.z), cross(camera.x, camera.z));
    const on = (t: number, z: number) => p(cx + r * Math.cos(t), cy + r * Math.sin(t), z);
    // The far half is the one whose middle points the way that z goes on the page.
    const mid = a + Math.PI / 2;
    const out: Vector = [
      Math.cos(mid) * camera.x[0] + Math.sin(mid) * camera.y[0],
      Math.cos(mid) * camera.x[1] + Math.sin(mid) * camera.y[1],
    ];
    const s = out[0] * camera.z[0] + out[1] * camera.z[1] > 0 ? 1 : -1;
    return `M${on(a, z0)}L${on(a, z1)}${sweep(cx, cy, r, a, a + s * Math.PI, z1)}L${on(a + Math.PI, z0)}${sweep(cx, cy, r, a + s * Math.PI, a + 2 * s * Math.PI, z0)}Z`;
  };

  /** The sides of an extruded outline (clockwise on the page) that can be seen, with the way each one faces. */
  const sides = (points: Vector[], z0: number, z1: number) =>
    points.flatMap((from, i) => {
      const to = points[(i + 1) % points.length];
      const along: Vector = [
        (to[0] - from[0]) * camera.x[0] + (to[1] - from[1]) * camera.y[0],
        (to[0] - from[0]) * camera.x[1] + (to[1] - from[1]) * camera.y[1],
      ];
      if (cross(along, camera.z) >= -1e-6) return [];
      const dx = Math.abs(to[0] - from[0]);
      const dy = Math.abs(to[1] - from[1]);
      const facing = dy < 1 ? 'flat' : dx < 1 ? 'upright' : 'corner';
      return [{ facing, d: `M${p(...from, z0)}L${p(...to, z0)}L${p(...to, z1)}L${p(...from, z1)}Z` } as const];
    });

  /** The transform that lays flat lettering onto a pane, with its start at this point. */
  const lay = (x: number, y: number, z = 0) =>
    `matrix(${camera.x.join(' ')} ${camera.y.join(' ')} ${p(x, y, z)})`;

  const shift = (z: number): Vector => [round(z * camera.z[0]), round(z * camera.z[1])];

  return { at, p, line, poly, rect, circle, arc, bar, sides, lay, shift };
}

/** A wheel with teeth, as an outline in the plane of a pane. */
export function teeth(cx: number, cy: number, inner: number, outer: number, count: number, turn = 0): Vector[] {
  const points: Vector[] = [];
  for (let i = 0; i < count; i++) {
    for (const [part, r] of [[0, inner], [0.28, inner], [0.4, outer], [0.72, outer], [0.84, inner]] as const) {
      const a = turn + ((i + part) / count) * 2 * Math.PI;
      points.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]);
    }
  }
  return points;
}
