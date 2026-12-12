// @vitest-environment happy-dom
// The motion trace is the audit's alone: a page opened without ?trace registers nothing on the
// window, so no visitor can reach it or pay for it.
import { describe, expect, it } from "vitest";

describe("the motion trace", () => {
  it("is not registered on a page opened without ?trace", async () => {
    window.history.replaceState(null, "", "/?x=1");
    await import("../src/model/view");
    expect("motionTrace" in window).toBe(false);
  });
});
