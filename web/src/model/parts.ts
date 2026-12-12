// The parts a power board is built with, each drawn as the part looks: an electrolytic can with
// its sleeve and vent cross, a finned heatsink, a power module with its pins, a gate driver with
// its leads, magnetics with their windings. The finest lines are drawn only when looked at closely.

import { Builder, onCircle } from "./build";
import type { V3 } from "./build";

/** An electrolytic can standing on the board: sleeve, top ring, vent cross, polarity stripe. */
export function electrolytic(b: Builder, at: V3, r: number, h: number): void {
  const [x, y, z] = at;
  b.cyl([x, y, z + 0.6], r, h);
  const g = b.lod;
  b.lod = 1;
  b.circle([x, y, z + h - 1.2], r, "z");
  b.circle([x, y, z + h + 0.6], r * 0.82, "z");
  // The vent cross pressed in its top, and the stripe that marks the minus lead.
  b.seg([x - r * 0.55, y, z + h + 0.6], [x + r * 0.55, y, z + h + 0.6]);
  b.seg([x, y - r * 0.55, z + h + 0.6], [x, y + r * 0.55, z + h + 0.6]);
  for (const t of [0.15, 0.3])
    b.seg(onCircle([x, y, z + 1.5], r, t * Math.PI, "z"), onCircle([x, y, z + h - 2], r, t * Math.PI, "z"));
  b.lod = g;
}

/** A finned heatsink standing on the board: its base and `fins` fins across it. */
export function heatsink(b: Builder, at: V3, size: V3, fins: number): void {
  const [x, y, z] = at;
  const [w, d, h] = size;
  b.box([x, y, z], [w, d, 3]);
  const g = b.lod;
  const pitch = w / fins;
  // Every fin drawn; one in three at the part's own weight (and solid), the rest fine between them.
  for (let k = 0; k < fins; k++)
    b.as(k % 3 === 0 ? b.tier : "fine", () => {
      b.lod = k % 3 === 0 ? g : 1;
      b.box([x + k * pitch + pitch * 0.3, y, z + 3], [pitch * 0.4, d, h - 3], k % 3 === 0);
    });
  b.lod = g;
}

/** A power module lying on the board: body, mounting ears, two rows of pins, and the dies under
 *  its lid where the switches are. Returns each die's centre, for the drawing to take them from. */
export function powerModule(b: Builder, at: V3, size: V3, dies: number): V3[] {
  const [x, y, z] = at;
  const [w, d, h] = size;
  b.box([x, y, z], [w, d, h]);
  for (const ex of [x - 5, x + w]) b.box([ex, y + d * 0.3, z], [5, d * 0.4, h * 0.45]);
  const g = b.lod;
  b.lod = 1;
  for (const ex of [x - 2.5, x + w + 2.5]) b.circle([ex, y + d / 2, z + h * 0.45], 1.4, "z");
  const pins = Math.max(6, dies + 4);
  for (let k = 0; k < pins; k++) {
    const px = x + 3 + (k * (w - 6)) / (pins - 1);
    for (const py of [y - 1.2, y + d + 1.2]) b.seg([px, py, z], [px, py, z + h * 0.6]);
  }
  // The lid's outline and the label's frame.
  b.poly(
    [
      [x + 2, y + 2, z + h],
      [x + w - 2, y + 2, z + h],
      [x + w - 2, y + d - 2, z + h],
      [x + 2, y + d - 2, z + h],
    ],
    true,
  );
  const cols = Math.ceil(dies / 2);
  const centres: V3[] = [];
  for (let k = 0; k < dies; k++) {
    const cx = x + (w * (0.5 + (k % cols))) / cols;
    const cy = y + d * (k < cols ? 0.32 : 0.68);
    centres.push([cx, cy, z + h]);
    b.poly(
      [
        [cx - 3, cy - 2.2, z + h],
        [cx + 3, cy - 2.2, z + h],
        [cx + 3, cy + 2.2, z + h],
        [cx - 3, cy + 2.2, z + h],
      ],
      true,
    );
  }
  b.lod = g;
  // In the drawing's order: each leg's high side, then its low side (Q1, Q2, ...).
  return Array.from({ length: cols }, (_, j) => [centres[j], centres[cols + j]])
    .flat()
    .filter((c) => !!c);
}

/** A small outline IC (a gate driver): body, its leads bent down on two sides, pin one marked. */
export function soic(b: Builder, at: V3, pins: number): void {
  const [x, y, z] = at;
  const w = pins * 0.65 + 1;
  b.box([x, y, z], [w, 4, 1.6]);
  const g = b.lod;
  b.lod = 1;
  for (let k = 0; k < pins / 2; k++) {
    const px = x + 1 + (k * (w - 2)) / (pins / 2 - 1);
    for (const [y0, y1] of [
      [y, y - 1.1],
      [y + 4, y + 5.1],
    ])
      b.poly([
        [px, y0, z + 0.8],
        [px, y1, z + 0.8],
        [px, y1, z],
      ]);
  }
  b.circle([x + 0.9, y + 0.9, z + 1.6], 0.35, "z", 8);
  b.lod = g;
}

/** A quad flat pack (the controller): body and leads on four sides. */
export function qfp(b: Builder, at: V3, size: number, perSide: number): void {
  const [x, y, z] = at;
  b.box([x, y, z], [size, size, 1.4]);
  const g = b.lod;
  b.lod = 1;
  const step = (size - 2) / (perSide - 1);
  for (let k = 0; k < perSide; k++) {
    const p = 1 + k * step;
    b.seg([x + p, y, z + 0.5], [x + p, y - 1.2, z]);
    b.seg([x + p, y + size, z + 0.5], [x + p, y + size + 1.2, z]);
    b.seg([x, y + p, z + 0.5], [x - 1.2, y + p, z]);
    b.seg([x + size, y + p, z + 0.5], [x + size + 1.2, y + p, z]);
  }
  b.circle([x + 1.5, y + 1.5, z + 1.4], 0.5, "z", 10);
  b.lod = g;
}

/** A transformer on an E core: the core's two halves at its ends, the bobbin between, and the
 *  winding laid round the bobbin, seen on its outside. */
export function transformer(b: Builder, at: V3, size: V3): void {
  const [x, y, z] = at;
  const [w, d, h] = size;
  b.box([x, y, z], [w * 0.16, d, h]);
  b.box([x + w * 0.84, y, z], [w * 0.16, d, h]);
  b.box([x + w * 0.16, y + d * 0.2, z + h * 0.2], [w * 0.68, d * 0.6, h * 0.6], false);
  const g = b.lod;
  b.lod = 0;
  b.helix([x + w * 0.18, y + d / 2, z + h / 2], Math.min(d, h) * 0.42, w * 0.64, 10, "x");
  b.lod = 1;
  b.helix([x + w * 0.2, y + d / 2, z + h / 2], Math.min(d, h) * 0.4, w * 0.6, 18, "x");
  b.lod = g;
}

/** A toroidal choke: its core, and its winding round it. */
export function toroid(b: Builder, at: V3, r: number, h: number): void {
  const [x, y, z] = at;
  b.cyl([x, y, z], r, h);
  const g = b.lod;
  b.lod = 1;
  b.circle([x, y, z + h], r * 0.45, "z", 24);
  for (let k = 0; k < 18; k++) {
    const t = (k / 18) * Math.PI * 2;
    b.poly([
      onCircle([x, y, z], r * 0.45, t, "z"),
      onCircle([x, y, z + h], r * 0.45, t, "z"),
      onCircle([x, y, z + h], r, t, "z"),
      onCircle([x, y, z], r, t, "z"),
    ]);
  }
  b.lod = g;
}

/** A screw terminal block of `n` ways: body, screw heads with their slots, wire entries. */
export function terminal(b: Builder, at: V3, n: number): void {
  const [x, y, z] = at;
  const pitch = 5;
  b.box([x, y, z], [n * pitch, 8, 9]);
  const g = b.lod;
  b.lod = 1;
  for (let k = 0; k < n; k++) {
    const cx = x + pitch * (k + 0.5);
    b.circle([cx, y + 3, z + 9], 1.6, "z", 14);
    b.seg([cx - 1.2, y + 3, z + 9], [cx + 1.2, y + 3, z + 9]);
    b.poly(
      [
        [cx - 1.4, y + 8, z + 2],
        [cx + 1.4, y + 8, z + 2],
        [cx + 1.4, y + 8, z + 5],
        [cx - 1.4, y + 8, z + 5],
      ],
      true,
    );
  }
  b.lod = g;
}

/** A pin header of `n` pins: its base and the pins standing out of it. */
export function header(b: Builder, at: V3, n: number): void {
  const [x, y, z] = at;
  b.box([x, y, z], [n * 2.54, 2.54, 2.5]);
  const g = b.lod;
  b.lod = 1;
  for (let k = 0; k < n; k++) b.seg([x + 1.27 + k * 2.54, y + 1.27, z + 2.5], [x + 1.27 + k * 2.54, y + 1.27, z + 8.5]);
  b.lod = g;
}

/** A chip part (resistor, capacitor) lying on the board, with its two end caps. */
export function chip(b: Builder, at: V3, w: number, d: number): void {
  const [x, y, z] = at;
  b.box([x, y, z], [w, d, d * 0.6], false);
  b.seg([x + w * 0.22, y, z + d * 0.6], [x + w * 0.22, y + d, z + d * 0.6]);
  b.seg([x + w * 0.78, y, z + d * 0.6], [x + w * 0.78, y + d, z + d * 0.6]);
}
