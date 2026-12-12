// The shapes boards share: a round or ring board's sectors set by angle, and the plain board of a
// product with no board of its own (its parts in a row, the power along the front and the
// controller behind). Each product's own board is drawn in its own file, from its brief.

import type { Facing, V3 } from "./build";
import type { BoardForm, Role, Zone } from "./boardform";

/** A sector of a ring board: from radius r0 to r1, from angle a0 to a1 (degrees). */
export const arc = (r0: number, r1: number, a0: number, a1: number): Zone => ({ kind: "arc", r0, r1, a0, a1 });

/** A rectangle of a board. */
export const box = (x: number, y: number, w: number, d: number): Zone => ({ kind: "box", x, y, w, d });

/** Holes round a ring board at radius `r`, at these angles (degrees). */
export const ringHoles = (R: number, r: number, angles: number[]): [number, number][] =>
  angles.map((a) => [R + r * Math.cos((a * Math.PI) / 180), R + r * Math.sin((a * Math.PI) / 180)]);

/** The four corner holes of a rectangle. */
export const cornerHoles = (w: number, d: number, m = 5): [number, number][] => [
  [m, m],
  [w - m, m],
  [w - m, d - m],
  [m, d - m],
];

/** Where a board's frame's corner goes so that its centre `c` (its own frame) lands on `p` in
 *  the product, as it faces. */
export function centredOn(p: V3, c: [number, number], facing: Facing): V3 {
  const [u, v] = c;
  if (facing === "up") return [p[0] - u, p[1] - v, p[2]];
  if (facing === "turned") return [p[0] + u, p[1] + v, p[2]];
  if (facing === "+x") return [p[0], p[1] - u, p[2] - v];
  if (facing === "-x") return [p[0], p[1] + u, p[2] - v];
  if (facing === "+y") return [p[0] + u, p[1], p[2] - v];
  return [p[0] - u, p[1], p[2] - v];
}

const ROW: Role[] = ["input", "filter", "front_end", "solar", "charger", "boost", "link", "inverter", "out"];

/** A plain board, flat at `at`: the power's roles along the front, the supplies and the
 *  controller behind. For a product with no board of its own. */
export function rowForm(at: V3, w: number, d: number, lift: V3): BoardForm {
  const share: Partial<Record<Role, number>> = {
    input: 1,
    filter: 1,
    front_end: 2,
    solar: 2,
    charger: 2,
    boost: 2,
    link: 2,
    inverter: 3,
    out: 1,
  };
  const total = ROW.reduce((t, r) => t + (share[r] ?? 1), 0);
  const zones: Partial<Record<Role, Zone>> = {};
  let x = 4;
  for (const r of ROW) {
    const zw = ((w - 8) * (share[r] ?? 1)) / total;
    zones[r] = box(x, 4, zw - 2, d * 0.55);
    x += zw;
  }
  zones.aux = box(4, d * 0.62, w / 2 - 6, d * 0.34);
  zones.control = box(w / 2 + 2, d * 0.62, w / 2 - 6, d * 0.34);
  return {
    panels: [{ outline: { kind: "rect", w, d }, at: [0, 0, 0], roles: [...ROW, "aux", "control"], art: true }],
    zones,
    caps: { kind: "can", r: 6, h: 22 },
    at,
    facing: "up",
    enclosure: { at: [at[0] - 10, at[1] - 10, at[2] - 10], size: [w + 20, d + 20, 80] },
    lift,
    wires: false,
    holes: cornerHoles(w, d),
  };
}
