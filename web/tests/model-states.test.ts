import { describe, expect, it } from "vitest";
import { FILL, inkOf } from "../src/model/palette";

describe("the verdict on the product", () => {
  it("draws a part that passes in the pass colour, one in caution in amber, one ruled out in red", () => {
    expect(inkOf("inverter", "ok")).toBe("#9bd67b");
    expect(inkOf("inverter", "caution")).toBe("#ffc53d");
    expect(inkOf("inverter", "fail")).toBe("#ff6b6b");
    // Only a part that needs a change or is ruled out is tinted through; a green body read as a
    // verdict on its own, so a passing part keeps the neutral fill.
    expect(FILL.ok).toBe(FILL.rest);
    expect(FILL.caution).not.toBe(FILL.rest);
    expect(FILL.fail).not.toBe(FILL.rest);
  });

  it("leaves a part not judged at rest", () => {
    expect(inkOf("inverter", null)).toBe(inkOf("inverter", "undecided"));
  });
});
