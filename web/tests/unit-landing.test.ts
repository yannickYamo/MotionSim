// @vitest-environment happy-dom
// A unit's design lands with its block open lit on the drawing, as a drive's does: the sweep found
// the energy units' design with nothing lit (the "rail jumps to the design with no part" check).
import { describe, expect, it, vi } from "vitest";

const lit = vi.fn();
vi.mock("../src/unit/stage", () => ({ renderUnitStage: () => true }));
vi.mock("../src/model/view", async (real) => ({
  ...(await real<typeof import("../src/model/view")>()),
  renderModel: () => {},
}));
vi.mock("../src/views/design", async (real) => ({
  ...(await real<typeof import("../src/views/design")>()),
  lightOpen: () => lit(),
}));
vi.mock("../src/views/rail", async (real) => ({
  ...(await real<typeof import("../src/views/rail")>()),
  renderBarStatus: () => {},
}));

const { renderStage } = await import("../src/views/stage");

describe("a unit's stage drawn", () => {
  it("lights the block open, as a drive's stage does", () => {
    renderStage();
    expect(lit).toHaveBeenCalledTimes(1);
  });
});
