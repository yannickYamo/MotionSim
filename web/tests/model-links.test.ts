// The open door's In and Out chips drawn as links on the drawing: for every preloaded application
// and the board path (their scenes and chips as the app builds them, tests/fixtures/links-scenes
// .json), each chip has a link, it runs from the giver's part to the taker's, and no run ends in
// empty space. The motor's links run along its cable as the harness is laid.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import type { V3 } from "../src/model/build";
import { routeOf } from "../src/model/scene";
import { blockScene } from "../src/model/blockmap";
import type { SceneInput, SceneModel } from "../src/model/scene";
import { blockGroups } from "../src/model/focus";
import type { BlockId } from "../src/model/focus";
import { linkOf, linksOf } from "../src/model/links3";
import type { Chip } from "../src/model/links3";

const fixture = JSON.parse(readFileSync("tests/fixtures/links-scenes.json", "utf8")) as Record<
  string,
  { input: SceneInput; chips: Chip[] }
>;

/** Whether a point lies on one of these groups' parts: their boxes, with the gland's few
 *  millimetres a cable lands on over a motor (the air conditioner's compressor, 2 mm). */
function onPart(s: SceneModel, groups: string[], p: V3, slack = 2.5): boolean {
  return groups.some((g) => {
    const b = s.built.bounds.get(g);
    return !!b && [0, 1, 2].every((k) => p[k] >= b.min[k] - slack && p[k] <= b.max[k] + slack);
  });
}

const APPS = [
  "example",
  "example-mosfet",
  "example-mosfet-40v",
  "example-mosfet-80v",
  "example-gan",
  "example-sic",
  "example-sic-module",
  "unit",
  "home_battery",
  "string_inverter",
  "power_station",
  "board",
];

/** The power products: their design is led by their circuit, and their picture draws no links. */
const UNITS = ["unit", "home_battery", "string_inverter", "power_station"];
const LINKED = APPS.filter((a) => !UNITS.includes(a));

describe("each chip of a door is a link on the drawing", () => {
  it("has every preloaded application and the board path, each with its chips", () => {
    expect(Object.keys(fixture).sort()).toEqual([...APPS].sort());
    for (const a of LINKED) expect(fixture[a].chips.length, a).toBeGreaterThan(3);
    for (const a of UNITS) expect(fixture[a].chips, a).toEqual([]);
  });

  for (const app of LINKED) {
    it(`lands each of ${app}'s links on the parts its chip names, and nowhere else`, () => {
      const { input, chips } = fixture[app];
      const s = blockScene(input);
      const all = (id: BlockId) => blockGroups(s, id);
      for (const chip of chips) {
        const said = `${app} ${chip.block} ${chip.way} ${chip.other}`;
        const link = linkOf(s, chip);
        // A block with no part on this product (a unit's motor) has no link; every other has one.
        if (!all(chip.other).length || !all(chip.block).length) {
          expect(link, said).toBeNull();
          continue;
        }
        expect(link, said).not.toBeNull();
        const [from, to] = chip.way === "in" ? [chip.other, chip.block] : [chip.block, chip.other];
        expect([link!.from, link!.to], said).toEqual([from, to]);
        const main = link!.runs[0].pts;
        expect(onPart(s, all(from), main[0]), `${said}: starts on the ${from}'s part`).toBe(true);
        expect(onPart(s, all(to), main[main.length - 1]), `${said}: ends on the ${to}'s part`).toBe(true);
        // Every run's two ends are on a part of the two blocks or the board it runs over.
        const near = [...all(from), ...all(to), ...s.boardGroups];
        for (const r of link!.runs) {
          expect(r.pts.length, said).toBeGreaterThan(1);
          for (const end of [r.pts[0], r.pts[r.pts.length - 1]]) expect(onPart(s, near, end), said).toBe(true);
        }
        // Its figure is written at the other block's end.
        expect(link!.far, said).toEqual(chip.way === "in" ? main[0] : main[main.length - 1]);
        expect(link!.said).toBe(chip.said);
      }
    });
  }

  it("runs a link to the motor along its cable, to each motor's terminal box", () => {
    const { input } = fixture["example-mosfet"];
    const s = blockScene(input);
    const link = linkOf(s, { block: "switch", other: "motor", way: "out", said: "20 kHz" })!;
    const cables = s.cables.filter((c) => c.door === "motor");
    expect(link.runs).toHaveLength(cables.length);
    cables.forEach((c, i) => {
      const lead = routeOf(c.a, c.z);
      expect(link.runs[i].pts.slice(-lead.length)).toEqual(lead);
      expect(link.runs[i].head).toBe(true);
    });
  });

  it("follows the board's nets where one joins the two parts: the bus from the input by the DC link", () => {
    const { input } = fixture.example;
    const s = blockScene(input);
    const link = linkOf(s, { block: "switch", other: "budget", way: "in", said: "48 V" })!;
    const bus = s.nets.find((n) => n.kind === "power")!.points;
    expect(link.runs[0].pts).toEqual(bus);
  });

  it("draws an In arriving at the open block and an Out leaving it", () => {
    const s = blockScene(fixture["example-mosfet"].input);
    const into = linkOf(s, { block: "switch", other: "budget", way: "in", said: "" })!;
    const out = linkOf(s, { block: "switch", other: "supply", way: "out", said: "" })!;
    const sw = blockGroups(s, "switch");
    expect(onPart(s, sw, into.runs[0].pts.at(-1)!)).toBe(true);
    expect(onPart(s, sw, out.runs[0].pts[0])).toBe(true);
    expect(into.runs[0].head && out.runs[0].head).toBe(true);
  });

  it("says what each chip says: the figure, the way and the other block", () => {
    const s = blockScene(fixture["example-mosfet"].input);
    const said = linksOf(s, [
      { block: "switch", other: "motor", way: "out", said: "20 kHz" },
      { block: "switch", other: "control", way: "out", said: "20 kHz" },
      { block: "switch", other: "budget", way: "in", said: "48 V, 33.1 A" },
    ]).map((l) => l.said);
    expect(said).toContain("20 kHz → motor");
    expect(said).toContain("20 kHz → control");
    expect(said).toContain("48 V, 33.1 A ← budget");
  });
});
