import { describe, expect, it } from "vitest";
import { buildScene } from "../src/model/scene";
import type { SceneInput } from "../src/model/scene";
import type { BoardInput } from "../src/model/board";
import { pkgClassOf } from "../src/model/packages";

const board = (over: Partial<BoardInput> = {}): BoardInput => ({
  stages: [{ id: "source" }, { id: "link" }, { id: "inverter", switches: 6 }],
  caps: 2,
  pkg: "module",
  positions: 6,
  sink: true,
  aux: true,
  out: { ways: 3, words: "U V W" },
  inputGroup: "source_in",
  ...over,
});

const drive = (product: string, over: Partial<SceneInput> = {}): SceneInput => ({
  product,
  motor: { kind: "pmsm", magnets: "surface", poles: 48, outrunner: false },
  board: board(),
  doors: ["source", "link", "inverter", "aux", "control", "motor"],
  ...over,
});

const lines = (s: ReturnType<typeof buildScene>, group: string) =>
  [...s.built.lines.values()].filter((l) => l.group === group).reduce((n, l) => n + l.xyz.length / 6, 0);

describe("the product model is built from the design", () => {
  it("draws the washing machine on its DC bus with no front end, and one die per switch", () => {
    const s = buildScene(drive("wash-machine"));
    expect(s.built.bounds.has("front_end")).toBe(false);
    expect(s.dies.inverter).toHaveLength(6);
    expect(s.doorGroups.source).toEqual(["source", "source_in"]);
  });

  it("draws a front end only when the path has one", () => {
    const stages = [
      { id: "source" },
      { id: "front_end", switches: 1, magnet: "choke" as const },
      { id: "link" },
      { id: "inverter", switches: 6 },
    ];
    const s = buildScene(drive("wash-machine", { board: board({ stages }) }));
    expect(s.built.bounds.has("front_end")).toBe(true);
  });

  it("draws the board at its real size where the product holds it, and lifts it out", () => {
    const s = buildScene(drive("hammer"));
    expect(s.board.scale).toBe(1);
    // The tool's power ring stands at the motor's rear, facing out of the tool.
    expect(s.board.facing).toBe("+y");
    expect(Math.hypot(...s.lift)).toBeGreaterThan(0);
  });

  it("joins the motor's cable to each motor: four on the quadcopter", () => {
    const s = buildScene(drive("drone", { motor: { kind: "bldc", magnets: "surface", poles: 14, outrunner: true } }));
    expect(s.cables.filter((c) => c.door === "motor")).toHaveLength(4);
  });

  it("draws the motor the design chose: a stepper's frame is not an induction motor's", () => {
    const step = buildScene(drive("robot", { motor: { kind: "stepper", magnets: "", poles: 50, outrunner: false } }));
    const ind = buildScene(drive("robot", { motor: { kind: "induction", magnets: "", poles: 4, outrunner: false } }));
    expect(lines(step, "motor")).not.toEqual(lines(ind, "motor"));
  });

  it("keeps the detail fine or to the closer levels: the parts' own lines are the fewer", () => {
    const s = buildScene(drive("wash-machine"));
    const count = (detail: boolean) =>
      [...s.built.lines.values()]
        .filter((l) => (l.lod > 0 || l.tier === "fine") === detail)
        .reduce((n, l) => n + l.xyz.length / 6, 0);
    expect(count(true)).toBeGreaterThan(count(false));
  });

  it("draws the house with its array, battery and meter for a home unit", () => {
    const s = buildScene({
      product: "home_battery",
      motor: null,
      board: board({
        stages: [
          { id: "input" },
          { id: "solar", switches: 2, magnet: "choke", inlet: 2 },
          { id: "link" },
          { id: "inverter", switches: 6, magnet: "filter" },
        ],
        inputGroup: "pack_in",
        pkg: "to247",
        positions: 1,
      }),
      energy: { modules: 15, kwh: 10, chargers: 0, solar: true, grid: true },
      doors: ["solar", "pack", "inverter", "control"],
    });
    expect(s.built.bounds.has("solar_array")).toBe(true);
    expect(s.doorGroups.solar).toContain("solar_array");
    expect(s.doorGroups.pack).toEqual(["pack", "pack_in"]);
    expect(s.cables.some((c) => c.door === "solar")).toBe(true);
  });
});

describe("the package comes from the part", () => {
  it("tells a module from discrete parts, and discrete parts by class", () => {
    expect(pkgClassOf({ technology: "Si IGBT", v_max: 600, i_nominal: 30, positions: 6 })).toBe("module");
    expect(pkgClassOf({ technology: "Si MOSFET", v_max: 40, i_nominal: 120, positions: 1 })).toBe("smd");
    expect(pkgClassOf({ technology: "GaN HEMT", v_max: 100, i_nominal: 40, positions: 1 })).toBe("smd");
    expect(pkgClassOf({ technology: "SiC MOSFET", v_max: 650, i_nominal: 20, positions: 1 })).toBe("to247");
    expect(pkgClassOf({ technology: "Si MOSFET", v_max: 250, i_nominal: 20, positions: 1 })).toBe("to220");
  });
});
