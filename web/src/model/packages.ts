// The switches as they are packaged, from the chosen part: a power module mounted on its heatsink
// with its pins into the board, or one part a switch: TO-247 and TO-220 standing with their tabs
// bolted to an upright heatsink, D2PAK and the flat power packages lying on copper.

import { Builder } from "./build";
import type { V3 } from "./build";
import type { Art } from "./boardart";
import { heatsink } from "./parts";

export type PkgClass = "module" | "to247" | "to220" | "d2pak" | "smd";

/** The package a part comes in, from what it is: a module where it holds two or more switches;
 *  else by class, as such parts are usually made. */
export function pkgClassOf(d: { technology: string; v_max: number; i_nominal: number; positions: number }): PkgClass {
  if (d.positions >= 2) return "module";
  if (/gan/i.test(d.technology)) return "smd";
  if (/mosfet/i.test(d.technology) && !/sic/i.test(d.technology) && d.v_max <= 150) return "smd";
  if (d.v_max >= 600 || /igbt/i.test(d.technology)) return "to247";
  return d.i_nominal > 40 ? "d2pak" : "to220";
}

/** The words for a package, as the stage names it. */
export const PKG_WORDS: Record<PkgClass, string> = {
  module: "power module on its heatsink",
  to247: "TO-247 parts on a heatsink",
  to220: "TO-220 parts on a heatsink",
  d2pak: "D2PAK parts on copper",
  smd: "flat power packages on copper",
};

/** One kind of package: its body (width across the row, depth, height), pitch, and how it sits. */
const SHAPE: Record<Exclude<PkgClass, "module">, { w: number; d: number; h: number; pitch: number; up: boolean }> = {
  to247: { w: 16, d: 5, h: 21, pitch: 19, up: true },
  to220: { w: 10, d: 4.5, h: 15, pitch: 13, up: true },
  d2pak: { w: 10, d: 9, h: 4.5, pitch: 13, up: false },
  smd: { w: 5, d: 6, h: 1.1, pitch: 8, up: false },
};

export interface SwitchGroup {
  n: number;
  pkg: PkgClass;
  /** Switches in one module, where it is a module. */
  positions: number;
  /** A heatsink where the design has one. */
  sink: boolean;
}

/** How wide the group is along the row, in mm. */
export function groupWidth(g: SwitchGroup): number {
  if (g.pkg === "module") return Math.ceil(g.n / Math.max(2, g.positions)) * (10 + Math.max(2, g.positions) * 6) + 6;
  return g.n * SHAPE[g.pkg].pitch + 6;
}

/** A module standing on the board on its pins, its baseplate up against the heatsink's fins. */
function modules(b: Builder, at: V3, g: SwitchGroup): V3[] {
  const [x, y] = at;
  const per = Math.max(2, Math.min(g.n, g.positions));
  const count = Math.ceil(g.n / per);
  const w = 6 + per * 6;
  const [d, h] = [24, 9];
  const dies: V3[] = [];
  for (let m = 0; m < count; m++) {
    const mx = x + 3 + m * (w + 4);
    b.box([mx, y, 3], [w, d, h]);
    const k = b.lod;
    b.lod = 1;
    // The pins, from the module's two long sides down into the board.
    for (let p = 0; p < per + 3; p++) {
      const px = mx + 2 + (p * (w - 4)) / (per + 2);
      for (const py of [y + 1.5, y + d - 1.5]) b.seg([px, py, 3], [px, py, -1.6]);
    }
    b.lod = k;
    const cols = per / 2;
    for (let j = 0; j < cols; j++) {
      const cx = mx + (w * (j + 0.5)) / cols;
      dies.push([cx, y + d * 0.32, 3 + h], [cx, y + d * 0.68, 3 + h]);
    }
  }
  // One heatsink over the modules, its base on their baseplates, its fins up; none where the
  // modules are cooled from below (a cold plate, the housing).
  if (g.sink) heatsink(b, [x, y - 4, 3 + h], [count * (w + 4) + 2, d + 8, 26], Math.max(10, count * 8));
  return dies.slice(0, g.n);
}

/** One part a switch in a row: standing with its tab to an upright heatsink, or lying on copper. */
function discretes(b: Builder, at: V3, g: SwitchGroup, art: Art): V3[] {
  const s = SHAPE[g.pkg as Exclude<PkgClass, "module">];
  const [x, y] = at;
  const dies: V3[] = [];
  if (s.up && g.sink) upright(b, [x, y - 13, 0], g.n * s.pitch + 4, s.h + 10);
  for (let k = 0; k < g.n; k++) {
    const px = x + 3 + k * s.pitch;
    if (s.up) {
      b.box([px, y, 4], [s.w, s.d, s.h]);
      // Its tab's mounting hole, its moulded body's line, and its three leads into the board: the
      // part reads as a standing power package from the board's view, finely.
      b.as("fine", () => {
        b.circle([px + s.w / 2, y, 4 + s.h * 0.78], s.w * 0.12, "y", 14);
        b.seg([px, y, 4 + s.h * 0.62], [px + s.w, y, 4 + s.h * 0.62]);
        for (const l of [0.2, 0.5, 0.8]) b.seg([px + s.w * l, y + s.d * 0.5, 4], [px + s.w * l, y + s.d * 0.5, 0]);
      });
      dies.push([px + s.w / 2, y + s.d, 4 + s.h * 0.4]);
    } else {
      b.box([px, y, 0], [s.w, s.d, s.h]);
      const lod = b.lod;
      b.lod = 1;
      // The leads on one side and the drain tab on the other, soldered to their copper.
      for (let l = 0; l < 3; l++)
        b.seg([px + 1 + l * ((s.w - 2) / 2), y, 0.4], [px + 1 + l * ((s.w - 2) / 2), y - 1.5, 0]);
      b.box([px + 0.5, y + s.d, 0], [s.w - 1, 1.2, 0.4], false);
      b.lod = lod;
      art.pours.push({ x: px - 1.5, y: y - 3, w: s.w + 3, d: s.d + 5 });
      dies.push([px + s.w / 2, y + s.d / 2, s.h]);
    }
  }
  // Flat parts with a heatsink: one clamped over the row, on a pad.
  if (!s.up && g.sink) heatsink(b, [x, y - 1, s.h + 0.6], [g.n * s.pitch + 4, s.d + 2, 14], Math.max(6, g.n * 2));
  return dies;
}

/** An upright heatsink behind a row of parts: its base plate to their tabs, its fins going back. */
function upright(b: Builder, at: V3, w: number, h: number): void {
  const [x, y, z] = at;
  b.box([x, y + 10, z], [w, 3, h]);
  const lod = b.lod;
  const fins = Math.max(6, Math.round(w / 4));
  for (let k = 0; k < fins; k++)
    b.as(k % 3 === 0 ? b.tier : "fine", () => {
      b.lod = k % 3 === 0 ? lod : 1;
      b.box([x + (k + 0.3) * (w / fins), y, z], [(w / fins) * 0.35, 10, h], k % 3 === 0);
    });
  b.lod = lod;
}

/** The switches of a stage, packaged as the part is, from `at` along the row. Returns each
 *  switch's die (or its package's centre), in the drawing's order Q1, Q2, ... */
export function switchGroup(b: Builder, at: V3, g: SwitchGroup, art: Art): V3[] {
  if (g.n <= 0) return [];
  return g.pkg === "module" ? modules(b, at, g) : discretes(b, at, g, art);
}
