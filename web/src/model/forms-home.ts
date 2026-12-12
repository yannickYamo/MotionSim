// The boards of the home's products, each drawn from its brief: the washing machine's board in its
// tray low at the back, beside the drum's motor; the vacuum's disc behind its motor, in the
// exhaust's air; the outdoor unit's board in its electrical box over the compressor, its switches
// in one row on the fin block that reaches into the fan's air.

import type { V3 } from "./build";
import type { BoardForm } from "./boardform";
import { arc, box, centredOn, cornerHoles, ringHoles } from "./forms";

/** The washer's board, 140 by 110, lying in its tray at `at` (the board's near corner). */
export function washerForm(at: V3): BoardForm {
  return {
    panels: [{ outline: { kind: "rect", w: 140, d: 110 }, at: [0, 0, 0], roles: [], art: true }],
    zones: {
      input: box(3, 4, 16, 34),
      filter: box(3, 42, 30, 64),
      front_end: box(36, 4, 32, 32),
      link: box(36, 40, 32, 67),
      inverter: box(71, 4, 52, 48),
      out: box(125, 6, 13, 46),
      aux: box(71, 58, 24, 48),
      control: box(98, 58, 39, 48),
    },
    caps: { kind: "can", r: 15, h: 45 },
    at,
    facing: "up",
    enclosure: { at: [at[0] - 6, at[1] - 6, at[2] - 8], size: [152, 122, 70] },
    lift: [420, 0, 260],
    wires: false,
    holes: cornerHoles(140, 110),
  };
}

/** The vacuum's disc, 52 across, coaxial behind its motor at `c`, facing the handle's end. */
export function vacuumForm(c: V3): BoardForm {
  const R = 26;
  const facing = "+y";
  return {
    panels: [{ outline: { kind: "round", r: R, hole: 0 }, at: [0, 0, 0], roles: [], art: true }],
    zones: {
      inverter: arc(9.5, R - 1.5, -95, 108),
      aux: arc(9.5, R - 1.5, 112, 134),
      link: arc(9.5, R - 1.5, 138, 186),
      front_end: arc(9.5, R - 1.5, 138, 186),
      input: arc(13, R - 1.5, 190, 224),
      filter: arc(13, R - 1.5, 190, 224),
      out: arc(13, R - 1.5, 228, 262),
      control: box(R - 6.5, R - 6.5, 13, 13),
    },
    caps: { kind: "can", r: 5, h: 18 },
    at: centredOn(c, [R, R], facing),
    facing,
    enclosure: { at: [c[0] - 50, c[1] - 101, c[2] - 50], size: [100, 130, 100] },
    lift: [0, 160, 90],
    wires: true,
    holes: ringHoles(
      R,
      R - 3,
      [0, 120, 240].map((a) => a + 135),
    ),
    cooled: "housing",
  };
}

/** The outdoor unit's board, 200 by 200, in its electrical box at `at`: its switches in a row
 *  along the edge on the fin block, the link's cans behind them, the mains' end in the far corner. */
export function compressorForm(at: V3): BoardForm {
  return {
    panels: [{ outline: { kind: "rect", w: 200, d: 200 }, at: [0, 0, 0], roles: [], art: true }],
    zones: {
      front_end: box(4, 6, 44, 70),
      // The module on its heatsink, set in from the board's edge over the sink's base.
      inverter: box(12, 80, 46, 112),
      link: box(54, 8, 46, 140),
      aux: box(106, 8, 40, 66),
      control: box(150, 8, 46, 66),
      filter: box(106, 100, 46, 92),
      input: box(156, 150, 40, 44),
      out: box(156, 96, 40, 44),
    },
    caps: { kind: "can", r: 16, h: 45 },
    at,
    facing: "up",
    enclosure: { at: [at[0] - 20, at[1] - 30, at[2] - 12], size: [240, 290, 110] },
    lift: [380, 0, 260],
    wires: false,
    holes: cornerHoles(200, 200),
    cooled: "housing",
    // Such boards carry mains-sized parts (the filter's choke and film, the relay, the fuse):
    // drawn up to twice the library's size where the zone has room.
    parts: 2,
  };
}
