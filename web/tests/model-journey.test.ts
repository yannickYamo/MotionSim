// @vitest-environment happy-dom
// The model on the journey: drawn from the application's press at product level, before any
// figure; kept through what it must do and the design; its doors the design's six blocks.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it } from "vitest";
import type { Setup } from "../src/api";
import { buildScene } from "../src/model/scene";
import type { SceneInput } from "../src/model/scene";
import { asBlocks, blockStates } from "../src/model/blockmap";
import { shapeNow, wanted } from "../src/model/input";
import { initial } from "../src/state";
import { APPLICATION, DESIGN, DEVICE, MOTOR, REQUIREMENTS, RESULTS } from "../src/steps";
import { app, ui } from "../src/store";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;

const drive: SceneInput = {
  product: "wash-machine",
  motor: { kind: "pmsm", magnets: "surface", poles: 48, outrunner: false },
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
};

beforeEach(() => {
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  Object.assign(ui, { firstPick: "", tiles: false });
});

describe("the model's doors", () => {
  it("are the design's blocks in their set order, each lighting the parts it is made of", () => {
    const s = asBlocks(buildScene(drive));
    expect(s.doors).toEqual(["budget", "switch", "motor", "supply", "controller", "control"]);
    // The supply is the control supply alone; the source (the battery, the mains) is the budget's,
    // the DC link the switch's.
    const parts = buildScene(drive).doorGroups;
    expect(s.doorGroups.supply).toEqual(parts.aux);
    expect(s.doorGroups.budget).toEqual(expect.arrayContaining(parts.source));
    for (const g of [...parts.inverter, ...parts.link]) expect(s.groupDoor[g]).toBe("switch");
  });

  it("say each block's state as the worst of its parts', with that part's reason", () => {
    const states = blockStates({
      source: { level: "ok", why: "" },
      aux: { level: "caution", why: "ripple near its limit" },
      link: { level: "fail", why: "contactor too small" },
      inverter: { level: "ok", why: "" },
    });
    // The DC link is judged where its door says it, the power budget's (budgetRow), not the switch's.
    expect(states.budget).toEqual({ level: "fail", why: "contactor too small" });
    expect(states.supply).toEqual({ level: "caution", why: "ripple near its limit" });
    expect(states.switch.level).toBe("ok");
    expect(states.motor).toBeUndefined();
  });
});

describe("the model on the walk", () => {
  it("is drawn at product level from the application's press, before any figure", () => {
    app.state.step = APPLICATION;
    ui.tiles = true;
    expect(wanted()).toBe(false);
    ui.tiles = false;
    ui.firstPick = "example";
    expect(wanted()).toBe(true);
    expect(shapeNow()).toBe("product");
  });

  it("stays through what it must do, the design and the answer, and fills in as the design takes shape", () => {
    app.state.devices = ["example"];
    const seen: [number, boolean, string][] = [REQUIREMENTS, DESIGN, DEVICE, MOTOR, RESULTS].map((k) => {
      app.state.step = k;
      return [k, wanted(), shapeNow()];
    });
    expect(seen).toEqual([
      [REQUIREMENTS, true, "duty"],
      [DESIGN, true, "design"],
      [DEVICE, false, "design"],
      [MOTOR, false, "design"],
      [RESULTS, true, "design"],
    ]);
  });
});
