// @vitest-environment happy-dom
// Another application chosen: the drawing it replaces fades out under the new one, a morph of
// about 300 ms, never a cut; under reduced motion it goes at once (3b, row 21).
import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Model3 } from "../src/model/model3";
import { SWAP_MS, swapOut } from "../src/model/swap";

const drawing = () => {
  const host = document.createElement("div");
  host.innerHTML = `<svg class="model-canvas"></svg>`;
  const dispose = vi.fn(() => host.querySelector(".model-canvas")?.remove());
  return { host, dispose, old: { dispose } as unknown as Model3 };
};

describe("the drawing another product replaces", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("fades out for about 300 ms from the new drawing's first frame, then goes", () => {
    vi.useFakeTimers();
    const { host, dispose, old } = drawing();
    swapOut(host, old);
    expect(host.querySelector(".model-canvas")!.classList.contains("is-leaving")).toBe(true);
    expect(dispose).not.toHaveBeenCalled();
    vi.advanceTimersByTime(SWAP_MS + 20);
    expect(dispose).toHaveBeenCalledOnce();
    expect(SWAP_MS).toBeGreaterThanOrEqual(250);
    expect(SWAP_MS).toBeLessThanOrEqual(350);
  });

  it("goes at once under reduced motion", () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("reduce") }));
    const { host, dispose, old } = drawing();
    swapOut(host, old);
    expect(dispose).toHaveBeenCalledOnce();
  });

  it("fades by its opacity alone, over the swap's time", () => {
    const css = readFileSync("src/model/model.css", "utf8");
    const at = css.indexOf(".model .model-canvas.is-leaving {");
    const rule = css.slice(at, css.indexOf("}", at));
    expect(rule).toMatch(/opacity:\s*0/);
    expect(rule).toMatch(new RegExp(`transition:\\s*opacity\\s+${SWAP_MS}ms`));
  });
});
