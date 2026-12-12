// The boards of the energy products, each drawn from its brief: the home battery's hybrid
// inverter with its main board on the finned back and its satellite boards round it; the solar
// inverter's two boards side by side over a connection board; the power station's inverter board
// on its plate over the pack, its solar and control board stacked above it.

import type { V3 } from "./build";
import type { BoardForm, Panel } from "./boardform";
import { box, cornerHoles } from "./forms";

const rect = (w: number, d: number) => ({ kind: "rect" as const, w, d });

/** A wall box's boards, standing on its back plate facing out, the box at `at` of `size`. */
function wallForm(
  at: V3,
  size: V3,
  panels: Panel[],
  zones: BoardForm["zones"],
  art: [number, number],
  facing: "+y" | "+x" = "+y",
): BoardForm {
  // The boards' frame from the box's low corner on its run, a little off its back plate: along
  // the wall to the left on a front wall (+y), to the right on a side wall (+x).
  const side = facing === "+x";
  return {
    panels,
    zones,
    caps: { kind: "can", r: 17, h: 45 },
    at: side ? [at[0] + 52, at[1] + 20, at[2] + 20] : [at[0] + size[0] - 20, at[1] + 52, at[2] + 20],
    facing,
    enclosure: { at, size },
    lift: side ? [700, 0, 200] : [0, 700, 200],
    wires: false,
    holes: cornerHoles(...art),
  };
}

/** The home battery's hybrid inverter: the main board with the battery's and the array's stages
 *  and the bridge, the link's cans on their own board above, the relays and the grid's terminals
 *  on the connection board beside it, the controller's board in front. */
export function homeBatteryForm(at: V3, size: V3): BoardForm {
  const panels: Panel[] = [
    { outline: rect(440, 300), at: [20, 40, 0], roles: ["input", "boost", "solar", "charger", "inverter"], art: true },
    { outline: rect(160, 110), at: [60, 380, 0], roles: ["link"] },
    { outline: rect(100, 170), at: [470, 40, 0], roles: ["out", "filter", "front_end"] },
    { outline: rect(180, 120), at: [150, 110, 46], roles: ["control", "aux"] },
  ];
  const zones: BoardForm["zones"] = {
    boost: box(8, 8, 200, 84),
    solar: box(216, 8, 140, 84),
    input: box(364, 8, 70, 84),
    inverter: box(8, 208, 270, 86),
    charger: box(286, 208, 148, 86),
    link: box(4, 4, 152, 102),
    out: box(4, 4, 92, 70),
    filter: box(4, 80, 92, 86),
    front_end: box(4, 80, 92, 86),
    control: box(4, 4, 100, 112),
    aux: box(108, 4, 68, 112),
  };
  return wallForm(at, size, panels, zones, [440, 300]);
}

/** The solar inverter: the array's stages on the DC board, the link and the bridge on the AC
 *  board beside it, the inlets, the filter and the grid's terminals on the connection board under
 *  both, the control card in front of the AC board. */
export function stringInverterForm(at: V3, size: V3, facing: "+y" | "+x" = "+y"): BoardForm {
  const panels: Panel[] = [
    { outline: rect(560, 110), at: [30, 20, 0], roles: ["input", "filter", "out", "front_end"] },
    { outline: rect(260, 380), at: [30, 150, 0], roles: ["solar", "boost", "charger"] },
    { outline: rect(270, 380), at: [310, 150, 0], roles: ["link", "inverter"], art: true },
    { outline: rect(150, 100), at: [340, 300, 48], roles: ["control", "aux"] },
  ];
  const zones: BoardForm["zones"] = {
    input: box(6, 8, 150, 94),
    filter: box(166, 8, 200, 94),
    front_end: box(166, 8, 200, 94),
    out: box(376, 8, 176, 94),
    solar: box(6, 6, 248, 120),
    boost: box(6, 132, 248, 120),
    charger: box(6, 258, 248, 116),
    inverter: box(6, 6, 258, 130),
    link: box(6, 250, 258, 124),
    control: box(4, 4, 80, 92),
    aux: box(88, 4, 58, 92),
  };
  return wallForm(at, size, panels, zones, [270, 380], facing);
}

/** The power station's boards in its case, their frame's corner at `at`: the inverter board on
 *  its standoffs over the pack, the solar and control board stacked above it. */
export function powerStationForm(at: V3): BoardForm {
  return {
    panels: [
      {
        outline: rect(280, 160),
        at: [0, 0, 0],
        roles: ["input", "boost", "inverter", "link", "filter", "out", "front_end"],
        art: true,
      },
      { outline: rect(150, 90), at: [110, 40, 44], roles: ["solar", "charger", "control", "aux"] },
    ],
    zones: {
      input: box(4, 4, 40, 56),
      boost: box(48, 4, 110, 62),
      inverter: box(162, 4, 114, 62),
      link: box(48, 72, 110, 84),
      filter: box(162, 72, 58, 84),
      front_end: box(162, 72, 58, 84),
      out: box(226, 72, 50, 84),
      solar: box(4, 4, 70, 40),
      charger: box(78, 4, 68, 40),
      control: box(4, 48, 70, 38),
      aux: box(78, 48, 68, 38),
    },
    caps: { kind: "can", r: 9, h: 30 },
    at,
    facing: "up",
    enclosure: { at: [0, 0, 0], size: [320, 210, 240] },
    lift: [0, 0, 260],
    wires: false,
    holes: cornerHoles(280, 160),
  };
}

/** The site unit's power cabinet at x `px`: its plates standing towards the front doors, their
 *  fins back in the air tunnel. The left bay holds the battery's stage over the inverter; the
 *  right bay the control rack, the chargers' stages and the switchgear (the unit's brief). */
export function siteUnitForm(px: number): BoardForm {
  return {
    panels: [
      { outline: rect(660, 500), at: [740, 950, 0], roles: ["link", "inverter", "out"], art: true },
      { outline: rect(660, 450), at: [740, 1500, 0], roles: ["boost", "solar"] },
      { outline: rect(620, 560), at: [40, 900, 0], roles: ["charger"] },
      { outline: rect(620, 300), at: [40, 1700, 0], roles: ["control", "aux"] },
      { outline: rect(620, 450), at: [40, 350, 0], roles: ["input", "filter", "front_end"] },
    ],
    zones: {
      inverter: box(10, 10, 640, 260),
      link: box(10, 280, 420, 210),
      out: box(440, 280, 210, 210),
      boost: box(10, 10, 640, 250),
      solar: box(10, 270, 640, 170),
      charger: box(10, 10, 600, 540),
      control: box(10, 10, 380, 280),
      aux: box(400, 10, 210, 280),
      input: box(10, 10, 290, 430),
      filter: box(310, 10, 300, 210),
      front_end: box(310, 230, 300, 210),
    },
    caps: { kind: "can", r: 12, h: 40 },
    at: [px + 1460, 600, 0],
    facing: "+y",
    enclosure: { at: [px, 0, 0], size: [1500, 1000, 2200] },
    lift: [0, 1400, 300],
    wires: false,
    holes: cornerHoles(660, 500, 12),
    parts: 3,
  };
}
