// @vitest-environment happy-dom
// A door's schematic lights its own symbols: for every door of every product that has a drawing
// to turn into, the drawing lights at least one symbol, and every one it lights is that door's
// (the motor its machine and phase wires, never the switches). The way back names the part as the
// strip does.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it } from "vitest";
import type { Setup } from "../src/api";
import { asBlocks, blockScene } from "../src/model/blockmap";
import { chromeMarkup } from "../src/model/chrome";
import { light } from "../src/model/morph3";
import { sceneInput } from "../src/model/input";
import { buildScene } from "../src/model/scene";
import type { SceneInput } from "../src/model/scene";
import { schematic } from "../src/schematic";
import { initial } from "../src/state";
import { APPLICATION, DESIGN } from "../src/steps";
import { app, ui } from "../src/store";
import { unitPlate } from "../src/unit/plate";
import type { UnitFile } from "../src/unit/types";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
const units = JSON.parse(readFileSync("tests/fixtures/units-usual.json", "utf8")) as Record<string, UnitFile>;

/** The drives as their applications are practised: product, supply, motor, switch positions. */
const DRIVES: [string, string, "mains" | "battery", string, number][] = [
  ["example", "wash-machine", "mains", "permanent-magnet, direct drive, many poles", 6],
  ["example-mosfet", "robot", "battery", "permanent-magnet servo through a gear", 1],
  ["example-mosfet-40v", "hammer", "battery", "brushless permanent-magnet with Hall sensors", 1],
  ["example-mosfet-80v", "drone", "battery", "brushless permanent-magnet, surface magnets", 1],
  ["example-gan", "vacuum-cleaner", "battery", "two-pole permanent-magnet at 80 000 rpm", 1],
  ["example-sic", "air-conditioning", "mains", "permanent-magnet with buried magnets", 1],
  ["example-sic-module", "car", "battery", "permanent-magnet with buried magnets", 2],
];
const UNITS = ["unit", "home_battery", "string_inverter", "power_station"];

/** Where each door's own symbols are in the drawing, read from the drawing's own groups. */
const OWN: Record<string, string> = {
  switch:
    ".switch, .stage-block:is([data-stage=inverter], [data-stage=solar], [data-stage=boost], [data-stage=charger])",
  supply: ".source, .stage-block[data-stage=aux]",
  front_end: ".front-end-stage",
  motor: ".motor, .phases",
  inverter: ".stage-block[data-stage=inverter]",
  pack: ".cells",
  solar: ".stage-block[data-stage=solar], .sun",
  boost: ".stage-block[data-stage=boost]",
  dcdc: ".stage-block[data-stage=boost]",
  battery: ".cells",
  charger: ".stage-block[data-stage=charger]",
  aux: ".stage-block[data-stage=aux]",
};
/** The doors with no drawing of their own: the design's budget and its control. */
const NONE = ["budget", "controller", "control", "bus", "output"];

beforeEach(() => {
  app.setup = structuredClone(setup);
  const base = app.setup.devices[0];
  app.setup.devices = DRIVES.map(([id, icon, source, what, positions]) => ({
    ...base,
    id,
    positions,
    practice: { icon, source, rows: [{ name: "Motor", what }] },
  })) as unknown as Setup["devices"];
  app.state = initial(app.setup);
  Object.assign(ui, { firstPick: "", tiles: false });
});

const kindOf = (input: SceneInput) => {
  const n = input.board.stages.find((s) => s.id === "inverter")?.switches ?? 6;
  return n === 4 ? "dc" : n === 8 ? "stepper" : "pmsm";
};

/** A drive's doors and its plate, as the page draws them on its application. */
function drive(id: string, positions: number): [string[], string] {
  app.state.step = APPLICATION;
  ui.firstPick = id;
  const input = sceneInput()!;
  const mains = input.board.stages.some((s) => s.id === "front_end");
  const fed = { id: "boost", name: "Boost", recommended: true, loss: 20, volts: 230, hertz: 50, phases: 1 };
  const svg = schematic({
    kind: kindOf(input),
    stage: null,
    result: null,
    tSink: 60,
    vdc: 390,
    fet: id !== "example",
    blocked: false,
    deviceName: "made-up part",
    battery: !mains,
    frontEnd: mains ? fed : null,
    pack: positions > 1 ? { positions, driver: false } : null,
    parallel: 1,
    motorKnown: true,
    rotor: { kind: "pmsm", magnets: "surface", polePairs: 4, steps: 200 },
    rpm: 0,
  });
  return [asBlocks(buildScene(input)).doors, svg];
}

/** A unit's doors and its plate, from its usual file. */
function unit(id: string): [string[], string] {
  app.state.step = DESIGN;
  app.state.unit = structuredClone(units[id]);
  // Both the stages' own doors and the blocks the drawing's strip shows for them.
  const input = sceneInput()!;
  const doors = [...new Set([...buildScene(input).doors, ...blockScene(input).doors])];
  return [doors, unitPlate(null, units[id])];
}

const PRODUCTS: [string, () => [string[], string]][] = [
  ...DRIVES.map(([id, , , , n]): [string, () => [string[], string]] => [id, () => drive(id, n)]),
  ...UNITS.map((id): [string, () => [string[], string]] => [id, () => unit(id)]),
];

describe("a door's schematic", () => {
  it.each(PRODUCTS)("lights only the door's own symbols on %s", (product, draw) => {
    const [doors, svg] = draw();
    document.body.innerHTML = `<div class="plate-box" data-level="schematic"><div id="plate">${svg}</div></div>`;
    const offered = doors.filter((d) => !NONE.includes(d));
    expect(offered.length, product).toBeGreaterThan(1);
    for (const door of offered) {
      const lit = light(document, door);
      expect(lit.length, `${product}: ${door}`).toBeGreaterThan(0);
      expect(document.querySelectorAll("[data-lit]").length).toBe(lit.length);
      const foreign = lit.filter((el) => !el.closest(OWN[door]));
      expect(
        foreign.map((el) => el.outerHTML.slice(0, 60)),
        `${product}: ${door}`,
      ).toEqual([]);
    }
    // The motor's schematic lights the machine and its wires, never the switches.
    if (doors.includes("motor")) expect(light(document, "motor").some((el) => el.closest(".switch"))).toBe(false);
    for (const door of NONE) expect(light(document, door)).toEqual([]);
    expect(light(document, null)).toEqual([]);
    expect(document.querySelectorAll("[data-lit]").length).toBe(0);
  });

  it("is lit by the door's mark alone: no symbol is neon at the schematic for being a symbol", () => {
    const css = readFileSync("src/model/model.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    const rules = css.split("}").filter((r) => r.includes('[data-level="schematic"]') && /#ff714c/i.test(r));
    expect(rules.length).toBeGreaterThan(0);
    for (const rule of rules) {
      // Each selector of the rule, split at its own commas, not those inside :is().
      const selectors = rule.slice(0, rule.indexOf("{")).split(/,(?![^(]*\))/);
      for (const s of selectors) expect(s, s.trim()).toContain("[data-lit]");
    }
  });
});

describe("the way back from a schematic", () => {
  const back = (door: string, unitOn: boolean) => {
    const c = { level: "schematic" as const, door, product: "P", doors: [door], states: {}, onBoard: false };
    const html = chromeMarkup({ ...c, hasSchematic: true, canSetUp: false, unit: unitOn });
    document.body.innerHTML = html;
    return document.querySelector(".model-back")!.textContent;
  };

  it("names the part as the strip does", () => {
    expect(back("inverter", true)).toBe("Back to AC inverter");
    expect(back("motor", false)).toBe("Back to Motor");
    expect(back("switch", false)).toBe("Back to Power switch");
  });
});
