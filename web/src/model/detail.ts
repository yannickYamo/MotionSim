// The sub-parts a service manual's cutaway draws, at the part's own scale: a stator's teeth with
// their windings, a rotor's magnets, a bearing's races and balls, a gear's teeth, a planetary
// stage, a coil spring, a bolt circle, a housing's fins. Each is drawn on a frame along an axis
// (frameOn), its outline on the edge tier and its detail on the fine tier, so the part reads first.

import { frameOn } from "./build";
import type { Builder, V3 } from "./build";

export type F = ReturnType<typeof frameOn>;

const TAU = Math.PI * 2;

/** A point at radius r and angle t on the face `a` along the frame's axis. */
const rim = (f: F, a: number, r: number, t: number): V3 => f.p(a, r * Math.cos(t), r * Math.sin(t));

/** A circle on the face `a` along the axis, as a closed polyline. */
function ringAt(b: Builder, f: F, a: number, r: number, n = 32): void {
  b.poly(
    Array.from({ length: n + 1 }, (_, i) => rim(f, a, r, (i / n) * TAU)),
    false,
  );
}

/** A stator's face, cut: its yoke at `rYoke`, `slots` teeth from it to their shoes at `rTip` (in
 *  towards the bore of an inrunner, out towards an outer rotor's magnets), and each tooth's coil
 *  wound round it: the copper a cutaway shows between the teeth. */
export function statorFace(b: Builder, f: F, a: number, rYoke: number, rTip: number, slots: number): void {
  const at = (k: number) => rYoke + (rTip - rYoke) * k;
  const half = (TAU / slots) * 0.15;
  const shoe = (TAU / slots) * 0.38;
  b.as("edge", () => ringAt(b, f, a, rYoke, Math.max(32, slots)));
  b.as("fine", () => {
    for (let k = 0; k < slots; k++) {
      const t = (k / slots) * TAU;
      b.poly([
        rim(f, a, at(0), t - half),
        rim(f, a, at(0.9), t - half),
        rim(f, a, at(0.95), t - shoe),
        rim(f, a, at(1), t - shoe),
        rim(f, a, at(1), t + shoe),
        rim(f, a, at(0.95), t + shoe),
        rim(f, a, at(0.9), t + half),
        rim(f, a, at(0), t + half),
      ]);
      const w = half * 1.9;
      const lift = Math.abs(rTip - rYoke) * 0.04;
      // The coil's two ends across the tooth, its sides along the flanks: drawn as its end turns.
      b.seg(rim(f, a + lift, at(0.1), t - w), rim(f, a + lift, at(0.1), t + w));
      b.seg(rim(f, a + lift, at(0.78), t - w), rim(f, a + lift, at(0.78), t + w));
    }
  });
}

/** A rotor's face: its magnets as segments on its rim (or buried as a V), its hub to the shaft. */
export function rotorMagnets(b: Builder, f: F, a: number, r: number, poles: number, buried = false): void {
  const n = Math.max(2, poles);
  b.as("fine", () => {
    for (let k = 0; k < n; k++) {
      const t0 = (k / n) * TAU + 0.04;
      const t1 = ((k + 1) / n) * TAU - 0.04;
      if (buried) {
        const m = (t0 + t1) / 2;
        b.poly([rim(f, a, r * 0.9, t0), rim(f, a, r * 0.62, m), rim(f, a, r * 0.9, t1)]);
      } else b.poly([rim(f, a, r, t0), rim(f, a, r * 0.86, t0), rim(f, a, r * 0.86, t1), rim(f, a, r, t1)]);
    }
  });
  b.as("edge", () => ringAt(b, f, a, r, Math.max(32, n * 2)));
}

/** A ball bearing seen on its face: its two races and its balls between them. */
export function bearing(b: Builder, f: F, a: number, rIn: number, rOut: number): void {
  const mid = (rIn + rOut) / 2;
  const ball = (rOut - rIn) * 0.3;
  const n = Math.max(7, Math.min(14, Math.round((TAU * mid) / (ball * 3.2))));
  b.as("edge", () => {
    ringAt(b, f, a, rOut, 32);
    ringAt(b, f, a, rIn, 24);
  });
  b.as("fine", () => {
    ringAt(b, f, a, mid + ball * 1.15, 32);
    for (let k = 0; k < n; k++) {
      const c = rim(f, a, mid, (k / n) * TAU);
      b.poly(Array.from({ length: 7 }, (_, i) => addOn(f, c, ball, (i / 6) * TAU)));
    }
  });
}

/** A small circle about a point of a face, in the face's plane. */
function addOn(f: F, c: V3, r: number, t: number): V3 {
  const o = f.p(0, 0, 0);
  const u = f.p(0, 1, 0);
  const v = f.p(0, 0, 1);
  const k = (i: number) => c[i] + r * Math.cos(t) * (u[i] - o[i]) + r * Math.sin(t) * (v[i] - o[i]);
  return [k(0), k(1), k(2)];
}

/** A spur gear: its toothed face at `a`, its back face's circle at `a + h`, its bore. Internal
 *  where `inside` (a ring gear's teeth point in). */
function gear(b: Builder, f: F, a: number, r: number, o: { teeth: number; h: number; inside?: boolean }): void {
  const { teeth, h, inside = false } = o;
  const depth = Math.min(r * 0.12, (TAU * r) / teeth / 1.6) * (inside ? -1 : 1);
  const pts: V3[] = [];
  for (let k = 0; k < teeth; k++) {
    const t = (k / teeth) * TAU;
    const p = TAU / teeth;
    pts.push(
      rim(f, a, r - depth / 2, t),
      rim(f, a, r + depth / 2, t + p * 0.18),
      rim(f, a, r + depth / 2, t + p * 0.45),
      rim(f, a, r - depth / 2, t + p * 0.63),
    );
  }
  pts.push(pts[0]);
  b.as("fine", () => b.poly(pts));
  b.as("edge", () => ringAt(b, f, a + h, r + (inside ? -depth / 2 : depth / 2), 32));
}

/** A planetary stage on the face `a`: the ring gear in its housing, three planets on the carrier,
 *  the sun on the input shaft, each planet's pin. */
export function planetary(b: Builder, f: F, a: number, R: number, h: number): void {
  const sun = R * 0.3;
  const planet = (R - sun) / 2 - R * 0.03;
  const orbit = sun + planet + R * 0.03;
  gear(b, f, a, R, { teeth: Math.round(R * 1.3) + 30, h, inside: true });
  gear(b, f, a, sun, { teeth: Math.max(10, Math.round(sun * 1.4)), h });
  for (let k = 0; k < 3; k++) {
    const t = (k / 3) * TAU + 0.5;
    const c = rim(f, 0, orbit, t);
    const g = frameOn([c[0], c[1], c[2]], axisOf(f));
    gear(b, g, a, planet, { teeth: Math.max(12, Math.round(planet * 1.4)), h });
    b.as("fine", () => ringAt(b, g, a, planet * 0.25, 16));
  }
}

/** The axis a frame runs along, read back from it. */
function axisOf(f: F): "x" | "y" | "z" {
  const o = f.p(0, 0, 0);
  const e = f.p(1, 0, 0);
  return e[0] !== o[0] ? "x" : e[1] !== o[1] ? "y" : "z";
}

/** A coil spring between two points: `turns` turns of radius r about the line between them. */
export function spring(b: Builder, from: V3, to: V3, r: number, turns: number): void {
  const d: V3 = [to[0] - from[0], to[1] - from[1], to[2] - from[2]];
  const len = Math.hypot(...d);
  const w: V3 = [d[0] / len, d[1] / len, d[2] / len];
  const seed: V3 = Math.abs(w[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0];
  const u = norm(cross(w, seed));
  const v = cross(w, u);
  const n = Math.max(24, Math.round(turns * 10));
  const pts = Array.from({ length: n + 1 }, (_, i): V3 => {
    const k = i / n;
    const t = k * turns * TAU;
    const [c, s] = [Math.cos(t) * r, Math.sin(t) * r];
    return [0, 1, 2].map((j) => from[j] + d[j] * k + u[j] * c + v[j] * s) as V3;
  });
  b.as("fine", () => b.poly(pts));
}

const cross = (a: V3, c: V3): V3 => [a[1] * c[2] - a[2] * c[1], a[2] * c[0] - a[0] * c[2], a[0] * c[1] - a[1] * c[0]];
const norm = (a: V3): V3 => {
  const l = Math.hypot(...a);
  return [a[0] / l, a[1] / l, a[2] / l];
};

/** `n` bolt heads on a circle of radius R on the face `a`. */
export function boltCircle(b: Builder, f: F, a: number, R: number, n: number, r: number): void {
  b.as("fine", () => {
    for (let k = 0; k < n; k++) {
      const c = rim(f, a, R, (k / n) * TAU + Math.PI / n);
      b.poly(Array.from({ length: 7 }, (_, i) => addOn(f, c, r, (i / 6) * TAU)));
    }
  });
}

/** A damper standing on the base at `foot`, `h` tall: its body, its rod out of the top, its two eyes. */
export function damper(b: Builder, foot: V3, h: number, r: number): void {
  const [x, y, z] = foot;
  b.as("edge", () => b.cyl([x, y, z + r], r, h * 0.55, "z", false));
  b.as("fine", () => {
    b.cyl([x, y, z + r + h * 0.55], r * 0.32, h * 0.45 - 2 * r, "z", false);
    for (const at of [z + r * 0.5, z + h - r * 0.5]) b.circle([x, y, at], r * 0.5, "y", 12);
  });
}

/** A cut face's hatching: lines at 45° across the ring from `r0` to `r1` on the face `a`, `pitch`
 *  apart, as a section is hatched on a drawing so the eye reads it as cut metal. */
export function hatchRing(b: Builder, f: F, a: number, r0: number, r1: number, pitch: number): void {
  const [c, s] = [Math.SQRT1_2, Math.SQRT1_2];
  const at = (d: number, t: number): V3 => f.p(a, d * c - t * s, d * s + t * c);
  b.as("fine", () => {
    for (let d = -r1 + pitch / 2; d < r1; d += pitch) {
      const out = Math.sqrt(r1 * r1 - d * d);
      if (Math.abs(d) >= r0) b.seg(at(d, -out), at(d, out));
      else {
        const inn = Math.sqrt(r0 * r0 - d * d);
        b.seg(at(d, -out), at(d, -inn));
        b.seg(at(d, inn), at(d, out));
      }
    }
  });
}

/** A centre line along the frame's axis from `a0` to `a1`: long dash, gap, short dash, gap. */
export function centreLine(b: Builder, f: F, a0: number, a1: number, unit: number): void {
  b.as("fine", () => {
    for (let a = a0; a < a1; a += unit * 1.6) {
      b.seg(f.p(a, 0, 0), f.p(Math.min(a1, a + unit), 0, 0));
      if (a + unit * 1.25 < a1) b.seg(f.p(a + unit * 1.2, 0, 0), f.p(a + unit * 1.3, 0, 0));
    }
  });
}
