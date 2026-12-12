// @vitest-environment happy-dom
// The block's name over its part comes and goes as a fade, never in one frame (the motion audit's
// label pop when a block was focused and when it was let go).
import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it, vi } from "vitest";
import { placeLabel } from "../src/model/focus";
import { ENTER_MS, FOCUS_MS } from "../src/model/view";

describe("the block's name on the drawing", () => {
  afterEach(() => vi.useRealTimers());

  it("is set unseen and fades in on the next frame", async () => {
    const host = document.createElement("div");
    placeLabel(host, "Power switch", [200, 120], [740, 430]);
    const el = host.querySelector(".model-focus")!;
    expect(el.classList.contains("is-moving")).toBe(true);
    await new Promise((r) => requestAnimationFrame(r));
    expect(el.classList.contains("is-moving")).toBe(false);
  });

  it("fades out before it goes, and a new name is not taken for the leaving one", () => {
    vi.useFakeTimers();
    const host = document.createElement("div");
    placeLabel(host, "Power switch", [200, 120], [740, 430]);
    placeLabel(host, null, null, [740, 430]);
    const leaving = host.querySelector(".model-focus")!;
    expect(leaving.classList.contains("is-leaving")).toBe(true);
    placeLabel(host, "Motor", [300, 120], [740, 430]);
    expect(host.querySelectorAll(".model-focus").length).toBe(2);
    vi.advanceTimersByTime(250);
    expect([...host.querySelectorAll(".model-focus")].map((e) => e.textContent)).toEqual(["Motor"]);
  });

  it("is set under what covers the drawing's top, never under it (the 390 px card)", () => {
    const host = document.createElement("div");
    placeLabel(host, "Control", [200, 20], [390, 430], 96);
    const y = Number(
      /translate\([-\d.]+px, ([-\d.]+)px\)/.exec(host.querySelector<HTMLElement>(".model-focus")!.style.transform)![1],
    );
    expect(y).toBeGreaterThanOrEqual(96);
  });

  it("fades out while the camera moves to another block, and cuts under reduced motion", () => {
    const css = readFileSync("src/model/model.css", "utf8");
    const rule = (sel: string, from = 0) => {
      const at = css.indexOf(`${sel} {`, from);
      return at < 0 ? "" : css.slice(at, css.indexOf("}", at));
    };
    // The moving name's own rule fades it out (the sweep found it gone in one frame).
    expect(rule(".model-focus.is-moving")).toMatch(/transition:\s*opacity\s+\d+ms/);
    const reduced = css.slice(css.indexOf("@media (prefers-reduced-motion: reduce)", css.indexOf(".model-focus {")));
    expect(reduced.slice(0, reduced.indexOf("}"))).toMatch(/\.model-focus\.is-moving\s*\{\s*transition:\s*none/);
  });

  it("lands with the camera inside the tool's 450 ms: the move and the name's fade in", () => {
    const css = readFileSync("src/model/model.css", "utf8");
    const base = css.slice(css.indexOf(".model-focus {"), css.indexOf("}", css.indexOf(".model-focus {")));
    // The fade is a token of style.css: read through to its milliseconds.
    const tokens = readFileSync("src/style.css", "utf8");
    const token = /opacity\s+var\((--[\w-]+)\)/.exec(base)?.[1];
    const ms = token ? new RegExp(`${token}:\\s*(\\d+)ms`).exec(tokens)![1] : /opacity\s+(\d+)ms/.exec(base)![1];
    const fade = Number(ms);
    expect(FOCUS_MS + fade).toBeLessThanOrEqual(450);
  });

  it("shows the drawing early in its entrance: the canvas's fade in is under half the draw-in", () => {
    const css = readFileSync("src/model/model.css", "utf8");
    const base = css.slice(css.indexOf(".model-canvas {"), css.indexOf("}", css.indexOf(".model-canvas {")));
    // The fade is a token of style.css: read through to its milliseconds.
    const tokens = readFileSync("src/style.css", "utf8");
    const token = /opacity\s+var\((--[\w-]+)\)/.exec(base)?.[1];
    const ms = token ? new RegExp(`${token}:\\s*(\\d+)ms`).exec(tokens)![1] : /opacity\s+(\d+)ms/.exec(base)![1];
    const fade = Number(ms);
    expect(fade).toBeLessThanOrEqual(ENTER_MS / 2);
  });
});
