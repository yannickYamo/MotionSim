// @vitest-environment happy-dom
// A region that waits for an answer holds the height it last had full, on the same view.

import { describe, expect, it, vi } from "vitest";
import { hold, keepInView } from "../src/views/held";

/** The region drawn at a height, busy or full: the test page lays nothing out, so its height is said. */
function region(height: number, busy: boolean): HTMLElement {
  const state = busy ? ' aria-busy="true"' : "";
  document.body.innerHTML = `<div id="panel"><div id="tab-body" data-holds${state}></div></div>`;
  const el = document.querySelector<HTMLElement>("#tab-body")!;
  Object.defineProperty(el, "offsetHeight", { value: height, configurable: true });
  return el;
}
const panel = () => document.querySelector("#panel")!;

describe("a held region", () => {
  it("keeps, while it is busy, the height it had when last drawn full", () => {
    region(700, false);
    hold(panel(), "results/verdict");
    const busy = region(120, true);
    hold(panel(), "results/verdict");
    expect(busy.style.minHeight).toBe("700px");
    expect(busy.hasAttribute("data-held")).toBe(true);
  });

  it("is its own height again once it is full, and holds that one next", () => {
    region(700, false);
    hold(panel(), "results/a");
    const held = region(120, true);
    hold(panel(), "results/a");
    held.removeAttribute("aria-busy");
    Object.defineProperty(held, "offsetHeight", { value: 640, configurable: true });
    hold(panel(), "results/a");
    expect(held.style.minHeight).toBe("");
    expect(held.hasAttribute("data-held")).toBe(false);
    const again = region(120, true);
    hold(panel(), "results/a");
    expect(again.style.minHeight).toBe("640px");
  });

  it("holds nothing of another view, nor before it was ever full", () => {
    region(700, false);
    hold(panel(), "results/b");
    const other = region(120, true);
    hold(panel(), "results/c");
    expect(other.style.minHeight).toBe("");
  });

  it("leaves a region that is not marked alone", () => {
    document.body.innerHTML = `<div id="panel"><div id="plain" aria-busy="true"></div></div>`;
    hold(panel(), "results/b");
    expect(document.querySelector<HTMLElement>("#plain")!.style.minHeight).toBe("");
  });
});

describe("what a press deep in the page moved", () => {
  Object.defineProperty(window, "innerHeight", { value: 844, configurable: true });
  /** The line drawn at a place on the screen: the test page lays nothing out, so its place is said. */
  const line = (top: number, height = 20) => {
    if (!document.querySelector("#panel")) document.body.innerHTML = `<div id="panel"></div>`;
    panel().innerHTML = `<p class="path-moved">moved</p>`;
    const el = document.querySelector<HTMLElement>(".path-moved")!;
    el.getBoundingClientRect = () => ({ top, bottom: top + height }) as DOMRect;
  };

  it("keeps its place on the screen through a redraw that moves it, where it was in view", () => {
    line(500);
    const back = keepInView(panel(), ".path-moved");
    line(420);
    const by = vi.spyOn(window, "scrollBy").mockImplementation(() => undefined);
    back();
    expect(by).toHaveBeenCalledWith(0, -80);
    by.mockRestore();
  });

  it("keeps a tall thing in its place when only its foot was in view (a chart a way was taken from)", () => {
    line(-300, 500);
    const back = keepInView(panel(), ".path-moved");
    line(-353, 500);
    const by = vi.spyOn(window, "scrollBy").mockImplementation(() => undefined);
    back();
    expect(by).toHaveBeenCalledWith(0, -53);
    by.mockRestore();
  });

  it("scrolls the panel, not the page, where the panel scrolls by itself (a desk)", () => {
    line(500);
    const desk = panel() as HTMLElement;
    Object.defineProperty(desk, "scrollHeight", { value: 2000, configurable: true });
    Object.defineProperty(desk, "clientHeight", { value: 700, configurable: true });
    desk.scrollTop = 300;
    const back = keepInView(desk, ".path-moved");
    line(447);
    const by = vi.spyOn(window, "scrollBy").mockImplementation(() => undefined);
    back();
    expect(desk.scrollTop).toBe(247);
    expect(by).not.toHaveBeenCalled();
    by.mockRestore();
    desk.remove();
  });

  it("leaves the page where it is when the line was out of view, or is gone", () => {
    const by = vi.spyOn(window, "scrollBy").mockImplementation(() => undefined);
    line(-300);
    let back = keepInView(panel(), ".path-moved");
    line(-380);
    back();
    line(500);
    back = keepInView(panel(), ".path-moved");
    panel().innerHTML = "";
    back();
    expect(by).not.toHaveBeenCalled();
    by.mockRestore();
  });
});
