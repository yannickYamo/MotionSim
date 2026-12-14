// @vitest-environment happy-dom
// A solar product walked as a unit: its array on the path and the drawing, its own fields on
// the duty, and its day on the answer.
import { readFileSync } from "node:fs";
import { beforeAll, describe, expect, it } from "vitest";
import type { Setup } from "../src/api";
import { app } from "../src/store";
import { unitDay } from "../src/unit/day";
import { dutyFields } from "../src/unit/fields";
import { mainRun, taps, unitLine } from "../src/unit/line";
import { unitPlate } from "../src/unit/plate";
import type { UnitAnswer, UnitFile } from "../src/unit/types";

const base: UnitFile = {
  pack: { chemistry: "lfp", series: 64, capacity: 50, i_discharge: 60, i_charge: 30, absorber: "none" },
  output: { v_ll: 400, f: 50, rated_kva: 5 },
  load: { kw: 4, pf: 0.95, unbalance: 0 },
  air: { rated: 25, hot: 40, sink_minutes: 5 },
  cells_cold: 0,
  inverter: { device: "example-sic-1200" },
  boost: { device: "example-sic-1200", v_bus: 700 },
  aux: null,
  chargers: null,
};
const home: UnitFile = {
  ...base,
  application: "home_battery",
  solar: { module: "roof_400", series: 15, strings: 1, latitude: 50, tilt: 35, day: 172, air: 25, cold: -10, hot: 40 },
  home: { kwh: 12, shape: "evening" },
  grid: { export_kw: 5, backup_kw: 2, outage_from: 18, outage_hours: 4, reserve: 10 },
};
beforeAll(() => {
  app.setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
});

const page = (html: string): HTMLElement => Object.assign(document.createElement("div"), { innerHTML: html });

describe("a solar product's power path", () => {
  it("has the array among what taps the bus, with how many modules, and names the home and the grid", () => {
    const array = taps(home).find((b) => b.id === "solar")!;
    expect(array.what).toBe("15 × 400 W modules, onto the bus");
    const loads = mainRun(home).at(-1)!;
    expect(loads.name).toBe("Home and grid");
    expect(loads.why).toBe("the home takes 12 kWh a day, and what is left goes to the grid, up to 5 kW");
    expect(page(unitLine(home)).querySelector('[data-unit-stage="solar"]')).not.toBeNull();
    // A unit with no array says nothing of one, and nothing of a motor it does not start.
    expect(taps(base).some((b) => b.id === "solar")).toBe(false);
    expect(mainRun(base).at(-1)!.why).toBe("what it runs");
  });
  it("is drawn with the array's stage onto the bus, and said so", () => {
    const drawn = page(unitPlate(null, home));
    expect(drawn.querySelector('[data-stage="solar"]')).not.toBeNull();
    expect(drawn.querySelector("svg")!.getAttribute("aria-label")).toContain("the solar array");
    expect(page(unitPlate(null, base)).querySelector('[data-stage="solar"]')).toBeNull();
  });
});

describe("a solar product's duty", () => {
  it("asks of the home and the grid with the loads, and of the array with the air", () => {
    const loads = page(dutyFields("loads", home));
    expect([...loads.querySelectorAll("legend")].map((l) => l.textContent)).toEqual([
      "What it runs",
      "Output",
      "The home",
      "Grid and backup",
    ]);
    expect(loads.querySelector<HTMLInputElement>("#unit-grid-backup_kw")!.value).toBe("2");
    const air = page(dutyFields("air", home));
    expect(air.querySelector<HTMLInputElement>("#unit-solar-series")!.value).toBe("15");
    // The kind of module is chosen in the array's door on the design, each kind with its line.
    expect(air.querySelector('input[name="solar.module"]')).toBeNull();
    // The stages it is built without are not asked of.
    expect(page(dutyFields("battery", home)).querySelectorAll("legend")).toHaveLength(1);
  });
  it("is not asked of a battery power unit", () => {
    const unit = { ...base, aux: { watts: 300 }, chargers: null };
    expect(page(dutyFields("loads", unit)).querySelectorAll("legend")).toHaveLength(2);
    // A stage taken out of a battery power unit still shows, to be put back.
    expect(page(dutyFields("battery", unit)).querySelectorAll("legend")).toHaveLength(3);
  });
});

describe("a day of sun on the answer", () => {
  const hours = [0, 6, 12, 18];
  const sun = {
    day: {
      sun_kwh: 45.04, load_kwh: 12, imported_kwh: 0, exported_kwh: 29.7, curtailed_kwh: 0.32, lost_kwh: 3.3,
      self_consumption: 0.34, self_sufficiency: 1, round_trip: 0.86, cycles: 0.63,
      traces: {
        hours, pv: [0, 1, 5, 0.2], load: [0.3, 0.5, 0.4, 1.2], battery: [0.3, -0.4, 0, 1], grid: [0, 0, -4.4, 0],
        soc: [0.5, 0.4, 1, 0.9],
      },
    },
    life: { cycles: 281, cycle_life: 6000, years: 21.4 },
    limits: [],
  }; // prettier-ignore
  const answer = { unit: home, sun } as unknown as UnitAnswer;
  it("gives the day's energy, a line for each power, and the battery's years", () => {
    const d = page(unitDay(answer));
    expect(d.querySelector("h3")!.textContent).toBe("A day of sun");
    const figures = [...d.querySelectorAll(".day-figure")].map((f) => f.textContent);
    expect(figures).toEqual([
      "From the sun45 kWh",
      "The home takes12 kWh",
      "Covered without the grid100 %",
      "To the grid29.7 kWh",
      "Lost in the unit3.3 kWh",
    ]);
    expect(d.querySelectorAll("svg.day-svg path.day-line")).toHaveLength(4);
    expect(d.querySelector("svg.day-svg")!.getAttribute("aria-label")).toContain("29.7 kWh go to the grid");
    expect(d.textContent).toContain("281 full cycles: the cells' 6000 cycles last 21 years");
    expect(d.textContent).toContain("0.32 kWh of the sun's is left unharvested");
  });
  it("draws no line for a grid that is not there, and nothing at all with no array", () => {
    const off = { ...sun, day: { ...sun.day, traces: { ...sun.day.traces, grid: [0, 0, 0, 0] } } };
    const d = page(unitDay({ unit: { ...home, grid: null }, sun: off } as unknown as UnitAnswer));
    expect(d.querySelectorAll("svg.day-svg path.day-line")).toHaveLength(3);
    expect(d.textContent).not.toContain("To the grid");
    expect(unitDay({ unit: base } as unknown as UnitAnswer)).toBe("");
  });
});
