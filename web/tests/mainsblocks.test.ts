// @vitest-environment happy-dom
// The mains (7e, Part A): an application that plugs into the wall opens on its AC mains; on the
// mains the front end is a block of its own between the power budget and the power switch, and it
// goes on a DC supply; every block has its chip under the drawing on every step, for all eleven
// products; the switch takes the link's current, never the mains'.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Setup, Suggest } from "../src/api";
import { usualSupplyOf } from "../src/follow";
import { blockScene } from "../src/model/blockmap";
import { sceneInput } from "../src/model/input";
import { initial } from "../src/state";
import type { State } from "../src/state";
import { DESIGN, REQUIREMENTS, RESULTS } from "../src/steps";
import { app, res, ui } from "../src/store";
import type { UnitFile } from "../src/unit/types";
import { driveBlocks } from "../src/views/blocks";
import { blocksNow, rowsNow } from "../src/views/design";
import { unitBlocks } from "../src/views/unitblocks";
import { reqAsked } from "../src/engine/requirements";
import { requirementsPanel } from "../src/views/requirements";
import { budgetModify } from "../src/views/blockdoors";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
const products = JSON.parse(readFileSync("tests/fixtures/products.json", "utf8")) as {
  devices: Setup["devices"];
  units: Record<string, UnitFile>;
};

/** The seven drives, and whether each plugs into the wall. */
const DRIVES: [string, boolean][] = [
  ["example", true],
  ["example-mosfet", false],
  ["example-mosfet-40v", false],
  ["example-mosfet-80v", false],
  ["example-gan", false],
  ["example-sic", true],
  ["example-sic-module", false],
];
const UNITS = ["unit", "home_battery", "string_inverter", "power_station"];
const SUPPLIES: State["supply"][] = ["one-way", "battery", "mains"];

beforeEach(() => {
  // The engine is never asked here: what the blocks say before its answers is what is held.
  vi.stubGlobal("fetch", () => new Promise(() => undefined));
  app.setup = { ...structuredClone(setup), devices: structuredClone(products.devices) };
  app.state = initial(app.setup);
  Object.assign(ui, { firstPick: "", tiles: false });
  res.path = null;
});

const suggestOf = (mains: boolean, supply: "one-way" | "battery" = "one-way"): Suggest =>
  ({ application: { id: "x", label: "X", start: "", supply, mains } }) as unknown as Suggest;

describe("the supply an application opens on", () => {
  it("is the mains for a product that plugs into the wall, else the application's own", () => {
    expect(usualSupplyOf(suggestOf(true))).toBe("mains");
    expect(usualSupplyOf(suggestOf(false))).toBe("one-way");
    expect(usualSupplyOf(suggestOf(false, "battery"))).toBe("battery");
    expect(usualSupplyOf(null)).toBeNull();
  });
});

describe("the front end's block", () => {
  it.each(SUPPLIES)("stands between the budget and the switch on the mains only (%s)", (supply) => {
    Object.assign(app.state, { step: DESIGN, devices: ["example"], application: "example", supply });
    const blocks = blocksNow();
    if (supply === "mains") expect(blocks.slice(0, 3)).toEqual(["budget", "front_end", "switch"]);
    else expect(blocks).not.toContain("front_end");
    const rows = rowsNow(null);
    // The switch is fed by the front end on the mains, by the budget off it.
    expect(rows.switch!.takes[0].from).toBe(supply === "mains" ? "front_end" : "budget");
    if (supply === "mains") expect(rows.front_end!.gives[0].to).toBe("switch");
  });

  it("gives the switch the link's current, never the mains' line current", () => {
    Object.assign(app.state, { step: DESIGN, devices: ["example"], application: "example", supply: "mains" });
    Object.assign(app.state.conditions, { v_dc: "325", rpm: "1400", torque: "2.76" });
    // The path's `drawn` on the mains is the mains' side (2.86 A at a power factor of 0.65).
    const answer = {
      stages: [],
      drawn: { i_rms: 2.86, i_peak: 2.86, from: "the design point" },
      link_usual: {},
      assumed: [],
      level: "ok",
      losses: { motor: 17, inverter: 5.6 },
    };
    const said = rowsNow(answer as never).switch!.takes[0].said;
    // (404.6 W at the shaft + 22.6 W lost) / 325 V = 1.31 A
    expect(said).toBe("325 V, 1.31 A");
  });
});

/** Every block of the panel has its chip on the drawing, and every chip is a block. */
function chipsAt(step: number): void {
  for (const [id] of DRIVES) {
    for (const supply of SUPPLIES) {
      Object.assign(app.state, { step, devices: [id], application: id, supply, unit: null, lead: "" });
      const s = blockScene(sceneInput()!);
      expect(s.doors, `${id} on ${supply}`).toEqual(driveBlocks(supply === "mains"));
      expect(s.doors, `${id} on ${supply}`).toEqual(blocksNow());
    }
  }
  for (const id of UNITS) {
    Object.assign(app.state, { step, unit: structuredClone(products.units[id]) });
    const s = blockScene(sceneInput()!);
    const blocks = unitBlocks();
    // A unit's Supply is its control supply: a chip where it has one.
    const own = blocks.filter((b) => b !== "supply" || !!products.units[id].aux);
    expect(s.doors, id).toEqual(own);
  }
}

describe("the chips under the drawing", () => {
  it("are the blocks, on what it must do", () => chipsAt(REQUIREMENTS));
  it("are the blocks, on the design", () => chipsAt(DESIGN));
  it("are the blocks, on the answer", () => chipsAt(RESULTS));
});

describe("what it runs from, on what it must do", () => {
  const mains = {
    id: "mains", key: "drum.mains", label: "Mains", unit: "V", proposed: 230, value: 230, entered: false,
    low: 100, high: 240, why: "the mains it plugs into", moves: "supply",
  }; // prettier-ignore
  const load = { ...mains, id: "load", key: "drum.load", label: "Drum load", unit: "kg dry", moves: "load" };

  function panel(supply: State["supply"], phases: "1" | "3" = "1"): HTMLElement {
    Object.assign(app.state, { step: REQUIREMENTS, devices: ["example"], application: "example", supply });
    app.state.conditions.mains_phases = phases;
    res.suggestion = { id: "example", data: { application: { id: "drum", label: "Washing machine" } } } as never;
    document.body.innerHTML = `<div id="panel">${requirementsPanel()}</div>`;
    Object.assign(reqAsked, { answer: { application: "drum", label: "Washing machine", requirements: [load, mains] } });
    document.body.innerHTML = `<div id="panel">${requirementsPanel()}</div>`;
    return document.getElementById("panel")!;
  }

  it("holds the kind of supply, the mains' voltage once, and the hottest air together", () => {
    const p = panel("mains");
    const group = p.querySelector(".needs-supply")!;
    expect(group.querySelectorAll('input[name="supply-kind"]').length).toBe(3);
    // One phase: the application's Mains requirement is the mains' voltage, and no second box.
    expect(group.querySelector('[data-req="drum.mains"]')).not.toBeNull();
    expect(p.querySelector('[data-bind="conditions.mains_v"]')).toBeNull();
    expect(p.querySelectorAll('[data-req="drum.mains"]').length).toBe(1);
    expect(group.querySelector('[data-bind="conditions.t_ambient"]')).not.toBeNull();
    // The phases are one segmented choice, as the kind of supply is: one control for one kind of choice.
    const phases = [...group.querySelectorAll<HTMLInputElement>('[data-bind="conditions.mains_phases"]')];
    expect(phases.map((r) => [r.type, r.value, r.checked])).toEqual([
      ["radio", "1", true],
      ["radio", "3", false],
    ]);
    expect(group.querySelector("select")).toBeNull();
    // Three phases are beyond the requirement's range: the mains' own box, line to line, alone.
    const three = panel("mains", "3");
    expect(three.querySelector('[data-bind="conditions.mains_v"]')).not.toBeNull();
    expect(three.querySelector('[data-req="drum.mains"]')).toBeNull();
    // Off the mains: the kind, the Mains requirement and the air; no phases.
    const dc = panel("one-way");
    expect(dc.querySelector('[data-bind="conditions.mains_phases"]')).toBeNull();
    expect(dc.querySelector('.needs-supply [data-req="drum.mains"]')).not.toBeNull();
  });

  it("is no longer folded under the application's card, and not asked again in the budget's Modify", () => {
    expect(readFileSync("src/views/firstrun.ts", "utf8")).not.toContain("constraint");
    Object.assign(app.state, { step: DESIGN, devices: ["example"], application: "example", supply: "mains" });
    const door = document.createElement("div");
    door.innerHTML = budgetModify(null);
    expect(door.querySelector('input[name="supply-kind"]')).toBeNull();
    expect(door.querySelector('[data-bind="conditions.mains_v"]')).toBeNull();
    expect(door.querySelector(`[data-step="${REQUIREMENTS}"]`)).not.toBeNull();
  });
});
