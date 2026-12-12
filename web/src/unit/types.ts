// What the engine answers of a battery power unit (service/unit.py).

import type { PathPiece } from "../api/path";

export type Level = "ok" | "caution" | "fail" | "undecided";

/** An inductor, a transformer or a bank of capacitors of a stage, as it is built and judged at the usual case. */
export interface PassivePart {
  id: string;
  name: string;
  count: number;
  /** W, all of them. */
  loss: number;
  /** m³, all of them. */
  volume: number;
  /** K over the air. */
  rise: number;
  core: string;
  material: string;
  said: string;
  level: Level;
}

export interface UnitStage {
  id: string;
  name: string;
  part: string;
  loss: number;
  efficiency: number | null;
  tj_peak: number | null;
  tj_max?: number | null;
  said: string;
  level: Level;
  checks: { level: Level; topic: string; message: string }[];
  /** Its inductors, transformer and capacitors; a stage's loss counts theirs. */
  passives?: PassivePart[];
  /** The control supplies' row: each rail, and the order they come up in. */
  rails?: PathPiece[];
  sequence?: string[];
}

export interface Interaction {
  id: string;
  title: string;
  level: Level;
  said: string;
}

/** The unit as a file holds it: every section's figures. */
export interface UnitFile {
  /** Which product it is; left out, a battery power unit. */
  application?: string;
  /** The array and its tracking stage, the home's day, and the grid with its backup: a solar product's. */
  solar?: Record<string, number | string> | null;
  home?: Record<string, number | string> | null;
  grid?: Record<string, number> | null;
  pack: Record<string, number | string>;
  output: { v_ll: number; f: number; rated_kva: number };
  load: Record<string, number>;
  air: { rated: number; hot: number; sink_minutes?: number };
  cells_cold: number;
  inverter: Record<string, number | string>;
  boost: (Record<string, number | string> & { v_bus: number }) | null;
  aux: Record<string, number | string> | null;
  chargers: (Record<string, number | string> & { count: number }) | null;
}

/** The key figures, as the answer gives them and as they come before it, each as it is found
 *  (held_kw last): figures only, no level and no verdict word until the answer (D270). */
export type UnitKeyFigures = {
  kw: number;
  v_ll: number;
  hours: number | null;
  efficiency: number | null;
  rated_kw: number;
  held_kw?: number;
};

export interface UnitAnswer {
  outcome: string;
  assumed?: string[];
  level: Level;
  said: string;
  first: { stage: string; topic: string; words: string; level: Level; past?: number } | null;
  figures: UnitKeyFigures & {
    kw: number;
    v_ll: number;
    hours: number | null;
    efficiency: number | null;
    held_kw: number;
    rated_kw: number;
    charge_hours: number | null;
    fast_hours: number | null;
    energy_kwh: number;
    plugged_hours: number | null;
    endless_kw: number | null;
    spells: { seconds: number; kw: number; limit: { stage: string; topic: string; words: string } | null }[];
  };
  interactions: Interaction[];
  stages: UnitStage[];
  /** The cases it was worked out at (the usual, and nearly empty, cold, in hot air), each with its level. */
  cases?: { name: string; level: Level }[];
  unit: UnitFile;
  /** A unit with an array: its day, and its battery's cycles over a year. */
  sun?: UnitSun;
}

/** A day of sun and load, step by step in kW, and what it adds up to in kWh. */
export interface UnitSun {
  day: {
    sun_kwh: number;
    load_kwh: number;
    imported_kwh: number;
    exported_kwh: number;
    curtailed_kwh: number;
    lost_kwh: number;
    self_consumption: number | null;
    self_sufficiency: number | null;
    round_trip: number | null;
    cycles: number;
    traces: { hours: number[]; pv: number[]; load: number[]; battery: number[]; grid: number[]; soc: number[] };
  };
  life: { cycles: number; cycle_life: number; years: number | null };
  limits: { level: Level; topic: string; message: string }[];
}

export interface UnitRun {
  figures: Record<string, number | boolean | null>;
  traces: { t: number[]; y: number[][]; names: string[]; units: string[] };
}

export interface UnitControl {
  /** Every stage at once on the one bus: the bus and the output's line voltage. */
  together?: UnitRun;
  boost?: UnitRun;
  inverter: UnitRun & { neutral?: { swing: number; most: number; band: number; balanced: boolean } };
  /** A stage's own run, or why it does not hold (the other stages stand without it). */
  aux?: UnitRun | { refused: string };
  charger?: UnitRun | { refused: string };
}

export interface UnitBundle {
  name: string;
  files: string[];
  replay: { said?: string; passed?: boolean; ran?: boolean };
  bundle: { name: string; size: number; base64: string };
}

/** The unit as the page keeps it in its state. */
export interface UnitHeld {
  /** The battery power unit where it is the application (service/unit.py); null for a drive. */
  unit: UnitFile | null;
  /** A figure of the unit was changed: its answer is no longer an example. */
  unitOwn: boolean;
}

/** No unit: the page as it starts. */
export const freshUnit = (): UnitHeld => ({ unit: null, unitOwn: false });

/** One way a stage could be made, as its chart draws it. */
export interface UnitBesidePoint {
  name: string;
  f_sw: number;
  loss: number;
  volume: number;
  taken: boolean;
  parts: number;
  part?: string;
  said?: string;
  /** The way it is made: "boost", "dab", "cllc", "two-level", "t_type", "npc". */
  kind?: string;
  bridges?: number;
  /** What taking it sets in the unit's request, section by section; none where it cannot be taken. */
  take?: Record<string, Record<string, unknown>>;
}

/** A way of a stage's chart judged as the whole unit it makes: its level, and what fails it. */
export interface UnitVerdict {
  level: "ok" | "caution" | "fail" | "undecided";
  why: string;
  /** Where only the stages' fight on the bus failed it: the bank it is offered with (D344). */
  fix?: { take: Record<string, Record<string, unknown>>; said: string };
}

/** Each stage's points judged, in the chart's order: null for the way taken, or one not takeable. */
export interface UnitJudged {
  boost: (UnitVerdict | null)[];
  inverter: (UnitVerdict | null)[];
  charger: (UnitVerdict | null)[];
}

/** Each stage's other ways, asked apart from the answer: empty where the unit has no such stage. */
export interface UnitBeside {
  boost: UnitBesidePoint[];
  inverter: UnitBesidePoint[];
  charger: UnitBesidePoint[];
}
