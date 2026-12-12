// The path through the page, in the order an engineer designs a product: what it is for, what it
// must do, the design built block by block in their set order (the power budget, the switch,
// the motor, the supply, the controller, the control), and the answer. The parts, the motor, the
// point and supply and the load keep their own panels, each a block's full set-up.

import type { Tab } from "./state";

/** The panels. The rail walks four stations; the four set-ups sit under the design's. */
export const STEPS = [
  { name: "Application", icon: "category", about: "What the product is" },
  { name: "What it must do", icon: "ruler-measure", about: "Its requirements and load" },
  { name: "The design", icon: "list-details", about: "Block by block" },
  { name: "Parts", icon: "cpu", about: "The power switch's full set-up" },
  { name: "Motor", icon: "engine", about: "The motor's full set-up" },
  { name: "Point and supply", icon: "bolt", about: "The supply's full set-up" },
  { name: "Load", icon: "weight", about: "The load's full set-up" },
  { name: "The answer", icon: "chart-bar", about: "Does it suit, and why" },
] as const;

export const APPLICATION = 0;
export const REQUIREMENTS = 1;
export const DESIGN = 2;
export const DEVICE = 3;
export const MOTOR = 4;
export const SUPPLY = 5;
export const LOAD = 6;
export const RESULTS = 7;

/** The panels a block's "Its full set-up" opens: each leads back to the design. */
export const SETUPS: readonly number[] = [DEVICE, MOTOR, SUPPLY, LOAD];

/** The rail's four stations over the eight panels: the design holds its blocks' set-ups. */
export const STATIONS = [
  { name: "Application", icon: "category", about: "What the product is", panels: [APPLICATION] },
  { name: "What it must do", icon: "ruler-measure", about: "Its requirements", panels: [REQUIREMENTS] },
  { name: "The design", icon: "list-details", about: "Block by block", panels: [DESIGN, DEVICE, MOTOR, SUPPLY, LOAD] },
  { name: "The answer", icon: "chart-bar", about: "Does it suit, and why", panels: [RESULTS] },
] as const;

/** The station a panel is shown under. */
export const stationOf = (step: number): number =>
  STATIONS.findIndex((s) => (s.panels as readonly number[]).includes(step));

/** The duty's three panels, as their switch names them on each of them. */
export const DUTY: [number, string][] = [
  [MOTOR, "Motor"],
  [SUPPLY, "Point and supply"],
  [LOAD, "Load"],
];

/** The press on from each panel, naming where it leads. */
export const NEXT_WORDS: Record<number, string> = {
  [APPLICATION]: "Next: what it must do",
  [REQUIREMENTS]: "Keep these and design it",
  [DESIGN]: "See the answer",
  [DEVICE]: "See the answer",
  [MOTOR]: "See the answer",
  [SUPPLY]: "See the answer",
  [LOAD]: "See the answer",
};

/** The walk the saved steps are numbered in. Walk 2 (application, power path, parts, motor,
 *  supply, load, results) is moved on by one from the power path, which became the design;
 *  a page kept before any walk was marked is moved on by two, then by one. */
export const WALK = 3;

/** Where a first visit starts: on the application, in this walk. */
export const walkStart = () => ({ walk: WALK, step: APPLICATION, reached: APPLICATION, visited: [APPLICATION] });

export const TABS: [Tab, string][] = [
  ["proposal", "Verdict"],
  ["losses", "Losses"],
  ["motion", "Motion"],
  ["limits", "Limits"],
];

/** Devices, or loads, compared at once: more cannot be told apart on one chart. */
export const MOST = 5;

/** Switching periods the drawing under the result can show. */
export const ZOOMS = [1, 2, 5, 10, 20];
