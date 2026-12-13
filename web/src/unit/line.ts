// The battery power unit's power path, drawn as a drive's is: the battery, the boost, the AC
// inverter and the AC loads on one bus, with what taps it below (the chargers into the pack,
// the 12 V supply off the bus, the resistor that takes what the cells cannot). Each stage is
// said with the reason it is there, from the unit's own figures; on the answer each carries
// its mark.

import { escape } from "../format";
import { icon } from "../icons";
import { practiceList } from "../views/practice";
import { levelMark, symbol } from "../views/pathline";
import type { UnitAnswer, UnitFile } from "./types";

/** One stage of the unit as the line draws it: its symbol, name, what it is built as, and why. */
export interface UnitBlock {
  /** The stage's id, as the answer names it where it judges it (pack, boost, inverter, aux, charger). */
  id: string;
  symbol: string;
  name: string;
  what: string;
  why: string;
}

export const CELLS: Record<string, string> = { lfp: "iron-phosphate", "li-ion": "lithium-ion" };
const n = (v: unknown): string =>
  typeof v === "number" ? String(Number(v.toPrecision(4))) : typeof v === "string" ? v : "";

/** The run from the cells to the outlets. */
export function mainRun(u: UnitFile): UnitBlock[] {
  const p = u.pack;
  const out = u.output;
  const run: UnitBlock[] = [
    {
      id: "pack",
      symbol: "battery",
      name: "Battery",
      what: `${n(p.series)} ${CELLS[String(p.chemistry)] ?? String(p.chemistry)} cells, ${n(p.capacity)} Ah`,
      why: `it holds the energy, and gives up to ${n(p.i_discharge)} A and takes up to ${n(p.i_charge)} A`,
    },
  ];
  if (u.boost)
    run.push({
      id: "boost",
      symbol: "dcdc",
      name: "Boost",
      what: `holds the bus at ${n(u.boost.v_bus)} V`,
      why:
        `the pack's voltage falls as it empties: the boost holds the bus above what ${n(out.v_ll)} V ` +
        `line to line needs, whatever the charge`,
    });
  run.push(
    {
      id: "inverter",
      symbol: "inverter",
      name: "AC inverter",
      what: `${n(out.v_ll)} V, ${n(out.f)} Hz, ${n(out.rated_kva)} kVA`,
      why: "it makes three-phase AC for the outlets from the bus",
    },
    {
      id: "loads",
      symbol: "outlet",
      name: u.grid ? "Home and grid" : "AC loads",
      what: `${n(u.load.kw)} kW at a power factor of ${n(u.load.pf)}`,
      why: loadsWhy(u),
    },
  );
  return run;
}

/** Why the loads are what they are: a home's day and its grid, or a motor's start and what comes back. */
function loadsWhy(u: UnitFile): string {
  if (u.home) {
    const grid = u.grid
      ? `what is left goes to the grid, up to ${n(u.grid.export_kw)} kW`
      : "there is no grid behind it";
    return `the home takes ${n(u.home.kwh)} kWh a day, and ${grid}`;
  }
  const motor = u.load.motor_kw ? `, with a ${n(u.load.motor_kw)} kW motor started across the line` : "";
  const back = u.load.back_kw ? ` and ${n(u.load.back_kw)} kW coming back` : "";
  return `what it runs${motor}${back}`;
}

/** Each module's power at its best, W. */
export const MODULE_W: Record<string, number> = { roof_400: 400, field_550: 550, portable_100: 100 };

/** What taps the run: the chargers into the pack, the 12 V supply off the bus, the bus resistor. */
export function taps(u: UnitFile): UnitBlock[] {
  const out: UnitBlock[] = [];
  const s = u.solar;
  if (s)
    out.push({
      id: "solar",
      symbol: "solar",
      name: "Solar array",
      what: `${n(Number(s.series) * Number(s.strings))} × ${MODULE_W[String(s.module)] ?? ""} W modules, onto the bus`,
      why: "its own stage holds the array at the voltage it gives most at, and steps that up to the bus",
    });
  const c = u.chargers;
  if (c)
    out.push({
      id: "charger",
      symbol: "charger",
      name: "Chargers",
      what: `${n(c.count)} × ${n(c.kw)} kW, into the pack`,
      why:
        `they share a ${n(c.inlet_kw)} kW AC point; a ${n(c.dc_fast_kw)} kW DC fast inlet goes ` +
        `straight onto the pack`,
    });
  const a = u.aux;
  if (a)
    out.push({
      id: "aux",
      symbol: "aux",
      name: "12 V supply",
      what: `${n(a.watts)} W, off the bus`,
      why: `the unit's own fans and controller, and its ${n(a.battery_ah)} Ah 12 V battery that wakes it`,
    });
  if (u.pack.absorber === "resistor")
    out.push({
      id: "resistor",
      symbol: "resistor",
      name: "Bus resistor",
      what: "on the bus",
      why: "it takes the power coming back that the cells cannot, cold or full",
    });
  return out;
}

/** The stages whose switches are chosen on the Parts step. */
const SWITCHED = new Set(["boost", "inverter", "aux", "charger"]);

/** One block: its symbol, name and what it is built as; on the answer, its mark. On the power
 *  path's step a stage with switches is a press to its parts. */
function block(b: UnitBlock, a: UnitAnswer | null): string {
  const level = a?.stages.find((s) => s.id === b.id)?.level;
  const inner =
    `<span class="path-mark">${symbol(b.symbol)}</span><span class="path-name">${escape(b.name)}</span>` +
    `<span class="path-class">${escape(b.what)}</span>`;
  if (!a && SWITCHED.has(b.id))
    return (
      `<li class="path-stage is-press" data-unit-stage="${b.id}"><button type="button" class="path-press" ` +
      `data-parts-stage="${b.id}">${inner}<span class="path-open">Its part${icon("arrow-right")}</span>` +
      `</button></li>`
    );
  return `<li class="path-stage" data-unit-stage="${b.id}" tabindex="-1">${inner}${a ? levelMark(level) : ""}</li>`;
}

/** The unit's line: the run on one bus, and under it what taps it. Marked on the answer. */
export function unitLine(u: UnitFile, a: UnitAnswer | null = null): string {
  const run = mainRun(u)
    .map((b) => block(b, a))
    .join("");
  const below = taps(u)
    .map((b) => block(b, a))
    .join("");
  return (
    `<ol class="path-line" aria-label="Power path, from the battery to the outlets">${run}</ol>` +
    (below ? `<ol class="path-line path-taps" aria-label="What taps the bus and the pack">${below}</ol>` : "")
  );
}

/** Each stage with the reason it is there, in the run's order then the taps'. */
export const unitReasons = (u: UnitFile): string => practiceList([...mainRun(u), ...taps(u)], "unit-reasons");
