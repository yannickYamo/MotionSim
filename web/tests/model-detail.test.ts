// The application drawings as a service manual draws them: every product's motor cut open with its
// stator, magnets and bearing; the products' own mechanisms; a weight for each tier of line.
import { describe, expect, it } from "vitest";
import { buildScene } from "../src/model/scene";
import type { SceneInput } from "../src/model/scene";
import { tierInk, weightOf } from "../src/model/palette";

const DRIVES = ["wash-machine", "robot", "hammer", "drone", "vacuum-cleaner", "air-conditioning", "car"];
const KINDS = [
  { kind: "pmsm", magnets: "surface", poles: 48, outrunner: false },
  { kind: "pmsm", magnets: "buried", poles: 8, outrunner: false },
  { kind: "bldc", magnets: "surface", poles: 14, outrunner: true },
  { kind: "induction", magnets: "", poles: 4, outrunner: false },
  { kind: "synrm", magnets: "", poles: 4, outrunner: false },
];

const drive = (product: string, motor = KINDS[0]): SceneInput => ({
  product,
  motor,
  board: {
    stages: [{ id: "source" }, { id: "link" }, { id: "inverter", switches: 6 }],
    caps: 2,
    pkg: "module",
    positions: 6,
    sink: true,
    aux: true,
    out: { ways: 3, words: "U V W" },
    inputGroup: "source_in",
  },
  doors: ["source", "link", "inverter", "aux", "control", "motor"],
});

const segs = (s: ReturnType<typeof buildScene>, group: string, tier: string) =>
  [...s.built.lines.values()]
    .filter((l) => l.group === group && l.tier === tier && l.lod === 0)
    .reduce((n, l) => n + l.xyz.length / 6, 0);

describe("the application drawings", () => {
  it("weighs the lines as a drawing does: outline heavy, edges firm, detail fine and quieter", () => {
    expect(weightOf("motor", 0, "sil")).toBeGreaterThan(weightOf("motor", 0, "edge"));
    expect(weightOf("motor", 0, "edge")).toBeGreaterThan(weightOf("motor", 0, "fine"));
    expect(tierInk("#ff714c", "fine")).not.toBe("#ff714c");
    expect(tierInk("#ff714c", "edge")).toBe("#ff714c");
  });

  it("cuts every kind of motor open on its face, in every product that has one", () => {
    for (const p of DRIVES)
      for (const m of KINDS) {
        const s = buildScene(drive(p, m));
        if (!s.built.bounds.has("motor")) continue;
        // Its teeth, coils, magnets or bearing: seen from the product's view, drawn fine.
        expect(segs(s, "motor", "fine"), `${p} ${m.kind}`).toBeGreaterThan(40);
      }
  });

  it("draws the mechanisms the product is known by: joint gears, washer suspension, car reduction", () => {
    expect(segs(buildScene(drive("robot")), "gear", "fine")).toBeGreaterThan(300);
    expect(segs(buildScene(drive("car")), "gear", "fine")).toBeGreaterThan(200);
    expect(segs(buildScene(drive("wash-machine")), "suspension", "fine")).toBeGreaterThan(100);
  });

  it("keeps the drawing light: no product draws more than 40,000 lines", () => {
    for (const p of DRIVES) {
      const s = buildScene(drive(p));
      const all = [...s.built.lines.values()].reduce((n, l) => n + l.xyz.length / 6, 0);
      expect(all, p).toBeLessThan(40000);
    }
  });
});
