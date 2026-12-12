// @vitest-environment happy-dom
// The page's one h1 names the step as well as the product, and the browser's tab says the same;
// the rail's steps and the control lab each keep a visible word under their mark, which is also
// in what a screen reader names them by.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Setup } from "../src/api";
import { api } from "../src/api";
import { initial } from "../src/state";
import { app } from "../src/store";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { renderRail } from "../src/views/rail";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.spyOn(api, "cooling").mockReturnValue(new Promise(() => {}));
  document.body.innerHTML = `<div id="app">${topBar()}${frame()}</div>`;
  connect();
  app.setup = structuredClone(setup);
  app.state = initial(setup);
});

describe("headings and labels", () => {
  it("names the step in the page's h1 and its tab", () => {
    app.state.step = 1;
    renderPanel();
    expect(document.querySelector("h1")!.textContent).toBe("MotionSim: What it must do");
    expect(document.title).toBe("What it must do · MotionSim");
  });

  it("gives every station and the lab a short word that is part of its name", () => {
    renderRail();
    const buttons = [...document.querySelectorAll<HTMLElement>("#rail button")];
    expect(buttons).toHaveLength(5);
    for (const b of buttons) {
      const short = b.querySelector(".step-short")!.textContent;
      expect(short.length).toBeGreaterThan(0);
      const name = (b.title || b.textContent || "").toLowerCase();
      expect(name, short).toContain(short.toLowerCase());
    }
  });
});
