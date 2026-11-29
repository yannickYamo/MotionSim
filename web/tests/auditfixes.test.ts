// What a UX audit found and the rule that now holds for each: a long finding still opens, a
// figure of the design is not sent to the part's form, and a load put back stays the user's.
import { describe, expect, it } from "vitest";
import { loadBack } from "../src/follow";
import type { State } from "../src/state";
import { OF_THE_DESIGN, splitFinding } from "../src/views/html";

describe("a finding as one line and the rest", () => {
  it("turns at its first colon where that is within a line", () => {
    expect(splitFinding("Peak current 25 A is above the 20 A rating: use a larger part")).toEqual([
      "Peak current 25 A is above the 20 A rating",
      "use a larger part",
    ]);
  });
  it("cuts a sentence that turns too late at its last comma within the line, so it still opens", () => {
    const long =
      "As the other switch of the leg turns on, its edge lifts this gate to about 5.2 V through the 47 Ω it is " +
      "held off by, against a threshold of 3 V at 25 °C that falls as the junction heats: the leg could conduct";
    const [line, rest] = splitFinding(long);
    expect(line.length).toBeLessThanOrEqual(140);
    expect(rest).toContain("the leg could conduct");
    expect(`${line}, ${rest}`).toBe(long);
  });
  it("leaves a short sentence with no turn whole", () => {
    expect(splitFinding("Any link capacitor holds that much")).toEqual(["Any link capacitor holds that much", ""]);
  });
});

describe("the box a check points at", () => {
  it("is on the supply step for the figures that are the design's own", () => {
    for (const field of ["f_sw", "t_dead", "l_loop", "v_drive_off", "rth_sink"])
      expect(OF_THE_DESIGN.has(field)).toBe(true);
    expect(OF_THE_DESIGN.has("q_rr")).toBe(false);
  });
});

describe("the load put back with the figures that moved", () => {
  const was = { kind: "joint", figures: { mass: 1 }, segments: [], phases: null, inertiaOwn: true };
  it("goes back where it was and is the user's own from then on", () => {
    const state = { loadKind: "drone", load: {}, segments: [1], phases: [], inertiaOwn: false, loadPicked: "" };
    expect(loadBack(state as unknown as State, was as never)).toBe(true);
    expect(state.loadKind).toBe("joint");
    expect(state.loadPicked).toBe("joint");
    expect(state.inertiaOwn).toBe(true);
  });
  it("moves nothing where the load did not change, or none was kept", () => {
    const state = { loadKind: "joint", loadPicked: "" } as unknown as State;
    expect(loadBack(state, was as never)).toBe(false);
    expect(loadBack(state, undefined)).toBe(false);
  });
});
