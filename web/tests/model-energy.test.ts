// The houses of the energy products: the grid's line ends inside the frame, and no cable is laid
// through the house; the power station's case hides what is behind it.
import { describe, expect, it } from "vitest";
import { buildScene, routeOf } from "../src/model/scene";
import type { SceneInput, SceneModel } from "../src/model/scene";
import { lifted } from "../src/model/model3";
import type { V3 } from "../src/model/build";

const unit = (product: string): SceneInput => ({
  product,
  motor: null,
  board: {
    stages: [
      { id: "input" },
      { id: "solar", switches: 2, magnet: "choke", inlet: 2 },
      { id: "link" },
      { id: "inverter", switches: 4, magnet: "filter" },
    ],
    caps: 4,
    pkg: "to247",
    positions: 1,
    sink: true,
    aux: true,
    out: { ways: 3, words: "L N PE" },
    inputGroup: "pack_in",
  },
  energy: { modules: 15, kwh: 10, chargers: 0, solar: true, grid: true },
  doors: ["solar", "pack", "inverter", "aux", "control"],
});

/** A point's place in the iso view: its right and its up (signs as the camera's do not matter). */
const view = (p: V3): [number, number] => [p[1] - p[0], 2 * p[2] - p[0] - p[1]];

/** The view's extent of a group's drawn points. */
function extentOf(s: SceneModel, group: string): [number, number, number, number] {
  const pts = (s.built.bounds.get(group)?.ext ?? []).map(view);
  return [
    Math.min(...pts.map((p) => p[0])),
    Math.max(...pts.map((p) => p[0])),
    Math.min(...pts.map((p) => p[1])),
    Math.max(...pts.map((p) => p[1])),
  ];
}

/** The houses' walls, in the product's own frame: x, y and z from and to. */
const HOUSES: Record<string, [V3, V3]> = {
  home_battery: [
    [0, 0, 0],
    [9000, 7000, 3000],
  ],
  // Drawn turned a quarter: its 8 m front runs along y, its 6.5 m depth along x.
  string_inverter: [
    [0, 0, 0],
    [6500, 8000, 3000],
  ],
};

const inside = (p: V3, [lo, hi]: [V3, V3]): boolean => p.every((v, k) => v > lo[k] + 1 && v < hi[k] - 1);

describe("the houses of the energy products", () => {
  it("ends the grid's line inside the frame: a buried feed to a pedestal, no pole off the edge", () => {
    for (const product of ["home_battery", "string_inverter"]) {
      const s = buildScene(unit(product));
      const [vl, vr, vd, vu] = extentOf(s, "view");
      const [gl, gr, gd, gu] = extentOf(s, "grid");
      expect(gl, product).toBeGreaterThanOrEqual(vl);
      expect(gr, product).toBeLessThanOrEqual(vr);
      expect(gd, product).toBeGreaterThanOrEqual(vd);
      expect(gu, product).toBeLessThanOrEqual(vu);
      // Nothing of the grid stands above the house's eaves: no pole, no overhead line.
      expect(s.built.bounds.get("grid")!.max[2], product).toBeLessThan(3000);
    }
  });

  it("lays no cable through the house, the board in its box or lifted out", () => {
    for (const product of Object.keys(HOUSES)) {
      const s = buildScene(unit(product));
      expect(s.cables.length).toBeGreaterThan(0);
      for (const c of s.cables)
        for (const k of [0, 1]) {
          const run = routeOf(lifted(c.a, s.lift, k), c.z);
          for (let i = 1; i < run.length; i++)
            for (let t = 0; t <= 1; t += 0.05) {
              const p = run[i - 1].map((v, j) => v + (run[i][j] - v) * t) as V3;
              expect(inside(p, HOUSES[product]), `${product} ${c.door} at ${p.map(Math.round).join(",")}`).toBe(false);
            }
        }
    }
  });

  it("gives the power station an opaque case", () => {
    const s = buildScene(unit("power_station"));
    expect(s.built.solids.some((x) => x.group === "veil")).toBe(true);
    expect(s.built.solids.some((x) => x.group === "glass")).toBe(false);
  });
});
