import { describe, expect, it } from "vitest";
import { readout } from "../src/views/html";

describe("a key figure still being worked out", () => {
  it("says so to a screen reader and to anything waiting on the page, and a figure in hand does not", () => {
    const working = readout("Load margin", "…", "finding the load it carries", "working");
    expect(working).toContain('aria-busy="true"');
    expect(readout("Load margin", "3.77×", "limit: the motor's current limit")).not.toContain("aria-busy");
    expect(readout("Load margin", "under 1×", "no load of this kind passes", "fail")).not.toContain("aria-busy");
  });
});
