// @vitest-environment happy-dom
// The drawing and the design's panel say one name for one thing, for every product: each chip on
// the drawing's strip is a block of the panel with the same words, each block lights the parts its
// door on the drawing lights, and the 12 V side lights the control supply alone on a unit (never its
// array, its battery or its rack). The products are the engine's own (fixtures/products.json).
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Setup } from "../src/api";
import { blockScene } from "../src/model/blockmap";
import { chromeMarkup } from "../src/model/chrome";
import { blockGroups } from "../src/model/focus";
import { sceneInput } from "../src/model/input";
import { buildScene } from "../src/model/scene";
import type { SceneModel } from "../src/model/scene";
import { initial } from "../src/state";
import { APPLICATION, DESIGN } from "../src/steps";
import { app, draw, ui } from "../src/store";
import type { UnitFile } from "../src/unit/types";
import { BLOCKS, nameOf } from "../src/views/blocks";
import type { BlockId } from "../src/views/blocks";
import { board, followBlock } from "../src/views/design";
import { journeyLine } from "../src/views/journeyline";
import { unitBlocks } from "../src/views/unitblocks";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
const products = JSON.parse(readFileSync("tests/fixtures/products.json", "utf8")) as {
  devices: Setup["devices"];
  units: Record<string, UnitFile>;
};

const DRIVES = [
  "example",
  "example-mosfet",
  "example-mosfet-40v",
  "example-mosfet-80v",
  "example-gan",
  "example-sic",
  "example-sic-module",
];
const UNITS = ["unit", "home_battery", "string_inverter", "power_station"];

beforeEach(() => {
  app.setup = { ...structuredClone(setup), devices: structuredClone(products.devices) };
  app.state = initial(app.setup);
  Object.assign(ui, { firstPick: "", tiles: false });
});
afterEach(() => vi.restoreAllMocks());

/** The product's drawing as the page builds it, its doors the design's blocks. */
function drawn(id: string): { s: SceneModel; panel: BlockId[]; unit: boolean } {
  const unit = UNITS.includes(id);
  if (unit) Object.assign(app.state, { step: DESIGN, unit: structuredClone(products.units[id]) });
  else Object.assign(app.state, { step: APPLICATION, application: "" });
  ui.firstPick = unit ? "" : id;
  const input = sceneInput();
  expect(input, id).not.toBeNull();
  return { s: blockScene(input!), panel: unit ? unitBlocks() : BLOCKS, unit };
}

/** The words on each chip of the drawing's strip, by its door. */
function chips(s: SceneModel, unit: boolean): Record<string, string> {
  const host = document.createElement("div");
  host.innerHTML = chromeMarkup({
    level: "product",
    door: null,
    product: "",
    doors: s.doors,
    states: {},
    hasSchematic: false,
    canSetUp: false,
    onBoard: false,
    unit,
    shape: "design",
  });
  const out: Record<string, string> = {};
  for (const b of host.querySelectorAll<HTMLElement>("[data-model-door]")) out[b.dataset.modelDoor!] = b.textContent!;
  return out;
}

/** A unit's own parts that the supply once lit, and no block lights: the battery, the array, the
 *  chargers' posts, the rack. */
const UNLIT = ["pack", "solar_array", "charger_post", "shell"];

describe("the drawing and the panel use one vocabulary", () => {
  it.each([...DRIVES, ...UNITS])("%s: each chip is a panel block, named with the panel's words", (id) => {
    const { s, panel, unit } = drawn(id);
    const named = chips(s, unit);
    expect(Object.keys(named), id).toEqual(s.doors);
    for (const door of s.doors) {
      expect(panel, `${id}: the chip ${door} is a block of the panel`).toContain(door);
      expect(named[door], `${id}: ${door}`).toBe(nameOf(door as BlockId));
    }
  });

  it.each([...DRIVES, ...UNITS])("%s: each block lights the parts its door on the drawing lights", (id) => {
    const { s, panel } = drawn(id);
    for (const block of panel) {
      const lit = blockGroups(s, block);
      if (["budget", "control", "battery", "bus", "output"].includes(block)) {
        // The design's own: a chip on the drawing, lighting the board and the loop.
        expect(s.doors, `${id}: ${block}`).toContain(block);
        continue;
      }
      const door = (s.doorGroups[block] ?? []).filter((g) => s.built.bounds.has(g));
      expect(lit, `${id}: ${block}`).toEqual(door);
      // A block with parts lit has its chip on the drawing, and each part pressed opens that block.
      if (lit.length) expect(s.doors, `${id}: ${block}`).toContain(block);
      for (const g of lit) expect(s.groupDoor[g], `${id}: ${g}`).toBe(block);
    }
  });

  it.each(UNITS)("%s: the 12 V side lights the control supply alone", (id) => {
    const { s } = drawn(id);
    const aux = blockGroups(s, "aux");
    expect(aux).toEqual(products.units[id].aux ? ["aux"] : []);
    const blocks: BlockId[] = ["solar", "battery", "charger", "dcdc", "bus", "inverter", "output", "controller"];
    const lit = blocks.flatMap((b) => blockGroups(s, b));
    for (const g of UNLIT) expect([...aux, ...lit], `${id}: ${g}`).not.toContain(g);
  });

  it("the panel follows a door opened on the drawing, on the design only", () => {
    const panel = vi.spyOn(draw, "panel");
    Object.assign(app.state, { step: DESIGN, unit: structuredClone(products.units.home_battery) });
    board.open = "inverter";
    followBlock("battery");
    expect([board.open, panel.mock.calls]).toEqual(["battery", [[true]]]);
    // A block the unit has no part of is not one of its panel's: the panel stays.
    followBlock("motor");
    expect(board.open).toBe("battery");
    app.state.step = APPLICATION;
    followBlock("inverter");
    expect(board.open).toBe("battery");
  });

  it("holds no drive's figures under a unit's drawing, which would wait there for ever", () => {
    Object.assign(app.state, { step: DESIGN, unit: structuredClone(products.units.home_battery) });
    expect(journeyLine()).toBe("");
    Object.assign(app.state, { unit: null, devices: ["example"], application: "example" });
    expect(journeyLine()).toContain("Source to shaft");
  });

  it.each(DRIVES)("%s: the supply lights the control supplies, and nothing of another block", (id) => {
    const { s } = drawn(id);
    const supply = blockGroups(s, "supply");
    expect(supply).toContain("aux");
    // The supply is the control supply on every product: never the battery, the pack or the source
    // they make, which are the power budget's.
    const raw = buildScene(sceneInput()!);
    const source = ["source", "front_end"].flatMap((p) => raw.doorGroups[p] ?? []);
    expect(source.length, id).toBeGreaterThan(0);
    for (const g of [...source, "pack", "source"]) expect(supply, `${id}: ${g}`).not.toContain(g);
    for (const g of raw.doorGroups.source ?? []) expect(s.groupDoor[g], `${id}: ${g}`).toBe("budget");
    for (const other of ["switch", "motor", "controller"] as BlockId[])
      for (const g of blockGroups(s, other)) expect(supply, `${id}: ${g}`).not.toContain(g);
  });
});
