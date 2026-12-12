// The electric car, drawn as a car: one smooth body lofted along its length from its side
// profile, its plan and a section that narrows from the shoulder to the roof, with its wheel
// arches cut, its glass, shut lines, lamps and wheels laid on it, and only what faces the eye
// drawn (skin.ts). Nose at +x towards the viewer, the drive unit on the rear axle, the pack
// under the floor. In millimetres; a body of our own, no maker's shape.

import type { Builder, V3 } from "./build";
import { lathe, onSkin, skin, spline } from "./skin";
import type { Skin } from "./skin";

const L = 4500;
const WD = 1850;
const YC = WD / 2;
/** The wheels: their centres along the car, their radius, and the arches' radius over them. */
const WHEELS = [800, 3650];
const RW = 340;
const ARCH = 395;

/** A curve given as (x, value) knots along the car, read at any x. */
function along(knots: [number, number][]): (x: number) => number {
  const s = spline(knots);
  const n = knots.length - 1;
  return (x) => {
    // The knots' x rise with t: find t by bisection, then read the value there.
    let [lo, hi] = [0, 1];
    for (let k = 0; k < 30; k++) {
      const m = (lo + hi) / 2;
      if (s(m)[0] < x) lo = m;
      else hi = m;
    }
    return n > 0 ? s((lo + hi) / 2)[1] : knots[0][1];
  };
}

/** The roof line (bonnet, screen, roof, rear glass, boot), the shoulder, the floor, the plan. */
// prettier-ignore
const top = along([
  [0, 880], [200, 955], [520, 1000], [900, 1120], [1500, 1370], [2100, 1440],
  [2700, 1420], [3300, 1000], [3520, 925], [4000, 860], [4400, 780], [4500, 720],
]);
const belt = along([[0, 880], [700, 935], [2000, 960], [3400, 905], [4500, 730]]); // prettier-ignore
const floor = along([[0, 340], [300, 230], [4200, 230], [4500, 330]]); // prettier-ignore
const half = along([[0, 850], [420, 925], [4080, 925], [4500, 835]]); // prettier-ignore
const ROOF = 690;

/** Where the arches lift the body's side over the wheels. */
const archAt = (x: number): number =>
  Math.max(0, ...WHEELS.map((w) => (Math.abs(x - w) < ARCH ? RW + Math.sqrt(ARCH ** 2 - (x - w) ** 2) : 0)));

/** Half a section at x, bottom middle to roof middle, as (out from the middle, height). */
function sectionAt(x: number, near = true): [number, number][] {
  const [hw, zb, zt, zs] = [half(x), floor(x), top(x), belt(x)];
  const g = Math.max(zt - zs, 0);
  const zw = near ? Math.max(zb, archAt(x)) : zb;
  const rw = hw - 60 - (hw - 60 - ROOF) * Math.min(1, g / 300);
  return [
    [0, zb],
    [hw - 270, zb],
    [hw - 250, zw],
    [hw - 25, zw + 30],
    [hw, (zw + zs) / 2],
    [hw - 12, zs],
    [hw - 70, zs + Math.min(g, 30)],
    [rw, zt - Math.min(g * 0.25, 60)],
    [rw * 0.55, zt - 3],
    [0, zt],
  ];
}

/** The sections' knots, in t: the side between the floor and the shoulder, and the glass's. */
const T = { rocker: 3 / 9, shoulder: 5 / 9, glassLo: 6 / 9, glassHi: 7 / 9, roof: 8 / 9 };

/** The ends: each closes on a flat face (a quarter of u's share), rounded into the body. */
const CAP = 0.06;
const R = 110;

/** u along the body to x, and how far the section is drawn in there (0 to 1, 1 the full). */
function station(u: number): { x: number; k: number; inset: number } {
  const end = Math.min(u, 1 - u);
  const sign = u < 0.5 ? 1 : -1;
  const x0 = u < 0.5 ? 0 : L;
  if (end < CAP / 4) return { x: x0, k: end / (CAP / 4), inset: R };
  if (end < CAP) {
    const th = ((end - CAP / 4) / (CAP * 0.75)) * (Math.PI / 2);
    return { x: x0 + sign * R * (1 - Math.cos(th)), k: 1, inset: R * (1 - Math.sin(th)) };
  }
  return { x: R + ((u - CAP) / (1 - 2 * CAP)) * (L - 2 * R), k: 1, inset: 0 };
}

/** The u at which the body's middle is at x. */
const uOf = (x: number): number => CAP + ((x - R) / (L - 2 * R)) * (1 - 2 * CAP);

/** The body: u along it, v round its section (0 the floor's middle, ½ the roof's, the near
 *  side first). */
function bodyAt(u: number, v: number): V3 {
  const { x, k, inset } = station(u);
  v -= Math.floor(v);
  const { sec, curve, hw } = sectionOf(x, v <= 0.5);
  const t = v <= 0.5 ? 2 * v : 2 * (1 - v);
  const [y, z] = curve(t);
  const zc = (sec[0][1] + sec[sec.length - 1][1]) / 2;
  const hz = (sec[sec.length - 1][1] - sec[0][1]) / 2;
  const sy = (k * Math.max(hw - inset, 1)) / hw;
  const sz = (k * Math.max(hz - inset, 1)) / hz;
  return [x, YC + (v <= 0.5 ? 1 : -1) * y * sy, zc + (z - zc) * sz];
}

/** A section and its curve, kept while the body is drawn: the outline reads the same x many
 *  times over (each section costs five curves read by bisection). */
const SECTIONS = new Map<string, { sec: [number, number][]; curve: (t: number) => [number, number]; hw: number }>();
function sectionOf(x: number, near: boolean) {
  const key = `${x}|${near}`;
  let got = SECTIONS.get(key);
  if (!got) {
    if (SECTIONS.size > 4096) SECTIONS.clear();
    const sec = sectionAt(x, near);
    got = { sec, curve: spline(sec), hw: half(x) };
    SECTIONS.set(key, got);
  }
  return got;
}

/** v on the near (+y) side at a section's t, or on the far side. */
const vAt = (t: number, near = true): number => (near ? t / 2 : 1 - t / 2);

/** A loop on the body, a rectangle in (u, v); v runs on round the section past 0. */
function rect(b: Builder, s: Skin, [u0, u1]: number[], [v0, v1]: number[]): void {
  onSkin(b, s, (q) => [u0 + (u1 - u0) * q, v0], 24);
  onSkin(b, s, (q) => [u1, v0 + (v1 - v0) * q], 16);
  onSkin(b, s, (q) => [u1 - (u1 - u0) * q, v1], 24);
  onSkin(b, s, (q) => [u0, v1 - (v1 - v0) * q], 16);
}

/** A loop on one side, from x0 to x1 along the car and from t0 to t1 round its section. */
const patch = (b: Builder, s: Skin, x: number[], t: number[], near: boolean): void =>
  rect(
    b,
    s,
    x.map(uOf),
    t.map((q) => vAt(q, near)),
  );

/** The nose's face: u from the cap's edge (k = 1) to its middle (k = 0). */
const faceU = (k: number): number => 1 - (k * CAP) / 4;

/** The nose: its two lamps high at the corners, the intake low in the middle. */
function fascia(b: Builder, s: Skin): void {
  for (const near of [true, false])
    rect(
      b,
      s,
      [faceU(0.97), faceU(0.7)],
      [0.5, 0.64].map((t) => vAt(t, near)),
    );
  rect(b, s, [faceU(0.62), faceU(0.3)], [-0.13, 0.13]);
}

/** Where the cabin's glass runs along the car: the rear glass's foot to the front screen's. */
const GLASS = [900, 3330];

/** The glass and the body's lines: side windows split by the pillar, the screens, the doors,
 *  the handles, the lamps and the bumpers' creases. */
function bodyLines(b: Builder, s: Skin): void {
  for (const near of [true, false]) {
    patch(b, s, [1520, 2440], [T.glassLo + 0.012, T.glassHi - 0.012], near);
    patch(b, s, [2520, 3260], [T.glassLo + 0.012, T.glassHi - 0.012], near);
    for (const x of [1520, 2480, 3330]) onSkin(b, s, (q) => [uOf(x), vAt(0.37 + q * 0.29, near)], 12);
    for (const x of [1990, 2950]) onSkin(b, s, (q) => [uOf(x + q * 130), vAt(0.52, near)], 4);
  }
  // The glass's upper edge, the pillars' crease, along the cabin only: front screen to rear glass.
  for (const near of [true, false])
    onSkin(b, s, (q) => [uOf(GLASS[0] + q * (GLASS[1] - GLASS[0])), vAt(T.glassHi, near)], 64);
  // The front screen's foot and top, and the rear glass's top and foot, across the roof.
  const v0 = vAt(T.glassHi);
  for (const x of [3330, 2720, 1500, 900]) onSkin(b, s, (q) => [uOf(x), v0 + q * (1 - 2 * v0)], 32);
  fascia(b, s);
  // The bumpers' creases round the nose and the tail, low.
  for (const u of [1 - CAP * 0.5, CAP * 0.5])
    for (const near of [true, false]) onSkin(b, s, (q) => [u, vAt(q * 0.42, near)], 24);
}

/** A near wheel: its tyre lathed, its rim and five twin spokes. */
function wheel(b: Builder, x: number): void {
  const yo = YC + 905;
  const w = 225;
  const at: V3 = [x, yo - w, RW];
  // prettier-ignore
  const tyre: [number, number][] = [
    [0, 225], [0, 300], [12, 332], [w / 2, RW], [w - 12, 332], [w, 300], [w, 225],
  ];
  lathe(b, at, "y", tyre, { nu: 16 });
  const c: V3 = [x, yo + 2, RW];
  b.circle(c, 232, "y", 48);
  b.circle(c, 52, "y", 20);
  for (let k = 0; k < 5; k++) {
    const a = (k * 2 * Math.PI) / 5;
    for (const d of [-0.09, 0.09]) {
      const p = (r: number, e: number): V3 => [x + r * Math.cos(a + e), yo + 2, RW + r * Math.sin(a + e)];
      b.seg(p(56, d * 1.6), p(226, d * 0.55));
    }
  }
}

/** The car's body and wheels, in the shell. */
export function carBody(b: Builder): void {
  const s = skin(b, bodyAt, {
    nu: 120,
    nv: 72,
    alongU: [T.shoulder].flatMap((t) => [vAt(t), vAt(t, false)]),
  });
  bodyLines(b, s);
  b.glass([0, 40, 230], [L, WD - 80, 1200]);
  // The far wheels stand behind the body, seen from above: only the near ones are drawn.
  for (const x of WHEELS) wheel(b, x);
  // The near mirror, on its arm by the front screen's foot.
  lathe(b, [3240, YC + 860, 1020], "y", [[0, 0], [30, 50], [170, 62], [215, 0]], { nu: 12, nv: 24 }); // prettier-ignore
}

export const CAR = { L, WD };
