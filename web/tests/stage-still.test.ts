// @vitest-environment happy-dom
// One stage that moves only for a door: a block's door opened takes the camera in on that block's
// part, and closing it returns the whole product to the pose it had. Nothing else moves the view:
// a chip hovered or focused, the door's links, an answer landing (a rebuild re-framing), a rebuild
// of the same product (pose kept exactly), the stage rendered again. The board neither lifts nor
// opens, and the schematic's morph runs only on a press.
import { readFileSync } from "node:fs";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import type { Setup } from "../src/api";
import { initial } from "../src/state";
import { DESIGN, RESULTS } from "../src/steps";
import { app } from "../src/store";
import { Camera3 } from "../src/model/camera3";
import { LiftTween } from "../src/model/model3";

const morph = { in: vi.fn(), out: vi.fn() };
vi.mock("../src/model/morph3", async (real) => ({
  ...(await real<typeof import("../src/model/morph3")>()),
  morphIn: (...a: unknown[]) => (morph.in(...a), Promise.resolve()),
  morphOut: (...a: unknown[]) => (morph.out(...a), Promise.resolve()),
}));

const view = await import("../src/model/view");
const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;

/** The drawing's camera as it stands, read off the flat drawing's root transform. */
const pose = () => document.querySelector("#model svg.model-canvas > g")?.getAttribute("transform") ?? "";
const settle = async () => {
  for (let i = 0; i < 6; i++) await new Promise((r) => setTimeout(r, 0));
};

describe("the design's stage moves only for a door", () => {
  let go: ReturnType<typeof vi.spyOn>;
  let lift: ReturnType<typeof vi.spyOn>;
  beforeAll(async () => {
    // Moves land at once, as under reduced motion: each case reads the pose a move ends on.
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("reduce") }));
    app.setup = structuredClone(setup);
    app.state = { ...initial(setup), step: DESIGN, devices: ["example-mosfet"], application: "example-mosfet" };
    document.body.innerHTML =
      '<div class="plate-box"><div id="plate"></div><div id="model" class="model"></div></div>' +
      '<div id="panel"></div>';
    view.renderModel();
    await settle();
  });
  beforeEach(async () => {
    view.focusBlock(null);
    await settle();
    // Only what the walk does from here is counted: the first framing is the stage's own.
    go = vi.spyOn(Camera3.prototype, "go");
    lift = vi.spyOn(LiftTween.prototype, "start");
    // Closing the last case's door was a move of its own: not this case's.
    go.mockClear();
    lift.mockClear();
    morph.in.mockClear();
    morph.out.mockClear();
  });

  const still = (was: string) => {
    expect(was).toMatch(/scale\(/);
    expect(pose()).toBe(was);
    expect(go).not.toHaveBeenCalled();
    expect(lift).not.toHaveBeenCalled();
    expect(morph.in).not.toHaveBeenCalled();
    expect(morph.out).not.toHaveBeenCalled();
  };

  it("is drawn: the flat drawing stands at the product's framing", () => {
    expect(pose()).toMatch(/scale\(/);
  });

  it("closes in on a block's part when its door opens, and returns to the whole product when it closes", async () => {
    const was = pose();
    const zoom = (p: string) => Number(/scale\(([\d.]+)\)/.exec(p)?.[1]);
    for (const id of ["switch", "motor", "controller"] as const) {
      view.focusBlock(id);
      await settle();
      if (id === "motor") expect(zoom(pose())).toBeGreaterThan(zoom(was));
      else expect(zoom(pose())).toBeGreaterThanOrEqual(zoom(was));
      // The part closed in on is named to the camera, inside the product it still frames.
      expect(go.mock.lastCall?.[3]).not.toEqual([]);
    }
    view.focusBlock(null);
    await settle();
    expect(pose()).toBe(was);
    expect(go.mock.lastCall?.[3]).toEqual([]);
    expect(morph.in).not.toHaveBeenCalled();
    expect(morph.out).not.toHaveBeenCalled();
  });

  it("does not move for a closed row the keyboard passes over: it is lit where the drawing stands", async () => {
    view.focusBlock("switch");
    await settle();
    const was = pose();
    go.mockClear();
    view.focusBlock("motor", false);
    view.focusBlock("controller", false);
    await settle();
    expect(pose()).toBe(was);
    // Back on the open door's row, the camera is where it was.
    view.focusBlock("switch");
    await settle();
    expect(pose()).toBe(was);
    expect(go).not.toHaveBeenCalled();
  });

  it("does not move for the door's links, nor for a chip hovered or let go", async () => {
    view.focusBlock("switch");
    await settle();
    const was = pose();
    go.mockClear();
    lift.mockClear();
    view.showLinks([
      { block: "switch", other: "budget", way: "in", said: "48 V" },
      { block: "switch", other: "motor", way: "out", said: "20 kHz" },
    ]);
    view.hotLink("switch:out:motor");
    view.hotLink(null);
    view.showLinks([]);
    await settle();
    still(was);
  });

  it("zooms to a part on a press on the drawing's own strip, and Esc returns to the same pose", async () => {
    const was = pose();
    document.querySelector<HTMLElement>('#model [data-model-door="motor"]')!.click();
    await settle();
    expect(go).toHaveBeenCalled();
    expect(pose()).not.toBe(was);
    expect(view.zoomOut()).toBe(true);
    await settle();
    expect(pose()).toBe(was);
  });

  it("keeps one drawing over five round trips to the answer and back: no canvas or context made anew", async () => {
    const getContext = vi.spyOn(HTMLCanvasElement.prototype, "getContext");
    const [was, drawn] = [pose(), document.querySelector("#model .model-canvas")];
    for (let i = 0; i < 5; i++) {
      app.state.step = RESULTS;
      view.renderModel();
      await settle();
      app.state.step = DESIGN;
      view.renderModel();
      await settle();
    }
    expect(document.querySelectorAll("#model .model-canvas")).toHaveLength(1);
    expect(document.querySelector("#model .model-canvas")).toBe(drawn);
    expect(getContext).not.toHaveBeenCalled();
    // Back on the design, the same framing.
    still(was);
    getContext.mockRestore();
  });

  it("keeps the pose exactly when an answer lands and the same product is built again", async () => {
    view.focusBlock("switch");
    await settle();
    go.mockClear();
    lift.mockClear();
    const [was, drawn] = [pose(), document.querySelector("#model .model-canvas")];
    // A change to what the drawing is built from (another kind of motor): the same product, rebuilt.
    const getContext = vi.spyOn(HTMLCanvasElement.prototype, "getContext");
    app.state.kind = app.state.kind === "bldc" ? "pmsm" : "bldc";
    view.renderModel();
    await settle();
    expect(document.querySelector("#model .model-canvas")).not.toBe(drawn);
    // The machine's WebGL is asked once a page, not once a rebuild (a context each time).
    expect(getContext.mock.calls.filter(([kind]) => /webgl/.test(String(kind)))).toEqual([]);
    getContext.mockRestore();
    still(was);
  });

  it("is drawn again on the same step without a move (the panel redrawn, the stage rendered again)", async () => {
    const was = pose();
    for (let i = 0; i < 3; i++) view.renderModel();
    await settle();
    still(was);
  });
});
