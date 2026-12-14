// A rail's power stage of chosen parts, as the page keeps it and as the engine is asked for it.
import { describe, expect, it } from "vitest";
import { suppliesInDesign } from "../src/link";
import { diodeMissing, freshRailOwn, railOwnOf, stageAsked } from "../src/supplyown";

describe("a rail's power stage of chosen parts", () => {
  it("asks nothing for the integrated converter, and leaves a part not chosen to the one proposed", () => {
    const own = freshRailOwn();
    expect(suppliesInDesign({}, undefined, own)).toEqual({});
    own.parts.gate_rail.build = "diode";
    expect(suppliesInDesign({}, undefined, own)).toEqual({ supplies: { gate_rail: { build: "diode" } } });
    own.parts.gate_rail.switch = "my-switch";
    expect(stageAsked(own.parts.gate_rail)).toEqual({ build: "diode", switch: "my-switch" });
  });

  it("sends a diode's figures only once whole, and a second MOSFET only to the synchronous build", () => {
    const own = freshRailOwn();
    const p = own.parts.flyback;
    Object.assign(p, { build: "diode", diodeOwn: true, rectifier: "my-low-side" });
    Object.assign(p.diode, { v_rated: "100", i_rated: "2", v_f: "0.5" });
    expect(diodeMissing(p.diode)).toBe("its junction-to-case resistance");
    expect(stageAsked(p)).toEqual({ build: "diode" });
    p.diode.rth_jc = "8";
    expect(stageAsked(p)).toEqual({ build: "diode", rectifier: { v_rated: 100, i_rated: 2, v_f: 0.5, rth_jc: 8 } });
    p.build = "sync";
    expect(stageAsked(p)).toEqual({ build: "sync", rectifier: "my-low-side" });
  });

  it("gives way to another circuit taken for the rail", () => {
    const own = freshRailOwn();
    own.parts.flyback.build = "sync";
    expect(suppliesInDesign({ flyback: "active_clamp" }, undefined, own)).toEqual({
      supplies: { flyback: { way: "active_clamp" } },
    });
  });

  it("is kept across a reload, and anything unknown kept is dropped", () => {
    const own = freshRailOwn();
    Object.assign(own.parts.rail_5, { build: "sync", switch: "a", rectifier: "b" });
    expect(railOwnOf(JSON.parse(JSON.stringify(own)))).toEqual(own);
    expect(railOwnOf({ parts: { rail_5: { build: "other", switch: 3 } } })).toEqual(freshRailOwn());
  });
});
