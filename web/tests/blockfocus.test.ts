// @vitest-environment happy-dom
// Focus put back on the drawing's own doors after it is drawn again is the drawing's: only a block
// of the panel lights its part. Otherwise each redraw's focus asked for the next redraw, without end.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Setup } from "../src/api";
import { initial } from "../src/state";

const light = vi.fn();
vi.mock("../src/model/view", async (real) => ({
  ...(await real<typeof import("../src/model/view")>()),
  focusBlock: (...a: unknown[]) => light(...a),
  focusLink: () => {},
}));

const { blockFocus } = await import("../src/views/design");
const { app } = await import("../src/store");
const { DESIGN } = await import("../src/steps");

describe("a block lit by the keyboard", () => {
  beforeEach(() => {
    light.mockClear();
    const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
    app.setup = setup;
    app.state = { ...initial(setup), step: DESIGN };
    document.body.innerHTML =
      '<div id="panel"><button data-block-door="switch">Power switch</button></div>' +
      '<div id="model"><div class="model-ui"><button data-model-door="switch">Power switch</button></div></div>';
  });

  it("lights the block whose press on the panel took the focus", () => {
    blockFocus({ target: document.querySelector("#panel button") } as unknown as Event);
    expect(light).toHaveBeenCalledTimes(1);
  });

  it("leaves the focus the drawing put back on its own door to the drawing", () => {
    blockFocus({ target: document.querySelector("#model button") } as unknown as Event);
    expect(light).not.toHaveBeenCalled();
  });
});
