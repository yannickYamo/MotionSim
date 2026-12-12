// @vitest-environment happy-dom
// The drawing's "Set it up" opens the block a door is set up in, lit on the design. A door with no
// block of its own offers no such press, and the drawing never presses the rail's Design station
// (the 7c walk's "the rail jumps to the design with no part").
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { asBlocks } from "../src/model/blockmap";
import type { BoardInput } from "../src/model/board";
import { chromeMarkup } from "../src/model/chrome";
import { buildScene } from "../src/model/scene";
import type { SceneInput } from "../src/model/scene";
import { blockOfModelDoor } from "../src/views/doors";

const board: BoardInput = {
  stages: [{ id: "source" }, { id: "link" }, { id: "inverter", switches: 6 }],
  caps: 4,
  pkg: "to247",
  positions: 1,
  sink: true,
  aux: true,
  out: { ways: 3, words: "U V W" },
  inputGroup: "source_in",
};
const DRIVES = ["wash-machine", "robot", "hammer", "drone", "vacuum-cleaner", "air-conditioning", "car"];
const drive = (product: string): SceneInput => ({
  product,
  motor: { kind: "pmsm", magnets: "surface", poles: 8, outrunner: product === "drone" },
  board,
  doors: ["source", "link", "inverter", "aux", "control", "motor"],
});
const UNIT_DOORS = ["solar", "boost", "charger", "pack", "inverter", "aux", "control"];

describe("the drawing's Set it up", () => {
  it("has a block for every door of every drive, as the page draws them (by block)", () => {
    for (const p of DRIVES) {
      const s = asBlocks(buildScene(drive(p)));
      expect(s.doors.length, p).toBeGreaterThan(0);
      for (const d of s.doors) expect(blockOfModelDoor(d, false), `${p} ${d}`).not.toBeNull();
    }
  });

  it("has a block for every stage door of the units", () => {
    for (const d of UNIT_DOORS) expect(blockOfModelDoor(d, true), d).not.toBeNull();
  });

  it("answers no block for a door it does not know, and then offers no press", () => {
    expect(blockOfModelDoor("nothing", false)).toBeNull();
    expect(blockOfModelDoor("nothing", true)).toBeNull();
    const html = chromeMarkup({
      level: "stage",
      door: "nothing",
      product: "Washing machine",
      doors: ["nothing"],
      states: {},
      shape: "design",
      hasSchematic: false,
      canSetUp: false,
      onBoard: true,
      unit: false,
      places: [],
    });
    expect(html).not.toContain("data-model-setup");
  });

  it("never presses the rail's stations from the drawing", () => {
    expect(readFileSync("src/model/view.ts", "utf8")).not.toMatch(/data-station/);
  });
});
