// A browser that kept nothing, opening on a session that holds a design with a part, stands on the
// design; a tab with its own step, or a session with no part, stays where it is.
import { describe, expect, it } from "vitest";
import { arrivalFor } from "../src/arrive";
import { APPLICATION, DESIGN, RESULTS } from "../src/steps";

const shared = { devices: ["example-mosfet"], step: APPLICATION, reached: APPLICATION, visited: [APPLICATION] };

describe("where a tab that kept nothing opens", () => {
  it("opens on the design the session holds", () => {
    expect(arrivalFor(true, shared)).toEqual({ step: DESIGN, reached: DESIGN, visited: [0, 1, 2] });
  });
  it("keeps a tab's own step, a session with no part, and a step past the design", () => {
    expect(arrivalFor(false, shared)).toBeNull();
    expect(arrivalFor(true, { ...shared, devices: [] })).toBeNull();
    expect(arrivalFor(true, { ...shared, step: RESULTS, reached: RESULTS })).toBeNull();
  });
});
