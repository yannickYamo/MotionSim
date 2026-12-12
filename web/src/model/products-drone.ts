// The quadcopter, drawn as one: a smooth rounded body lofted along its heading (towards the
// viewer, between two arms), its battery on its back, a camera gimbal under its nose, four
// tapered arms out to round motor pads, two-blade propellers over the motors and a pair of
// landing skids. Only what faces the eye is drawn (skin.ts). In millimetres; the stack sits in
// the body's middle, its four channels towards the four arms.

import type { Builder, V3 } from "./build";
import { lathe, skin, spline } from "./skin";
import type { Surf } from "./skin";

/** The motors' places: four arms along the frame's axes, seen as an X from the view. */
export const DRONE_TIPS: V3[] = [
  [230, 0, 30],
  [-230, 0, 30],
  [0, 230, 30],
  [0, -230, 30],
];

/** The heading, between the +x and +y arms, and across it. */
const FWD: V3 = [Math.SQRT1_2, Math.SQRT1_2, 0];
const SIDE: V3 = [-Math.SQRT1_2, Math.SQRT1_2, 0];

/** A rounded box's section (superellipse), at angle v round it. */
const round = (v: number, n = 3): [number, number] => {
  const t = v * Math.PI * 2;
  const p = (c: number) => Math.sign(c) * Math.abs(c) ** (2 / n);
  return [p(Math.cos(t)), p(Math.sin(t))];
};

/** A shell along the heading: centred at `c`, `a` long each way and `w` wide, its plan a rounded
 *  square (a superellipse), rising `up` over its seam and falling `down` under it. */
function pod(c: V3, a: number, w: number, up: number, down: number): Surf {
  return (u, v) => {
    const s = 2 * u - 1;
    const k = Math.max(0, 1 - Math.abs(s) ** 4) ** (1 / 4);
    const [y, z] = round(v, 2.4);
    const x = s * a;
    return [
      c[0] + x * FWD[0] + y * w * k * SIDE[0],
      c[1] + x * FWD[1] + y * w * k * SIDE[1],
      c[2] + z * ((up + down) / 2 + ((up - down) / 2) * z) * Math.sqrt(k),
    ];
  };
}

/** Inside the centre plate's plan, where it hides an arm's root. */
const inPlate = ([x, y]: V3): boolean =>
  Math.abs((x + y) * Math.SQRT1_2) ** 4 / PLATE.a ** 4 + Math.abs((y - x) * Math.SQRT1_2) ** 4 / PLATE.w ** 4 < 0.92;

/** The centre plate: half its length along the heading, half its width, its seam's height. */
const PLATE = { a: 112, w: 96, seam: 20 };

/** An arm from the body out to a motor pad, its section shrinking towards the tip. */
function arm(b: Builder, tip: V3): void {
  const len = Math.hypot(tip[0], tip[1]);
  const [dx, dy] = [tip[0] / len, tip[1] / len];
  const P: Surf = (u, v) => {
    const r = 60 + u * (len - 80);
    const [y, z] = round(v, 2.6);
    // Filleted into the plate at its root, slim along its run, swelling again into the motor's pad.
    const fillet = u < 0.3 ? 1 : Math.max(0, 1 - (u - 0.3) / 0.14) ** 2;
    const w = 15 - 7 * u + 10 * u ** 6 + 12 * fillet;
    return [dx * r - dy * y * w, dy * r + dx * y * w, PLATE.seam + z * (8 - 2 * u + 4 * fillet)];
  };
  const keep = (p: V3) => !inPlate(p);
  skin(b, P, { nu: 12, nv: 24, keep });
  const pad: [number, number][] = [[0, 0], [0, 26], [4, 28], [14, 28], [18, 22], [18, 0]]; // prettier-ignore
  lathe(b, [tip[0], tip[1], 12], "z", pad, { nu: 12, nv: 40 });
}

/** A propeller's blade, from the hub out to its tip, as its plan: wide near a third out, its
 *  tip rounded, laid flat over the motor and turned by `a`. */
function blade(b: Builder, c: V3, a: number): void {
  const half = spline([[14, 0], [30, 9], [55, 13], [95, 9], [118, 5], [124, 0]]); // prettier-ignore
  const pts: V3[] = [];
  const put = (r: number, w: number, side: number) =>
    pts.push([c[0] + r * Math.cos(a) - side * w * Math.sin(a), c[1] + r * Math.sin(a) + side * w * Math.cos(a), c[2]]);
  for (let k = 0; k <= 16; k++) put(...half(k / 16), 1);
  for (let k = 16; k >= 0; k--) put(half(k / 16)[0], half(k / 16)[1] * 0.55, -1);
  b.poly(pts, true);
}

/** The drone: its centre plate (top and bottom shells, their seam), the battery on its back, the
 *  four arms and their propellers, in the shell; the battery in the source's group. */
export function droneBody(b: Builder): void {
  b.in("shell", 0);
  skin(b, pod([0, 0, PLATE.seam], PLATE.a, PLATE.w, 22, 19), { nu: 96, nv: 64, alongU: [0, 0.5] });
  for (const tip of DRONE_TIPS) {
    arm(b, tip);
    const turn = 0.6;
    for (const k of [0, Math.PI]) blade(b, [tip[0], tip[1], 72], turn + k);
    b.circle([tip[0], tip[1], 72], 9, "z", 16);
  }
  b.in("source", 0);
  skin(b, pod([-FWD[0] * 24, -FWD[1] * 24, 44], 70, 42, 9, 2), { nu: 24, nv: 32 });
}
