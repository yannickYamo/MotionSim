// The motor as it is built, from the kind the design chose: a permanent-magnet machine with its
// magnets on the rotor's face or buried in it, a flat direct drive of many poles, an outrunner's
// turning can, an induction motor's finned cast frame and fan cowl, a brushed motor's commutator
// and brush gear, a stepper's square frame, a reluctance machine's barriers. The finest lines
// (laminations, magnets, ribs) only up close.

import { Builder, frameOn, onCircle } from "./build";
import type { Axis, V3 } from "./build";
import { bearing, boltCircle, centreLine, hatchRing, rotorMagnets, statorFace } from "./detail";

export interface MotorShape {
  /** The design's kind: pmsm, bldc, synrm, induction, dc, dc_series, stepper. */
  kind: string;
  /** surface or buried, for a permanent-magnet machine. */
  magnets: string;
  poles: number;
  outrunner: boolean;
}

type F = ReturnType<typeof frameOn>;

const TAU = Math.PI * 2;

const CORNERS: [number, number][] = [
  [-1, -1],
  [1, -1],
  [1, 1],
  [-1, 1],
];

/** A point on a circle about the axis at `a` along it. */
const rim = (f: F, a: number, r: number, t: number): V3 => f.p(a, r * Math.cos(t), r * Math.sin(t));

function circleAt(b: Builder, f: F, axis: Axis, a: number, r: number, n = 40): void {
  b.circle(f.p(a, 0, 0), r, axis, n);
}

/** The shaft out of the front, with its key. */
function shaft(b: Builder, f: F, axis: Axis, from: number, r: number, len: number): void {
  b.cyl(f.p(from, 0, 0), r, len, axis);
  const lod = b.lod;
  b.lod = 1;
  b.poly(
    [
      f.p(from + len * 0.2, -r * 0.3, r),
      f.p(from + len * 0.9, -r * 0.3, r),
      f.p(from + len * 0.9, r * 0.3, r),
      f.p(from + len * 0.2, r * 0.3, r),
    ],
    true,
  );
  b.lod = lod;
}

/** The stator's slots for a rotor of `poles`: three phases, a slot and a half per pole, in 9 to 48. */
const slotsOf = (poles: number): number => Math.min(48, Math.max(9, Math.round((Math.max(2, poles) * 1.5) / 3) * 3));

/** The terminal box on top: its lid's inset, its gland where the leads come in; returns that point. */
function terminalBox(b: Builder, f: F, a: number, r: number, len: number): V3 {
  const [w, d, h] = [len * 0.4, r * 0.5, r * 0.3];
  b.box(f.p(a - len * 0.2, -r * 0.25, r), f.size(w, d, h));
  b.as("fine", () => {
    const i = Math.min(w, d) * 0.12;
    b.poly(
      [f.p(a - w / 2 + i, -d / 2 + i, r + h), f.p(a + w / 2 - i, -d / 2 + i, r + h),
        f.p(a + w / 2 - i, d / 2 - i, r + h), f.p(a - w / 2 + i, d / 2 - i, r + h)],
      true,
    ); // prettier-ignore
  });
  // The gland on its side, towards the leads.
  b.as("edge", () => b.cyl(f.p(a - w * 0.1, d / 2, r + h * 0.5), h * 0.28, d * 0.35, axisAcross(f), false));
  return f.p(a, 0, r * 1.3);
}

/** The axis across the frame's first cross direction (the gland's). */
function axisAcross(f: F): Axis {
  const o = f.p(0, 0, 0);
  const u = f.p(0, 1, 0);
  return u[0] !== o[0] ? "x" : u[1] !== o[1] ? "y" : "z";
}

/** A machine's face cut open where it shows: the stator's teeth and coils, the rotor's magnets
 *  inside them, the bearing on the shaft. The cut a service manual draws, on the face at `a`. */
function cutFace(b: Builder, f: F, a: number, r: number, s: MotorShape): void {
  const bore = r * 0.6;
  statorFace(b, f, a, r * 0.88, bore, slotsOf(s.poles));
  if (s.kind === "synrm" || s.kind === "induction") rotorFace(b, f, a, bore * 0.96, s, 0);
  else rotorMagnets(b, f, a, bore * 0.96, s.poles, s.magnets === "buried");
  bearing(b, f, a, r * 0.13, r * 0.26);
}

/** The rotor's face, cut away: its magnets on the surface or buried, or a reluctance rotor's barriers. */
function rotorFace(b: Builder, f: F, a: number, r: number, s: MotorShape, at: 0 | 1 = 1): void {
  const lod = b.lod;
  b.lod = at;
  circleAt(b, f, axisOf(f), a, r, 48);
  const n = Math.max(2, s.poles);
  for (let k = 0; k < n; k++) {
    const t0 = (k / n) * TAU;
    const t1 = ((k + 0.8) / n) * TAU;
    if (s.kind === "synrm") {
      for (const q of [0.55, 0.75])
        b.poly([rim(f, a, r * 0.9, t0), rim(f, a, r * q, (t0 + t1) / 2), rim(f, a, r * 0.9, t1)]);
    } else if (s.magnets === "buried") {
      const m = (t0 + t1) / 2;
      b.poly([rim(f, a, r * 0.88, t0 + 0.1 / n), rim(f, a, r * 0.6, m), rim(f, a, r * 0.88, t1 - 0.1 / n)]);
    } else {
      b.poly([rim(f, a, r, t0), rim(f, a, r * 0.86, t0), rim(f, a, r * 0.86, t1), rim(f, a, r, t1)]);
    }
  }
  b.lod = lod;
}

/** The axis a frame runs along. */
function axisOf(f: F): Axis {
  const o = f.p(0, 0, 0);
  const e = f.p(1, 0, 0);
  return e[0] !== o[0] ? "x" : e[1] !== o[1] ? "y" : "z";
}

/** Laminations: the stack's rings, drawn only close. */
function laminations(b: Builder, f: F, axis: Axis, a0: number, len: number, r: number): void {
  const lod = b.lod;
  b.lod = 2;
  const n = Math.max(6, Math.round(len / 1.5));
  for (let k = 1; k < n; k++) circleAt(b, f, axis, a0 + (len * k) / n, r, 40);
  b.lod = lod;
}

/** A machine in a round frame: stator, end bells with bolts, shaft, terminal box. */
function inrunner(b: Builder, f: F, axis: Axis, r: number, len: number, s: MotorShape): V3 {
  const bell = len * 0.16;
  b.cyl(f.p(bell, 0, 0), r, len - 2 * bell, axis);
  b.cyl(f.p(0, 0, 0), r * 0.92, bell, axis);
  b.cyl(f.p(len - bell, 0, 0), r * 0.92, bell, axis);
  shaft(b, f, axis, len, r * 0.12, Math.max(len * 0.35, r * 0.4));
  // The front bell's bolts, and the machine cut open on its face: stator, rotor, bearing.
  boltCircle(b, f, len, r * 0.84, 6, r * 0.04);
  cutFace(b, f, len + 0.3, r * 0.82, s);
  // The frame's wall cut through, hatched, between the bell's rim and the stator's yoke.
  hatchRing(b, f, len + 0.3, r * 0.74, r * 0.9, r * 0.07);
  // The rear bell's bolts and its seam with the frame.
  boltCircle(b, f, 0, r * 0.8, 4, r * 0.035);
  laminations(b, f, axis, bell, len - 2 * bell, r);
  return terminalBox(b, f, len * 0.5, r, len);
}

/** An induction motor: a cast frame with ribs, feet, the fan cowl behind with its grille. */
function induction(b: Builder, f: F, axis: Axis, r: number, len: number, s: MotorShape): V3 {
  const box = inrunner(b, f, axis, r, len, { ...s, kind: "induction", magnets: "" });
  const cowl = len * 0.32;
  b.cyl(f.p(-cowl, 0, 0), r * 1.02, cowl, axis);
  const lod = b.lod;
  b.lod = 1;
  for (const q of [0.25, 0.45, 0.65, 0.85]) circleAt(b, f, axis, -cowl, r * q, 32);
  // The cooling fan behind the grille: its blades from the hub.
  b.as("fine", () => {
    for (let k = 0; k < 9; k++) {
      const t = (k / 9) * TAU;
      b.poly([
        rim(f, -cowl * 0.5, r * 0.2, t),
        rim(f, -cowl * 0.5, r * 0.6, t + 0.25),
        rim(f, -cowl * 0.5, r * 0.9, t + 0.32),
      ]);
    }
  });
  for (let k = 0; k < 24; k++) {
    const t = (k / 24) * TAU;
    if (Math.sin(t) > 0.85) continue;
    b.poly([
      rim(f, len * 0.16, r, t),
      rim(f, len * 0.16, r * 1.1, t),
      rim(f, len * 0.84, r * 1.1, t),
      rim(f, len * 0.84, r, t),
    ]);
  }
  b.lod = lod;
  for (const u of [-0.7, 0.45]) b.box(f.p(len * 0.2, r * u, -r * 1.12), f.size(len * 0.6, r * 0.25, r * 0.2));
  return box;
}

/** A brushed motor: a plain can, and behind it the commutator's bars and the brush holders. */
function brushed(b: Builder, f: F, axis: Axis, r: number, len: number): V3 {
  b.cyl(f.p(0, 0, 0), r, len, axis);
  shaft(b, f, axis, len, r * 0.12, len * 0.3);
  const cr = r * 0.38;
  b.cyl(f.p(-len * 0.22, 0, 0), cr, len * 0.22, axis);
  const lod = b.lod;
  b.lod = 1;
  for (let k = 0; k < 16; k++) b.seg(rim(f, -len * 0.22, cr, (k / 16) * TAU), rim(f, 0, cr, (k / 16) * TAU));
  for (const side of [1, -1]) {
    const at = f.p(-len * 0.16, -r * 0.12, side > 0 ? cr : -cr - r * 0.28);
    b.box(at, f.size(len * 0.1, r * 0.24, r * 0.28));
    b.helix(f.p(-len * 0.11, 0, side * (cr + r * 0.3)), r * 0.06, r * 0.2 * side, 5, axis === "z" ? "y" : "z");
  }
  for (const q of [0.3, 0.5, 0.7]) circleAt(b, f, axis, len * q, r, 40);
  b.lod = lod;
  return f.p(-len * 0.1, 0, r);
}

/** A stepper: square frame with chamfered corners, two caps, the boss and its D-cut shaft. */
function stepper(b: Builder, f: F, axis: Axis, r: number, len: number): V3 {
  const side = r * 2;
  const square = (a: number, k: number) => {
    const h = (side / 2) * k;
    const c = h * 0.82;
    b.poly(
      [
        f.p(a, -c, -h),
        f.p(a, c, -h),
        f.p(a, h, -c),
        f.p(a, h, c),
        f.p(a, c, h),
        f.p(a, -c, h),
        f.p(a, -h, c),
        f.p(a, -h, -c),
      ],
      true,
    );
  };
  for (const a of [0, len * 0.12, len * 0.88, len]) square(a, 1);
  for (const [u, v] of CORNERS)
    b.seg(f.p(0, u * side * 0.41, v * side * 0.5), f.p(len, u * side * 0.41, v * side * 0.5));
  b.box(f.p(0, -side / 2, -side / 2), f.size(len, side, side), true);
  b.cyl(f.p(len, 0, 0), r * 0.5, len * 0.05, axis);
  b.cyl(f.p(len * 1.05, 0, 0), r * 0.12, len * 0.5, axis);
  const lod = b.lod;
  b.lod = 1;
  for (const [u, v] of CORNERS) b.circle(f.p(len, u * side * 0.38, v * side * 0.38), r * 0.06, axis, 10);
  b.seg(f.p(len * 1.15, r * 0.06, r * 0.1), f.p(len * 1.55, r * 0.06, r * 0.1));
  b.lod = lod;
  return f.p(len * 0.5, side / 2, 0);
}

/** An outrunner: the base cross that mounts it, the stator inside, the can that turns over it. */
function outrunner(b: Builder, f: F, axis: Axis, r: number, len: number, s: MotorShape): V3 {
  for (const t of [0, 0.5 * Math.PI]) b.poly([rim(f, 0, r * 1.1, t), rim(f, 0, r * 1.1, t + Math.PI)]);
  b.cyl(f.p(0, 0, 0), r * 0.45, len * 0.15, axis);
  // The stator under the can, seen in the gap at its foot: teeth out to the magnets, their coils.
  statorFace(b, f, len * 0.15, r * 0.35, r * 0.9, slotsOf(s.poles));
  b.cyl(f.p(len * 0.15, 0, 0), r, len * 0.85, axis);
  b.cyl(f.p(len, 0, 0), r * 0.1, len * 0.45, axis);
  const lod = b.lod;
  b.lod = 1;
  // The can's top: its spokes and vents, the magnets seen through them round its inside.
  for (let k = 0; k < 6; k++) b.seg(rim(f, len, r * 0.16, (k / 6) * TAU), rim(f, len, r * 0.92, (k / 6) * TAU));
  rotorFace(b, f, len, r * 0.98, { ...s, magnets: "surface" });
  b.lod = 2;
  for (let k = 1; k < 8; k++) circleAt(b, f, axis, len * 0.15 + (len * 0.85 * k) / 8, r, 40);
  b.lod = lod;
  return f.p(len * 0.08, r * 0.5, 0);
}

/** A direct drive's flat ring, cut open on the face it shows: the rotor's rim with its magnets, the
 *  stator's teeth inside it, its yoke and its spider to the shaft. Read at a glance as a motor. */
function ring(b: Builder, f: F, axis: Axis, r: number, len: number, s: MotorShape): V3 {
  b.tube(f.p(0, 0, 0), r, len, axis, true);
  // The rotor's rim with its magnets inside it, then the stator: its teeth out towards them, each
  // with its coil, on its yoke; the spider's arms to the hub and its bearing on the shaft.
  rotorMagnets(b, f, len, r * 0.9, Math.max(16, s.poles));
  statorFace(b, f, len, r * 0.62, r * 0.85, Math.max(18, Math.min(36, Math.round((s.poles * 0.75) / 3) * 3)));
  circleAt(b, f, axis, len, r * 0.16, 24);
  b.as("edge", () => {
    for (let k = 0; k < 6; k++) {
      const t = (k / 6) * TAU + 0.26;
      for (const d of [-0.05, 0.05]) b.seg(rim(f, len, r * 0.17, t + d * 1.6), rim(f, len, r * 0.6, t + d * 0.45));
    }
  });
  bearing(b, f, len + 0.4, r * 0.07, r * 0.145);
  // The rotor's cup cut through, hatched, outside its magnets.
  hatchRing(b, f, len + 0.2, r * 0.91, r * 0.99, r * 0.035);
  b.cyl(f.p(len, 0, 0), r * 0.07, r * 0.25, axis, false);
  boltCircle(b, f, len, r * 0.4, 8, r * 0.025);
  return terminalBox(b, f, len * 0.5, r, len);
}

/** The motor from the design, at `at` (its rear face's centre), running along `axis`, radius `r`
 *  and length `len`. Returns where its cable comes in. */
export function motorOf(b: Builder, at: V3, axis: Axis, r: number, len: number, s: MotorShape): V3 {
  b.in("motor", 0);
  const f = frameOn(at, axis);
  // The shaft's centre line through the machine and past its ends, as a drawing marks an axis.
  centreLine(b, f, -len * 0.15, len * 1.6, Math.max(6, len * 0.12));
  if (s.outrunner) return outrunner(b, f, axis, r, len, s);
  if (s.kind === "induction") return induction(b, f, axis, r, len, s);
  if (s.kind === "dc" || s.kind === "dc_series") return brushed(b, f, axis, r, len);
  if (s.kind === "stepper") return stepper(b, f, axis, r, len);
  if (s.poles >= 16 && (s.kind === "pmsm" || s.kind === "bldc")) return ring(b, f, axis, r, len, s);
  return inrunner(b, f, axis, r, len, s);
}

/** A machine's proportions from its poles: many poles make a flat ring, few a long body. */
export function proportions(s: MotorShape, size: number): { r: number; len: number } {
  if (s.outrunner) return { r: size * 0.5, len: size * 0.45 };
  if (s.kind === "stepper") return { r: size * 0.5, len: size * 0.9 };
  if (s.poles >= 16) return { r: size * 0.5, len: size * 0.18 };
  return { r: size * 0.32, len: size * (s.poles <= 4 ? 1 : 0.75) };
}

export { onCircle };
