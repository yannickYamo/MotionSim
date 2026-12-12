// A product's smooth body, drawn as a hidden-line drawing from the model's fixed isometric view:
// a surface given by its parameters (a lofted car body, a lathed motor bell, a drone's rounded
// arm) is drawn by its outline where it turns away from the eye, and by its creases and the
// curves laid on it (windows, shut lines, arches) where they face the eye. What faces away is not
// drawn, so the body reads as a solid product while the boards inside stay seen through its
// glass. The view never turns (camera3.ts), so the outline is exact and built once.

import { frameOn } from "./build";
import type { Axis, Builder, V3 } from "./build";

/** A surface: (u, v) in [0, 1]² to a point in the builder's current frame. */
export type Surf = (u: number, v: number) => V3;

/** The eye's direction, in the product's frame: the camera stands at +x, +y, +z. */
const EYE: V3 = [1, 1, 1];
const H = 1e-4;

const sub = (a: V3, b: V3): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const cross = (a: V3, b: V3): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a: V3, b: V3): number => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/** A drawn surface: how much each point faces the eye (> 0 seen), in the product's frame. */
export interface Skin {
  P: Surf;
  facing: (u: number, v: number) => number;
  /** Which of its lines are drawn, where another body hides the rest (a far wheel under the car). */
  keep?: (p: V3) => boolean;
}

/** A line of the surface, where it is kept. */
function draw(b: Builder, s: Skin, a: V3, c: V3): void {
  if (!s.keep || s.keep([(a[0] + c[0]) / 2, (a[1] + c[1]) / 2, (a[2] + c[2]) / 2])) b.seg(a, c);
}

/** The surface as the builder places it, oriented so that its outside faces out (its normal
 *  points away from its middle over most of it). */
function skinOf(b: Builder, P: Surf, nu: number, nv: number): Skin {
  const W = (u: number, v: number): V3 => b.at(P(u, v));
  const raw = (u: number, v: number): number => {
    const [u0, u1] = u < H ? [u, u + H] : [u - H, u];
    const [v0, v1] = v < H ? [v, v + H] : [v - H, v];
    const p = W(u0, v0);
    const n = cross(sub(W(u1, v0), p), sub(W(u0, v1), p));
    const len = Math.hypot(...n) || 1;
    return dot(n, EYE) / len;
  };
  let c: V3 = [0, 0, 0];
  const grid: [number, number][] = [];
  for (let i = 0; i <= nu; i++) for (let j = 0; j <= nv; j++) grid.push([i / nu, j / nv]);
  for (const [u, v] of grid) c = c.map((x, k) => x + W(u, v)[k] / grid.length) as V3;
  let out = 0;
  for (const [u, v] of grid) {
    const p = W(u, v);
    const [u0, u1] = u < H ? [u, u + H] : [u - H, u];
    const [v0, v1] = v < H ? [v, v + H] : [v - H, v];
    const q = W(u0, v0);
    out += Math.sign(dot(cross(sub(W(u1, v0), q), sub(W(u0, v1), q)), sub(p, c)));
  }
  const s = out < 0 ? -1 : 1;
  return { P, facing: (u, v) => s * raw(u, v) };
}

/** Where a value crosses zero between two grid points, as a parameter between them. */
const cut = (a: number, b: number): number => a / (a - b);

/** The outline: where the surface turns from facing the eye to facing away, by marching squares
 *  over the parameter grid, each crossing found on the surface itself. v runs round a closed
 *  section, so its grid is set half a cell in: a section's seam or pole never lies on a node. */
function outline(b: Builder, s: Skin, nu: number, nv: number): void {
  const f: number[][] = [];
  for (let i = 0; i <= nu; i++) f.push(Array.from({ length: nv + 1 }, (_, j) => s.facing(i / nu, (j + 0.5) / nv)));
  for (let i = 0; i < nu; i++)
    for (let j = 0; j < nv; j++) {
      const [a, c, d, e] = [f[i][j], f[i + 1][j], f[i + 1][j + 1], f[i][j + 1]];
      const pts: V3[] = [];
      const at = (u: number, v: number) => pts.push(s.P(u / nu, (v + 0.5) / nv));
      if (a > 0 !== c > 0) at(i + cut(a, c), j);
      if (c > 0 !== d > 0) at(i + 1, j + cut(c, d));
      if (d > 0 !== e > 0) at(i + 1 - cut(d, e), j + 1);
      if (e > 0 !== a > 0) at(i, j + 1 - cut(e, a));
      for (let k = 0; k + 1 < pts.length; k += 2) draw(b, s, pts[k], pts[k + 1]);
    }
}

/** A curve laid on the surface, through (u, v) = path(t), drawn only where it faces the eye. On
 *  the product's case it is a crease, drawn a tier below the outline (palette.ts). */
export function onSkin(b: Builder, s: Skin, path: (t: number) => [number, number], n = 48, closed = false): void {
  const group = b.group;
  if (group === "shell") b.group = "crease";
  creaseOn(b, s, path, n, closed);
  b.group = group;
}

function creaseOn(b: Builder, s: Skin, path: (t: number) => [number, number], n: number, closed: boolean): void {
  let prev: { p: V3; seen: boolean } | null = null;
  for (let k = 0; k <= n; k++) {
    const [u, v] = path(closed ? (k % n) / n : k / n);
    const here = { p: s.P(u, v), seen: s.facing(u, v) > 0.12 };
    if (prev && prev.seen && here.seen) draw(b, s, prev.p, here.p);
    prev = here;
  }
}

export interface SkinOpts {
  nu?: number;
  nv?: number;
  /** Creases: curves at these v, along u (a body's shoulder, a bell's rim). */
  alongU?: number[];
  /** Curves at these u, round v (a section). */
  roundV?: number[];
  keep?: (p: V3) => boolean;
}

/** A smooth body: its outline and its creases, as the eye sees it. Returns the drawn surface, so
 *  more can be laid on it (windows, shut lines). */
export function skin(b: Builder, P: Surf, o: SkinOpts = {}): Skin {
  const [nu, nv] = [o.nu ?? 48, o.nv ?? 48];
  const s = { ...skinOf(b, P, Math.min(nu, 16), Math.min(nv, 16)), keep: o.keep };
  outline(b, s, nu, nv);
  for (const v of o.alongU ?? []) onSkin(b, s, (t) => [t, v], nu * 2);
  for (const u of o.roundV ?? []) onSkin(b, s, (t) => [u, t], nv * 2);
  return s;
}

/** A smooth curve through the points (Catmull-Rom), as t runs from 0 to 1. A point repeated
 *  makes a corner. */
export function spline(pts: [number, number][]): (t: number) => [number, number] {
  const n = pts.length - 1;
  return (t) => {
    const x = Math.min(Math.max(t, 0), 1) * n;
    const i = Math.min(Math.floor(x), n - 1);
    const k = x - i;
    const [p0, p1, p2, p3] = [pts[Math.max(i - 1, 0)], pts[i], pts[i + 1], pts[Math.min(i + 2, n)]];
    const c = (q: 0 | 1) =>
      0.5 *
      (2 * p1[q] +
        (-p0[q] + p2[q]) * k +
        (2 * p0[q] - 5 * p1[q] + 4 * p2[q] - p3[q]) * k * k +
        (-p0[q] + 3 * p1[q] - 3 * p2[q] + p3[q]) * k * k * k);
    return [c(0), c(1)];
  };
}

/** A body of revolution about an axis from `at`: its profile is (distance along, radius) pairs,
 *  from one end of the axis to the other (a radius of 0 closes an end). */
export function lathe(b: Builder, at: V3, axis: Axis, profile: [number, number][], o: SkinOpts = {}): Skin {
  const f = frameOn(at, axis);
  const prof = spline(profile);
  const P: Surf = (u, v) => {
    const [a, r] = prof(u);
    const t = v * Math.PI * 2;
    return f.p(a, r * Math.cos(t), r * Math.sin(t));
  };
  return skin(b, P, { nv: 64, ...o });
}

/** A signed power: the superellipse's corner. */
const spow = (w: number, e: number): number => Math.sign(w) * Math.abs(w) ** e;

/** A box with rounded edges (a superellipsoid) from corner `at`, of `size`, drawn as a cabinet's
 *  or a pack's (the smaller `e`, the tighter the rounding). */
export function roundBox(b: Builder, at: V3, size: V3, e = 0.2, o: SkinOpts = {}): Skin {
  const c = size.map((s, k) => at[k] + s / 2);
  const P: Surf = (u, v) => {
    const th = -Math.PI / 2 + Math.PI * u;
    const ph = 2 * Math.PI * v;
    const r = spow(Math.cos(th), e);
    return [
      c[0] + (size[0] / 2) * r * spow(Math.cos(ph), e),
      c[1] + (size[1] / 2) * r * spow(Math.sin(ph), e),
      c[2] + (size[2] / 2) * spow(Math.sin(th), e),
    ];
  };
  // Its edges: the rims of its top and bottom, and the four upright ones between them.
  // Drawn as the eye reads a rounded box: its outline and the rim of its top, no hard corner.
  const s = skin(b, P, { nu: 64, nv: 96, roundV: [0.75], ...o });
  // A part's core is pressed and hides what is behind it; the case's own glass does that for it.
  if (b.group !== "shell") b.hide(at.map((a, k) => a + size[k] * 0.2) as V3, size.map((d) => d * 0.6) as V3);
  return s;
}

/** A body of revolution along any direction, from `a` towards `e`: its profile is (distance
 *  along, radius) pairs, as `lathe`'s (a wand raked down to the floor, a robot's link). */
export function latheAlong(b: Builder, a: V3, e: V3, profile: [number, number][], o: SkinOpts = {}): Skin {
  const d = sub(e, a);
  const n = Math.hypot(...d);
  const t: V3 = [d[0] / n, d[1] / n, d[2] / n];
  const helper: V3 = Math.abs(t[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0];
  const p = cross(t, helper);
  const pl = Math.hypot(...p);
  const q1: V3 = [p[0] / pl, p[1] / pl, p[2] / pl];
  const q2 = cross(t, q1);
  const prof = spline(profile);
  const P: Surf = (u, v) => {
    const [s, r] = prof(u);
    const [cs, sn] = [Math.cos(v * Math.PI * 2), Math.sin(v * Math.PI * 2)];
    return [0, 1, 2].map((k) => a[k] + s * t[k] + r * (cs * q1[k] + sn * q2[k])) as V3;
  };
  return skin(b, P, { nv: 48, ...o });
}

/** A round tube of radius `r` along a path that lies in a plane (a handle's loop or arch): its
 *  section turns with the path, square to it; `across` is the plane's normal. */
export function tubeAlong(
  b: Builder,
  path: (t: number) => V3,
  r: number,
  o: SkinOpts = {},
  across: V3 = [1, 0, 0],
): Skin {
  const P: Surf = (u, v) => {
    const p = path(u);
    const d = sub(path(Math.min(u + 1e-3, 1)), path(Math.max(u - 1e-3, 0)));
    const m = cross(across, d);
    const n = Math.hypot(...m) || 1;
    const t = v * Math.PI * 2;
    return [0, 1, 2].map((k) => p[k] + r * (Math.cos(t) * across[k] + (Math.sin(t) * m[k]) / n)) as V3;
  };
  return skin(b, P, { nu: 64, nv: 24, ...o });
}
