// The unit's inputs, each a figure with its unit, grouped by what it is part of and set on the
// step it belongs to: the boost and the bus resistor on the power path, the loads and the
// output, the battery with its charging and its 12 V, and the air, under the duty's switch. A
// choice that changes the unit is a visible press, never a dropdown. Nothing of the unit's
// figures is left out: each is on one step. The kind of cell and of module are chosen in their
// blocks' doors on the design (views/unitkinds.ts), each kind with what it does here.

import { escape } from "../format";
import type { UnitFile } from "./types";

interface Num {
  key: string;
  label: string;
  unit: string;
}

interface Group {
  section: keyof UnitFile;
  title: string;
  fields: Num[];
  /** A press that sets a figure to one of a few words. */
  choice?: { key: string; label: string; options: [string, string][] };
  /** A solar product's: shown only where the unit has the section. */
  sun?: true;
}

export const GROUPS: Group[] = [
  {
    section: "load",
    title: "What it runs",
    fields: [
      { key: "kw", label: "Load", unit: "kW" },
      { key: "pf", label: "Power factor", unit: "" },
      { key: "motor_kw", label: "Motor to start", unit: "kW" },
      { key: "back_kw", label: "Power coming back", unit: "kW" },
      { key: "unbalance", label: "Phase unbalance", unit: "%" },
    ],
  },
  {
    section: "output",
    title: "Output",
    fields: [
      { key: "v_ll", label: "Line to line", unit: "V" },
      { key: "f", label: "Frequency", unit: "Hz" },
      { key: "rated_kva", label: "Rated", unit: "kVA" },
    ],
  },
  {
    section: "pack",
    title: "Battery",
    fields: [
      { key: "series", label: "In series", unit: "cells" },
      { key: "capacity", label: "Capacity", unit: "Ah" },
      { key: "i_discharge", label: "Most it gives", unit: "A" },
      { key: "i_charge", label: "Most it takes", unit: "A" },
    ],
  },
  {
    section: "air",
    title: "Where it works",
    fields: [
      { key: "rated", label: "Air it is rated in", unit: "°C" },
      { key: "hot", label: "Hottest air", unit: "°C" },
      { key: "sink_minutes", label: "Heatsinks warm in", unit: "min" },
    ],
  },
  {
    section: "home",
    title: "The home",
    sun: true,
    choice: {
      key: "shape",
      label: "Its day",
      options: [
        ["evening", "Evening peak"],
        ["flat", "Even"],
      ],
    },
    fields: [{ key: "kwh", label: "Energy a day", unit: "kWh" }],
  },
  {
    section: "grid",
    title: "Grid and backup",
    sun: true,
    fields: [
      { key: "export_kw", label: "Most given to the grid", unit: "kW" },
      { key: "backup_kw", label: "Loads kept on without it", unit: "kW" },
      { key: "outage_from", label: "Grid gone from", unit: "h" },
      { key: "outage_hours", label: "For", unit: "h" },
      { key: "reserve", label: "Charge kept in reserve", unit: "%" },
    ],
  },
  {
    section: "solar",
    title: "Solar array",
    sun: true,
    fields: [
      { key: "series", label: "In series", unit: "modules" },
      { key: "strings", label: "Strings", unit: "" },
      { key: "latitude", label: "Latitude", unit: "°" },
      { key: "tilt", label: "Tilt", unit: "°" },
      { key: "day", label: "Day of the year", unit: "" },
      { key: "air", label: "Air that day", unit: "°C" },
      { key: "cold", label: "Coldest morning's cells", unit: "°C" },
      { key: "hot", label: "Hottest day's air", unit: "°C" },
    ],
  },
  {
    section: "chargers",
    title: "Charging",
    fields: [
      { key: "inlet_kw", label: "AC point", unit: "kW" },
      { key: "count", label: "Chargers", unit: "" },
      { key: "kw", label: "Each charger", unit: "kW" },
      { key: "dc_fast_kw", label: "DC fast charger", unit: "kW" },
    ],
  },
  {
    section: "aux",
    title: "12 V",
    fields: [
      { key: "watts", label: "The unit's own needs", unit: "W" },
      { key: "sleep_w", label: "Drawn asleep", unit: "W" },
      { key: "battery_ah", label: "12 V battery", unit: "Ah" },
    ],
  },
];

export const number = (section: string, f: Num, value: unknown, off: boolean): string => {
  const id = `unit-${section}-${f.key}`;
  const v = typeof value === "number" ? String(value) : "";
  return (
    `<div class="field unit-field"><label for="${id}">${escape(f.label)}</label>` +
    `<span class="control"><input id="${id}" inputmode="decimal" autocomplete="off" ` +
    `value="${escape(v)}" data-unit-section="${section}" data-unit-key="${f.key}"${off ? " disabled" : ""}/>` +
    (f.unit ? `<span class="unit">${escape(f.unit)}</span>` : "") +
    `</span></div>`
  );
};

/** A press among a few words, as radio buttons styled as a segmented control. */
export function segmented(name: string, label: string, options: [string, string][], now: string): string {
  const items = options
    .map(
      ([value, words]) =>
        `<label><input type="radio" name="${name}" value="${escape(value)}"` +
        `${value === now ? " checked" : ""} data-unit-choice="${name}"/>${escape(words)}</label>`,
    )
    .join("");
  return (
    `<div class="field unit-field"><span class="label">${escape(label)}</span>` +
    `<div class="segmented radios" role="radiogroup" aria-label="${escape(label)}">${items}</div></div>`
  );
}

/** One group of inputs: its title, its press where it has one, its figures. */
function group(g: Group, u: UnitFile): string {
  const section = u[g.section];
  const figures = section && typeof section === "object" ? (section as Record<string, unknown>) : {};
  const choice = g.choice
    ? segmented(
        `${g.section}.${g.choice.key}`,
        g.choice.label,
        g.choice.options,
        `${(figures[g.choice.key] as string | undefined) ?? ""}`,
      )
    : "";
  let fields = g.fields.map((f) => number(g.section, f, figures[f.key], section === null)).join("");
  if (g.section === "air")
    fields += number("cells_cold", { key: "cells_cold", label: "Coldest cells", unit: "°C" }, u.cells_cold, false);
  return `<fieldset class="unit-group"><legend>${escape(g.title)}</legend>${choice}${fields}</fieldset>`;
}

/** The groups by name. */
const named = (section: Group["section"]): Group => GROUPS.find((g) => g.section === section)!;

/** A section's figures where the unit has it, under its title: a block's own, in its door. */
export const sectionFields = (section: Group["section"], u: UnitFile): string =>
  u[section] === null || u[section] === undefined ? "" : group(named(section), u);

/** The duty's three sections of the unit: its loads and the output it makes, its battery with
 *  its charging and its 12 V, and the air it works in. */
export const UNIT_DUTY: Record<"loads" | "battery" | "air", Group["section"][]> = {
  loads: ["load", "output", "home", "grid"],
  battery: ["pack", "chargers", "aux"],
  air: ["solar", "air"],
};

/** One section of the unit's duty, every figure of it. A solar product's sections show where the
 *  unit has them, and such a product shows no stage it is built without. */
export function dutyFields(which: keyof typeof UNIT_DUTY, u: UnitFile): string {
  const solar = !!u.application && u.application !== "unit";
  return UNIT_DUTY[which]
    .map(named)
    .filter((g) => (g.sun || solar ? !!u[g.section] : true))
    .map((g) => group(g, u))
    .join("");
}

/** The boost between the battery and the inverter, in or out, with the bus it holds. */
export function boostChoice(u: UnitFile): string {
  const boost = segmented(
    "boost",
    "Boost",
    [
      ["on", "In"],
      ["off", "Out"],
    ],
    u.boost ? "on" : "off",
  );
  const bus = u.boost ? number("boost", { key: "v_bus", label: "Bus held at", unit: "V" }, u.boost.v_bus, false) : "";
  return boost + bus;
}

/** What takes the power coming back that the cells cannot: a resistor on the bus, or nothing. */
export function absorberChoice(u: UnitFile): string {
  return segmented(
    "pack.absorber",
    "Bus resistor",
    [
      ["resistor", "In"],
      ["none", "Out"],
    ],
    u.pack.absorber === "resistor" ? "resistor" : "none",
  );
}
