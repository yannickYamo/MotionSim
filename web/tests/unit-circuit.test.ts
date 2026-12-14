// @vitest-environment happy-dom
// A power product's design: its own blocks in the order its power flows, its circuit drawn from
// the stages its file has, closed in on the open block, and the kinds its battery and its array
// are chosen among, each judged in its place.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Setup } from "../src/api";
import { initial } from "../src/state";
import { app } from "../src/store";
import { unitCircuit } from "../src/unit/circuit";
import { forgetSources } from "../src/unit/sources";
import type { Sources } from "../src/unit/sources";
import type { UnitFile } from "../src/unit/types";
import { unitBlocks, unitRows } from "../src/views/unitblocks";
import { unitDoor, unitModify } from "../src/views/unitdoors";
import { cellChoice, moduleChoice } from "../src/views/unitkinds";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
const { units } = JSON.parse(readFileSync("tests/fixtures/products.json", "utf8")) as {
  units: Record<string, UnitFile>;
};

/** What the engine found of the sources, as the page is given it. */
const FOUND: Sources = {
  pack: {
    level: "ok",
    checks: [{ level: "ok", topic: "Giving", message: "the cells give the loads' 4 kW nearly empty" }],
    figures: { v_nominal: 205, v_full: 234, v_cut: 160, kwh: 9.52, milliohm: 102, cycles: 6000 },
    options: [
      { id: "lfp", v: 205, kwh: 9.52, level: "ok", why: "" },
      { id: "lto", v: 147, kwh: 6.65, level: "caution", why: "the cells sag under the loads" },
    ],
  },
  solar: {
    level: "fail",
    checks: [{ level: "fail", topic: "String", message: "a string of 15 stands at 814 V, above the bus" }],
    figures: { modules: 15, kw: 8.26, v_mp: 626, i_mp: 13.2, v_oc: 744, v_oc_cold: 814, t_cold: -10 },
    options: [{ id: "field_550", kw: 8.26, v_oc_cold: 814, level: "fail", why: "above the bus" }],
  },
};

const sent = vi.hoisted(() => ({ send: vi.fn() }));
vi.mock("../src/api/transport", async (original) => ({
  ...(await original<typeof import("../src/api/transport")>()),
  send: sent.send,
}));

const page = (html: string): HTMLElement => Object.assign(document.createElement("div"), { innerHTML: html });
const flush = () => new Promise((r) => setTimeout(r, 0));

function take(id: string): UnitFile {
  const unit = structuredClone(units[id]);
  Object.assign(app.state, { unit, application: id });
  return unit;
}

beforeEach(() => {
  app.setup = structuredClone(setup);
  app.state = initial(app.setup);
  forgetSources();
  sent.send.mockReset().mockResolvedValue(FOUND);
});

describe("a power product's blocks", () => {
  it("are its own, in the order its power flows, only those it has", () => {
    take("unit");
    expect(unitBlocks()).toEqual([
      "battery",
      "charger",
      "dcdc",
      "bus",
      "inverter",
      "output",
      "aux",
      "controller",
      "control",
    ]);
    take("home_battery");
    expect(unitBlocks()).toEqual(["solar", "battery", "dcdc", "bus", "inverter", "output", "controller", "control"]);
    app.state.unit!.boost = null;
    expect(unitBlocks()).not.toContain("dcdc");
    // With no stage between them the battery gives the bus itself.
    expect(unitRows().battery!.gives[0].to).toBe("bus");
  });

  it("gives each block a row whose chips lead to blocks the product has", () => {
    for (const id of Object.keys(units)) {
      take(id);
      const rows = unitRows();
      const has = unitBlocks();
      for (const block of has) {
        const row = rows[block]!;
        expect(row.said, `${id} ${block}`).not.toBe("");
        for (const t of row.takes) expect(has, `${id} ${block} takes`).toContain(t.from);
        for (const g of row.gives) expect(has, `${id} ${block} gives`).toContain(g.to);
      }
    }
  });

  it("opens each door on its own figures, its inputs under Modify", () => {
    const u = take("unit");
    expect(page(unitDoor("inverter")).textContent).toContain(`${u.output.rated_kva} kVA`);
    expect(page(unitDoor("charger")).querySelector('[data-parts-stage="charger"]')).not.toBeNull();
    expect(page(unitModify("output")).querySelector("#unit-load-kw")).not.toBeNull();
    expect(page(unitModify("battery")).querySelector("#unit-pack-series")).not.toBeNull();
    expect(page(unitModify("bus")).querySelector('input[name="boost"]')).not.toBeNull();
  });
});

describe("the circuit of a power product", () => {
  const drawn = (u: UnitFile, open = "") => page(unitCircuit(u, null, open));
  const blocks = (el: HTMLElement) => [...new Set([...el.querySelectorAll<HTMLElement>(".c-block")].map(blockOf))];
  const blockOf = (g: HTMLElement) => g.dataset.blockGo;

  it("draws the stages the file has, and no other", () => {
    expect(blocks(drawn(take("unit"))).sort()).toEqual(
      ["aux", "battery", "bus", "charger", "control", "controller", "dcdc", "inverter", "output"].sort(),
    );
    const home = take("home_battery");
    expect(blocks(drawn(home))).toContain("solar");
    expect(blocks(drawn(home))).not.toContain("aux");
    expect(blocks(drawn({ ...home, boost: null }))).not.toContain("dcdc");
    expect(blocks(drawn({ ...home, solar: null }))).not.toContain("solar");
  });

  it("draws the battery's stage as the way it is made, and the figures of the file on its wires", () => {
    const home = take("home_battery");
    const stage = (u: UnitFile) => drawn(u).querySelector('[data-block-go="dcdc"]')!;
    const boost = stage(home).innerHTML;
    const bridged = stage({ ...home, boost: { ...home.boost!, kind: "dab" } });
    expect(bridged.innerHTML).not.toBe(boost);
    expect(bridged.textContent).toContain("dual active bridge");
    const words = drawn(home).textContent;
    expect(words).toContain(`${home.boost!.v_bus} V bus`);
    expect(words).toContain("Home and grid");
    expect(drawn(take("unit")).textContent).toContain("AC outlets");
    // The bus resistor is drawn where the unit has one.
    const paths = (u: UnitFile) => drawn(u).querySelectorAll('[data-block-go="bus"] path').length;
    expect(paths(units.unit)).toBeGreaterThan(paths({ ...units.unit, pack: { ...units.unit.pack, absorber: "none" } }));
  });

  it("closes in on the block whose door is open, and on none shows the whole", () => {
    const home = take("home_battery");
    const zoom = (open: string) => drawn(home, open).querySelector<HTMLElement>(".c-zoom")!.style.transform;
    expect(zoom("")).toBe("translate(0px, 0px) scale(1)");
    const scale = (open: string) => Number(/scale\(([\d.]+)\)/.exec(zoom(open))![1]);
    expect(scale("output")).toBeGreaterThan(1.2);
    expect(zoom("output")).not.toBe(zoom("battery"));
    // No closer than keeps the block and what it meets on a wire whole: the bus meets them all.
    for (const open of ["solar", "battery", "dcdc", "bus", "inverter", "output", "controller", "control"]) {
      expect(scale(open), open).toBeGreaterThanOrEqual(1);
      expect(scale(open), open).toBeLessThanOrEqual(1.6);
    }
    expect(scale("bus")).toBeLessThan(scale("output"));
    const at = (open: string, cls: string) =>
      [...drawn(home, open).querySelectorAll<HTMLElement>(`.c-block${cls}`)].map(blockOf);
    expect(at("inverter", ".is-open")).toEqual(["inverter"]);
    // What it does not meet steps back; with no door open nothing does.
    expect([...new Set(at("inverter", ".is-dim"))].sort()).toEqual(["battery", "controller", "dcdc", "solar"]);
    expect(at("control", ".is-dim")).not.toContain("controller");
    expect(at("", ".is-dim")).toEqual([]);
    // The drawing is as tall as what the product has: no row kept for what hangs under the bus.
    const box = (u: UnitFile) => drawn(u).querySelector("svg")!.getAttribute("viewBox");
    expect([box(home), box(units.unit)]).toEqual(["0 0 760 310", "0 0 760 430"]);
    // By a transform alone, at once where motion is to be reduced.
    const css = readFileSync("src/unit/circuit.css", "utf8");
    expect(css).toMatch(/\.c-zoom \{[^}]*transition: transform 360ms/);
    expect(css).toMatch(
      /prefers-reduced-motion: reduce\) \{\s*\.unit-circuit \.c-zoom,\s*\.unit-circuit \.c-block \{\s*transition: none/,
    );
  });
  it("marks each block with its verdict once the answer has one, and none before", () => {
    const home = take("home_battery");
    expect(drawn(home).querySelector(".c-mark")).toBeNull();
    const toned = page(unitCircuit(home, null, "", { inverter: "ok", dcdc: "caution", bus: "fail", control: "" }));
    const mark = (id: string) => toned.querySelector(`[data-block-go="${id}"] .c-mark title`)?.textContent;
    expect([mark("inverter"), mark("dcdc"), mark("bus")]).toEqual(["passes", "needs a change", "ruled out"]);
    expect(toned.querySelector('[data-block-go="dcdc"]')!.classList.contains("is-caution")).toBe(true);
    // A block nothing judges carries no mark.
    expect(mark("control")).toBeUndefined();
    expect(mark("battery")).toBeUndefined();
  });
});

describe("the kinds a source is chosen among", () => {
  it("offers every kind of cell and every module, the one in the file chosen", () => {
    const home = take("home_battery");
    const cells = page(cellChoice(home));
    const ids = (el: HTMLElement) => [...el.querySelectorAll<HTMLInputElement>("input")].map((i) => i.value);
    expect(ids(cells)).toEqual(["lfp", "nmc", "nca", "lto", "na-ion", "li-ion"]);
    expect(cells.querySelector<HTMLInputElement>("input:checked")!.value).toBe("lfp");
    const modules = page(moduleChoice(home));
    expect(ids(modules)).toHaveLength(8);
    expect(modules.querySelector<HTMLInputElement>("input:checked")!.value).toBe("roof_400");
    for (const row of [...cells.querySelectorAll(".unit-kind"), ...modules.querySelectorAll(".unit-kind")])
      expect(row.querySelector(".kind-trait")!.textContent.length).toBeGreaterThan(20);
    expect(moduleChoice({ ...home, solar: null })).toBe("");
  });

  it("judges each kind in its place once the engine has, and the door with it", async () => {
    const home = take("home_battery");
    unitDoor("battery");
    expect(sent.send).toHaveBeenCalledWith("/api/unit/sources", home);
    await flush();
    const cells = page(cellChoice(home));
    const mark = (id: string) => cells.querySelector(`.unit-kind:has(input[value="${id}"]) .kind-mark`);
    expect(mark("lfp")).toBeNull();
    expect(mark("lto")!.textContent).toBe("Needs a change here");
    expect(mark("lto")!.getAttribute("title")).toBe("the cells sag under the loads");
    expect(page(moduleChoice(home)).querySelector(".kind-mark")!.textContent).toBe("Ruled out here");
    // The rows say the sources' own verdicts before the answer; the door, their figures.
    const rows = unitRows();
    expect(rows.battery!.stateWord).toBe("Holds on its own figures");
    expect(rows.solar!.tone).toBe("fail");
    expect(rows.solar!.why).toBe("A string of 15 stands at 814 V, above the bus.");
    expect(page(unitDoor("battery")).textContent).toContain("9.52 kWh");
    // Asked once for a unit as it stands.
    expect(sent.send).toHaveBeenCalledTimes(1);
  });

  it("holds each figure's place until the engine has it", () => {
    sent.send.mockReturnValue(new Promise(() => undefined));
    const home = take("home_battery");
    const door = page(unitDoor("battery"));
    expect(door.querySelectorAll(".unit-figures > div")).toHaveLength(4);
    expect(door.querySelector(".unit-checking")).not.toBeNull();
    expect(unitRows().battery!.stateWord).toBe("Checking its own figures");
    expect(page(unitDoor("solar")).querySelectorAll(".unit-figures > div")).toHaveLength(4);
    expect(home.solar).not.toBeNull();
  });
});
