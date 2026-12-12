// The energy products modelled in Blender (tools/model3d): each names its model and the group
// every part is lit as, the file holds those parts, the board and the cables stand on the points
// the model names, and the swap puts the model where the product stands it, without the parts the
// unit has none of.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { buildScene } from "../src/model/scene";
import type { SceneInput } from "../src/model/scene";
import { swap } from "../src/model/modelled";
import type { Part } from "../src/model/modelled";
import { HOME_BATTERY } from "../src/model/assets/home-battery";
import { SOLAR_HOME } from "../src/model/assets/solar-home";
import { SITE_UNIT } from "../src/model/assets/site-unit";
import { POWER_STATION } from "../src/model/assets/power-station";

const unit = (product: string, energy: Partial<SceneInput["energy"]> = {}): SceneInput => ({
  product,
  motor: null,
  board: {
    stages: [
      { id: "input" },
      { id: "solar", switches: 2, magnet: "choke", inlet: 2 },
      { id: "charger", switches: 2, inlet: 2 },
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
  energy: { modules: 12, kwh: 10, chargers: 2, solar: true, grid: true, ...energy },
  doors: ["solar", "pack", "charger", "inverter", "aux", "control"],
});

/** Each modelled product's file. */
const MODELS: Record<string, string> = {
  home_battery: "home-battery",
  string_inverter: "solar-home",
  unit: "site-unit",
  power_station: "power-station",
};

/** The named nodes under a model file's root that hold a mesh, and the file's size. */
function partsOf(id: string): { size: number; meshed: Set<string> } {
  const file = readFileSync(`src/model/assets/${id}.glb`);
  expect(file.toString("latin1", 0, 4)).toBe("glTF");
  const json = JSON.parse(file.toString("utf8", 20, 20 + file.readUInt32LE(12))) as {
    scenes: { nodes: number[] }[];
    nodes: { name: string; children?: number[]; mesh?: number }[];
  };
  const root = json.nodes[json.scenes[0].nodes[0]];
  const kids = (root.children ?? []).map((i) => json.nodes[i]);
  const holds = (n: (typeof kids)[number]): boolean =>
    n.mesh !== undefined || (n.children ?? []).some((i) => holds(json.nodes[i]));
  return { size: file.length, meshed: new Set(kids.filter(holds).map((n) => n.name)) };
}

const ends = (product: string, energy: Partial<SceneInput["energy"]> = {}) =>
  buildScene(unit(product, energy)).cables.map((c) => c.z);

/** A part of a model as the swap takes it: one line and one face at `at` along x. */
const part = (name: string, at: number): Part => ({
  name,
  lines: { sil: [at, 0, 0, at + 10, 0, 0], edge: [], fine: [] },
  faces: [{ pos: new Float32Array([at, 0, 0, at + 10, 0, 0, at, 10, 0]), index: new Uint32Array([0, 1, 2]) }],
});

describe("the energy products' models", () => {
  it("names a model whose file holds every part it maps or leaves out, under 400 KB", () => {
    for (const [product, id] of Object.entries(MODELS)) {
      const spec = buildScene(unit(product, { solar: false, chargers: 0 })).modelled!;
      expect(spec.id, product).toBe(id);
      const { size, meshed } = partsOf(id);
      expect(size, product).toBeLessThan(400_000);
      for (const name of [...Object.keys(spec.groups), ...(spec.without ?? [])])
        expect(meshed.has(name), `${product} ${name}`).toBe(true);
    }
  });

  it("lights the case and the battery by the groups the doors hold", () => {
    for (const product of Object.keys(MODELS)) {
      const s = buildScene(unit(product));
      const groups = new Set(Object.values(s.modelled!.groups));
      expect(groups.has("shell"), product).toBe(true);
      expect(groups.has("pack"), product).toBe(true);
      expect(s.doorGroups.pack, product).toContain("pack");
    }
  });
});

describe("the home battery's model", () => {
  it("ends the cables on the points it names, the array's on its isolator", () => {
    expect(ends("home_battery")).toContainEqual(HOME_BATTERY.battery_terminal);
    expect(ends("home_battery")).toContainEqual(HOME_BATTERY.solar_terminal);
    expect(ends("home_battery", { solar: false })).not.toContainEqual(HOME_BATTERY.solar_terminal);
  });

  it("lights its finned back with the inverter, its isolator with the array, or leaves it out", () => {
    const s = buildScene(unit("home_battery"));
    expect(s.doorGroups.inverter).toContain("inverter_sink");
    expect(s.doorGroups.solar).toContain("solar_array");
    expect(s.modelled!.without).toEqual([]);
    expect(buildScene(unit("home_battery", { solar: false })).modelled!.without).toEqual(["solar_feed"]);
  });

  it("frames the section it is, in place of the whole house drawn by hand, and leaves none of that", () => {
    const s = buildScene(unit("home_battery", { solar: false }));
    expect(s.built.bounds.get("view")!.max[0]).toBe(9000);
    swap(s, [part("wall", 6000), part("solar_feed", 8000)]);
    const view = s.built.bounds.get("view")!;
    expect(view.min).toEqual(HOME_BATTERY.view_low);
    expect(view.max).toEqual(HOME_BATTERY.view_high);
    expect(s.built.bounds.get("shell")!.min[0]).toBe(6000);
    expect(s.built.bounds.has("solar_array")).toBe(false);
    expect(s.built.solids.filter((x) => x.kind === "mesh").map((m) => m.group)).toEqual(["shell"]);
  });
});

describe("the solar inverter's house's model", () => {
  it("stands its box where the house's own is, turned a quarter round with the house", () => {
    expect(SOLAR_HOME.inverter_box).toEqual([6500, 8000 - 4700, 1000]);
    expect(ends("string_inverter")).toContainEqual(SOLAR_HOME.battery_terminal);
    expect(ends("string_inverter")).toContainEqual(SOLAR_HOME.solar_terminal);
  });

  it("lights its modules and their feed with the array, or leaves them out", () => {
    const s = buildScene(unit("string_inverter"));
    expect(s.modelled!.groups).toMatchObject({ array: "solar_array", solar_feed: "solar_array" });
    expect(s.doorGroups.solar).toContain("solar_array");
    expect(s.doorGroups.inverter).toContain("inverter_sink");
    expect(buildScene(unit("string_inverter", { solar: false })).modelled!.without).toEqual(["array", "solar_feed"]);
  });
});

describe("the site unit's model", () => {
  it("stands after the battery cabinets, with a post a charger", () => {
    for (const [kwh, chargers] of [
      [90, 0],
      [410, 2],
      [300, 4],
    ]) {
      const s = buildScene(unit("unit", { kwh, chargers }));
      const px = Math.ceil(kwh / 100) * 1300;
      expect(s.modelled!.at).toEqual([px, 0, 0]);
      expect(s.modelled!.without).toHaveLength(4 - chargers);
      const posts = s.cables.filter((c) => c.door === "charger").map((c) => c.z);
      expect(posts).toHaveLength(chargers);
      posts.forEach((z, k) => expect(z[0]).toBe(px + SITE_UNIT[`charger_terminal_${k + 1}`][0]));
    }
    expect(buildScene(unit("unit")).doorGroups.charger).toContain("charger_post");
  });

  it("is moved to where the product stands it, without the posts left out, under its groups", () => {
    const s = buildScene(unit("unit", { kwh: 190, chargers: 1 }));
    swap(s, [part("racks", 0), part("charger_post_1", 100), part("charger_post_3", 200)]);
    const px = 2 * 1300;
    expect(s.built.lines.get("pack|0|sil")!.xyz.slice(0, 6)).toEqual([px, 0, 0, px + 10, 0, 0]);
    expect(s.built.lines.get("charger_post|0|sil")!.xyz).toHaveLength(6);
    const meshes = s.built.solids.filter((x) => x.kind === "mesh");
    expect(meshes.map((m) => m.group)).toEqual(["pack", "charger_post"]);
    expect(meshes[0].kind === "mesh" && [...meshes[0].pos.slice(0, 3)]).toEqual([px, 0, 0]);
    expect(s.built.bounds.get("charger_post")!.min[0]).toBe(px + 100);
  });
});

describe("the power station's model", () => {
  it("stands its board on the anchor it names and ends the cables on its points", () => {
    const s = buildScene(unit("power_station"));
    expect(s.board.origin[2]).toBeCloseTo(POWER_STATION.board_anchor[2], 0);
    expect(ends("power_station")).toContainEqual(POWER_STATION.pack_terminal);
    expect(ends("power_station")).toContainEqual(POWER_STATION.solar_terminal);
  });

  it("lights its folding panel with the array, or leaves it out", () => {
    expect(buildScene(unit("power_station")).doorGroups.solar).toContain("solar_array");
    expect(buildScene(unit("power_station")).modelled!.without).toEqual([]);
    expect(buildScene(unit("power_station", { solar: false })).modelled!.without).toEqual(["folding_panel"]);
  });
});
