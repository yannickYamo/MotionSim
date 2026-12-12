// @vitest-environment happy-dom
// What a change moved, said under its block: when no figure moved and only the control's tuning
// is to be reviewed, one line, not a heading over a list of one.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it } from "vitest";
import type { Setup } from "../src/api";
import { initial } from "../src/state";
import { app } from "../src/store";
import { consequences, snapOf } from "../src/views/consequences";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
beforeEach(() => {
  app.setup = structuredClone(setup);
  app.state = initial(setup);
});

describe("what a block's change moved", () => {
  it("is one line when only the tuning is to be reviewed", () => {
    const snap = snapOf({}, null);
    const said = document.createElement("div");
    said.innerHTML = consequences("switch", snap, snap, false, true);
    expect(said.textContent).toBe("Moved: control tuning, review in the lab");
    expect(said.querySelector("[data-control-rail]")).not.toBeNull();
    expect(said.querySelector("ul")).toBeNull();
  });
  it("says nothing of the tuning where the block does not move the plant", () => {
    const snap = snapOf({}, null);
    const said = document.createElement("div");
    said.innerHTML = consequences("controller", snap, snap, false, true);
    expect(said.textContent).not.toContain("control tuning");
  });
});
