// A board's own shape, as each product's board is really made: its outline (a rectangle, a round
// board, or a ring round a shaft), the areas its parts are laid out in, and how the product holds
// it. Each product says its board in these terms (forms.ts); the layout (layout.ts) fills the areas
// from the design, and nothing is placed outside the outline.

import type { Facing, V3 } from "./build";

/** A board's outline in its own frame: a rectangle from (0, 0), or a round board (with a hole
 *  where it is a ring round a shaft) centred at (r, r). */
export type Outline = { kind: "rect"; w: number; d: number } | { kind: "round"; r: number; hole: number };

/** An area of the board: a rectangle, or a sector of a ring about the board's centre (degrees,
 *  counter-clockwise from the board's +x). */
export type Zone =
  | { kind: "box"; x: number; y: number; w: number; d: number }
  | { kind: "arc"; r0: number; r1: number; a0: number; a1: number };

/** How a stage's capacitors are made on this board: cans, a bank of chip capacitors, or a film block. */
export type CapStyle = { kind: "can"; r: number; h: number } | { kind: "mlcc" } | { kind: "film"; h: number };

/** The roles laid out on a board: the input, its filter, each stage of the path, the supplies, the
 *  controller, and the output. */
export type Role =
  | "input"
  | "filter"
  | "front_end"
  | "solar"
  | "charger"
  | "boost"
  | "link"
  | "inverter"
  | "aux"
  | "control"
  | "sense"
  | "out";

/** One board of a product's set: its outline, where its frame's corner sits in the set's frame,
 *  the roles laid on it, and whether it is a printed board or a metal plate (a cold plate). */
export interface Panel {
  outline: Outline;
  at: V3;
  roles: Role[];
  plate?: "pcb" | "metal";
  /** The board whose top is drawn as its picture (copper, silkscreen): one per product. */
  art?: boolean;
}

export interface BoardForm {
  panels: Panel[];
  /** Each role's area, in its panel's frame; several for a role drawn once per channel. */
  zones: Partial<Record<Role, Zone | Zone[]>>;
  caps: CapStyle;
  /** The set's frame's origin in the product, and which way its tops face. */
  at: V3;
  facing: Facing;
  /** The box the boards are held in (the product's housing, tray or enclosure), in the product. */
  enclosure: { at: V3; size: V3 };
  /** Where the boards lift out to, at the board's level. */
  lift: V3;
  /** The input and the output soldered as wires to pads, not screwed into terminals. */
  wires: boolean;
  /** Mounting holes of the picture's board, in its frame. */
  holes: [number, number][];
  /** Where the switches' heat goes: a heatsink on the board, or the housing through a pad. */
  cooled?: "board" | "housing";
  /** How much larger than their own size parts may be drawn (a cabinet's plates read from afar). */
  parts?: number;
  /** The rotor's sensor on the board: an encoder's chip at the shaft, or three Hall sensors. */
  sensor?: "encoder" | "hall";
}

/** The board's frame's size: its picture is this big. */
export function frameOf(o: Outline): [number, number] {
  return o.kind === "rect" ? [o.w, o.d] : [2 * o.r, 2 * o.r];
}

/** Whether (x, y) of the board's frame is on the board, with `pad` mm to spare. */
export function onBoard(o: Outline, x: number, y: number, pad = 0): boolean {
  if (o.kind === "rect") return x >= pad && y >= pad && x <= o.w - pad && y <= o.d - pad;
  const r = Math.hypot(x - o.r, y - o.r);
  return r <= o.r - pad && (o.hole <= 0 || r >= o.hole + pad);
}

/** A point of a zone: (u, v) in [0, 1] across it (along its width or its arc, and its depth or
 *  its radius), in the board's frame. */
export function zonePoint(o: Outline, z: Zone, u: number, v: number): [number, number] {
  if (z.kind === "box") return [z.x + u * z.w, z.y + v * z.d];
  const c = o.kind === "round" ? o.r : 0;
  const a = ((z.a0 + u * (z.a1 - z.a0)) * Math.PI) / 180;
  const r = z.r0 + v * (z.r1 - z.r0);
  return [c + r * Math.cos(a), c + r * Math.sin(a)];
}

/** A zone's centre in the board's frame. */
export const zoneCentre = (o: Outline, z: Zone): [number, number] => zonePoint(o, z, 0.5, 0.5);

/** The zone's corners and edge points: every one must be on the board. */
export function zoneEdge(o: Outline, z: Zone): [number, number][] {
  const out: [number, number][] = [];
  for (let k = 0; k <= 8; k++) for (const v of [0, 1]) out.push(zonePoint(o, z, k / 8, v), zonePoint(o, z, v, k / 8));
  return out;
}
