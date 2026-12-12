// @vitest-environment happy-dom
// The other side of motiontrace.test.ts: opened with ?trace, the audit's reader is there, so the
// check that it is absent without it can fail.
import { describe, expect, it } from "vitest";

describe("the motion trace", () => {
  it("is registered on a page opened with ?trace, and reads nothing drawn before a model", async () => {
    window.history.replaceState(null, "", "/?trace");
    await import("../src/model/view");
    const trace = (window as unknown as { motionTrace: () => { model: unknown } }).motionTrace;
    expect(trace().model).toBeNull();
  });
});
