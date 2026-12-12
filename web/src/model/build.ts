// The product model's geometry, built once from the design: fine lines in buckets by group and
// level of detail, and the solids that hide what is behind them and are pressed. In millimetres,
// z up. Nothing here draws: the renderer (render3.ts) and the flat fallback read what is built.

export type V3 = [number, number, number];

/** How close the camera must be for a line to be drawn: 0 always, 1 from the board, 2 from a stage. */
export type Lod = 0 | 1 | 2;

/** A line's place in the drawing's hierarchy, as an engineering drawing weighs it: the outline a
 *  part is read by (heavy), its edges (medium), and its detail (fine: teeth, windings, ribs, fins). */
export type Tier = "sil" | "edge" | "fine";

/** A solid that hides what is behind it, and that a press can find. */
export type Solid =
  | { group: string; kind: "box"; at: V3; size: V3 }
  | { group: string; kind: "cyl"; at: V3; r: number; len: number; axis: "x" | "y" | "z" }
  /** A modelled part's own faces (modelled.ts), as the renderer's scene holds them: y up. */
  | { group: string; kind: "mesh"; pos: Float32Array; index: Uint32Array };

/** The built model: lines by group and detail, solids, and named points. */
export interface Built {
  lines: Map<string, { group: string; lod: Lod; tier: Tier; xyz: number[] }>;
  solids: Solid[];
  /** The bounding box of each group, for the camera and for a press. */
  bounds: Map<string, Bounds>;
}

/** A group's box, and its outermost points as the fixed iso view sees them (the camera frames those). */
export interface Bounds {
  min: V3;
  max: V3;
  /** The points furthest left, right, down and up in the view. */
  ext?: V3[];
}

/** The view's right and up, in mm, for the camera looking from (1, 1, 1): signs do not matter here. */
const R = (p: V3): number => p[1] - p[0];
const U = (p: V3): number => 2 * p[2] - p[0] - p[1];

const ring = (n: number) => Array.from({ length: n + 1 }, (_, i) => (i / n) * Math.PI * 2);

/** Which way a board's top faces: up, or standing across an axis. Its own x and y are laid along
 *  the face so that x by y is the facing direction; a standing board's y is always up (z). */
export type Facing = "up" | "+x" | "-x" | "+y" | "-y" | "turned" | "quarter";

/** The board's own axes in the product, as columns: its x, its y, and its top's normal. */
export const AXES: Record<Facing, [V3, V3, V3]> = {
  up: [
    [1, 0, 0],
    [0, 1, 0],
    [0, 0, 1],
  ],
  "+x": [
    [0, 1, 0],
    [0, 0, 1],
    [1, 0, 0],
  ],
  "-x": [
    [0, -1, 0],
    [0, 0, 1],
    [-1, 0, 0],
  ],
  "+y": [
    [-1, 0, 0],
    [0, 0, 1],
    [0, 1, 0],
  ],
  "-y": [
    [1, 0, 0],
    [0, 0, 1],
    [0, -1, 0],
  ],
  /** Lying up, turned half round: a product drawn facing the other way. */
  turned: [
    [-1, 0, 0],
    [0, -1, 0],
    [0, 0, 1],
  ],
  /** Lying up, turned a quarter round: a product's front, drawn on its own +y, seen from +x. */
  quarter: [
    [0, -1, 0],
    [1, 0, 0],
    [0, 0, 1],
  ],
};

/** A point of a board's own frame in the product: `origin + scale * (x u + y v + z n)`. */
export function placed(p: V3, origin: V3, scale: number, facing: Facing): V3 {
  const [u, v, n] = AXES[facing];
  const q = (k: number) => origin[k] + scale * (p[0] * u[k] + p[1] * v[k] + p[2] * n[k]);
  return [q(0), q(1), q(2)];
}

/** A group's bounds widened to hold a point. */
export function growBounds(bounds: Map<string, Bounds>, group: string, p: V3): void {
  const b = bounds.get(group);
  if (!b) {
    bounds.set(group, { min: [...p], max: [...p], ext: [[...p], [...p], [...p], [...p]] });
    return;
  }
  for (let k = 0; k < 3; k++) {
    b.min[k] = Math.min(b.min[k], p[k]);
    b.max[k] = Math.max(b.max[k], p[k]);
  }
  const e = b.ext!;
  if (R(p) < R(e[0])) e[0] = [...p];
  if (R(p) > R(e[1])) e[1] = [...p];
  if (U(p) < U(e[2])) e[2] = [...p];
  if (U(p) > U(e[3])) e[3] = [...p];
}

const AXIS_K = { x: 0, y: 1, z: 2 } as const;
const AXIS_OF = ["x", "y", "z"] as const;

export class Builder {
  readonly out: Built = { lines: new Map(), solids: [], bounds: new Map() };
  group = "shell";
  lod: Lod = 0;
  /** The weight the lines drawn now take in the hierarchy. */
  tier: Tier = "edge";
  /** Where the lines drawn now are moved to: the board is built at its own origin. */
  origin: V3 = [0, 0, 0];
  /** How much what is drawn now is scaled about the origin: a board fitted into its product. */
  scale = 1;
  /** Which way what is drawn now faces: a board standing across an axis is drawn flat and turned. */
  facing: Facing = "up";
  /** A part drawn at its own origin and set where it goes on the board: moved by `o`, scaled by `k`
   *  (a part shrunk to fit its area), before the board's own placing. */
  local: { o: V3; k: number } = { o: [0, 0, 0], k: 1 };

  at(p: V3): V3 {
    const { o, k } = this.local;
    return placed([o[0] + k * p[0], o[1] + k * p[1], o[2] + k * p[2]], this.origin, this.scale, this.facing);
  }

  /** A box drawn now, as the product's own box: its corners turned, its size kept. */
  private boxAt(at: V3, size: V3): { at: V3; size: V3 } {
    const a = this.at(at);
    const b = this.at([at[0] + size[0], at[1] + size[1], at[2] + size[2]]);
    const lo: V3 = [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.min(a[2], b[2])];
    return { at: lo, size: [Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1]), Math.abs(b[2] - a[2])] };
  }

  /** A cylinder drawn now, as the product's own: its axis turned, its base the lower end. */
  private cylAt(at: V3, len: number, axis: Axis): { at: V3; len: number; axis: Axis } {
    const a = this.at(at);
    const b = this.at(along(at, len, axis));
    const k = [0, 1, 2].find((i) => Math.abs(b[i] - a[i]) > 1e-9) ?? AXIS_K[axis];
    return { at: b[k] < a[k] ? b : a, len: Math.abs(b[k] - a[k]), axis: AXIS_OF[k] };
  }

  /** Lines drawn under `group` at `lod` until set back. */
  in(group: string, lod: Lod = 0): this {
    this.group = group;
    this.lod = lod;
    this.tier = "edge";
    return this;
  }

  /** Lines drawn by `draw` at a tier, the tier set back after. */
  as(tier: Tier, draw: () => void): void {
    const was = this.tier;
    this.tier = tier;
    draw();
    this.tier = was;
  }

  /** A point of a group that draws nothing: it only widens the group's bounds. */
  mark(p: V3): void {
    this.grow(this.at(p));
  }

  private grow(p: V3): void {
    growBounds(this.out.bounds, this.group, p);
  }

  seg(a0: V3, b0: V3): void {
    const [a, b] = [this.at(a0), this.at(b0)];
    const key = `${this.group}|${this.lod}|${this.tier}`;
    let bucket = this.out.lines.get(key);
    if (!bucket) {
      bucket = { group: this.group, lod: this.lod, tier: this.tier, xyz: [] };
      this.out.lines.set(key, bucket);
    }
    bucket.xyz.push(...a, ...b);
    this.grow(a);
    this.grow(b);
  }

  /** A polyline through the points; closed back to the first where asked. */
  poly(points: V3[], closed = false): void {
    for (let i = 1; i < points.length; i++) this.seg(points[i - 1], points[i]);
    if (closed && points.length > 2) this.seg(points[points.length - 1], points[0]);
  }

  /** A circle about `c`, in the plane normal to the axis. */
  circle(c: V3, r: number, axis: "x" | "y" | "z" = "z", n = 32): void {
    this.poly(ring(n).map((t) => onCircle(c, r, t, axis)));
  }

  /** A box's twelve edges, and its solid where it hides what is behind it. */
  box(at: V3, size: V3, solid = true): void {
    const [x, y, z] = at;
    const [w, d, h] = size;
    const c: V3[] = [
      [x, y, z], [x + w, y, z], [x + w, y + d, z], [x, y + d, z],
      [x, y, z + h], [x + w, y, z + h], [x + w, y + d, z + h], [x, y + d, z + h],
    ]; // prettier-ignore
    const edges = [
      [0, 1],
      [1, 2],
      [2, 3],
      [3, 0],
      [4, 5],
      [5, 6],
      [6, 7],
      [7, 4],
      [0, 4],
      [1, 5],
      [2, 6],
      [3, 7],
    ];
    for (const [a, b] of edges) this.seg(c[a], c[b]);
    if (solid) this.out.solids.push({ group: this.group, kind: "box", ...this.boxAt(at, size) });
  }

  /** A box that only hides what is behind it and is pressed, drawing no line: a rounded part's core. */
  hide(at: V3, size: V3): void {
    this.out.solids.push({ group: this.group, kind: "box", ...this.boxAt(at, size) });
  }

  /** A face that dims what is behind it, as glass would: the product's case. */
  glass(at: V3, size: V3, opaque = false): void {
    // An opaque shell (a house's walls) hides what is behind it nearly all the way.
    this.out.solids.push({ group: opaque ? "veil" : "glass", kind: "box", ...this.boxAt(at, size) });
  }

  /** A cylinder: its two end circles and a few lines along it; its solid where it hides. */
  cyl(at: V3, r: number, len: number, axis: "x" | "y" | "z" = "z", solid = true): void {
    const end = along(at, len, axis);
    this.circle(at, r, axis);
    this.circle(end, r, axis);
    for (const t of [0.25, 0.75, 1.25, 1.75].map((k) => k * Math.PI)) {
      this.seg(onCircle(at, r, t, axis), onCircle(end, r, t, axis));
    }
    if (solid)
      this.out.solids.push({
        group: this.group,
        kind: "cyl",
        r: r * this.scale * this.local.k,
        ...this.cylAt(at, len, axis),
      });
  }

  /** A tube seen from the iso view: its two end circles and its two outline lines only, the edges
   *  an eye reads as one body (a tub, a can), with nothing drawn across it. */
  tube(at: V3, r: number, len: number, axis: "x" | "y" | "z" = "z", solid = false): void {
    const end = along(at, len, axis);
    this.circle(at, r, axis, 64);
    this.circle(end, r, axis, 64);
    // From (1, 1, 1) a tube along any axis shows its outline at these two angles.
    this.as("sil", () => {
      for (const t of [0.75 * Math.PI, 1.75 * Math.PI]) this.seg(onCircle(at, r, t, axis), onCircle(end, r, t, axis));
    });
    if (solid)
      this.out.solids.push({
        group: this.group,
        kind: "cyl",
        r: r * this.scale * this.local.k,
        ...this.cylAt(at, len, axis),
      });
  }

  /** A winding: a helix of `turns` about an axis from `at`, over `len`. */
  helix(at: V3, r: number, len: number, turns: number, axis: "x" | "y" | "z" = "x"): void {
    const n = Math.max(8, Math.round(turns * 12));
    const pts = Array.from({ length: n + 1 }, (_, i) => {
      const k = i / n;
      return onCircle(along(at, len * k, axis), r, k * turns * Math.PI * 2, axis);
    });
    this.poly(pts);
  }
}

/** A point on a circle about `c` of radius r at angle t, in the plane normal to `axis`. */
export function onCircle(c: V3, r: number, t: number, axis: "x" | "y" | "z"): V3 {
  const [u, v] = [r * Math.cos(t), r * Math.sin(t)];
  if (axis === "z") return [c[0] + u, c[1] + v, c[2]];
  if (axis === "y") return [c[0] + u, c[1], c[2] + v];
  return [c[0], c[1] + u, c[2] + v];
}

/** The point `len` along an axis from `at`. */
export function along(at: V3, len: number, axis: "x" | "y" | "z"): V3 {
  const k = axis === "x" ? 0 : axis === "y" ? 1 : 2;
  const p: V3 = [...at];
  p[k] += len;
  return p;
}

export type Axis = "x" | "y" | "z";

/** A frame along an axis from `at`: `p(a, u, v)` is `a` along the axis and (u, v) across it, so
 *  one drawing serves a motor lying along y, along x, or standing on z. */
export function frameOn(
  at: V3,
  axis: Axis,
): { p: (a: number, u: number, v: number) => V3; size: (a: number, u: number, v: number) => V3 } {
  const [x, y, z] = at;
  if (axis === "x") return { p: (a, u, v) => [x + a, y + u, z + v], size: (a, u, v) => [a, u, v] };
  if (axis === "z") return { p: (a, u, v) => [x + u, y + v, z + a], size: (a, u, v) => [u, v, a] };
  return { p: (a, u, v) => [x + u, y + a, z + v], size: (a, u, v) => [u, a, v] };
}
