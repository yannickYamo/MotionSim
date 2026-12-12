// @vitest-environment happy-dom
// The drawing's loop and its cost: a software GL is drawn at one pixel a pixel, and the drawing
// knows when it is off the screen (its loop then stops for the nets' dots alone).
import { afterEach, describe, expect, it, vi } from "vitest";
import { softwareGL, watchShown } from "../src/model/model3";

const glNamed = (name: string) =>
  ({
    getExtension: () => ({ UNMASKED_RENDERER_WEBGL: 7 }),
    getParameter: (p: number) => (p === 7 ? name : ""),
  }) as unknown as WebGL2RenderingContext;

describe("a GL drawn on the processor", () => {
  it("is told from a graphics card by its renderer's name", () => {
    expect(softwareGL(glNamed("ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero)))"))).toBe(true);
    expect(softwareGL(glNamed("llvmpipe (LLVM 17.0.6, 256 bits)"))).toBe(true);
    expect(softwareGL(glNamed("ANGLE (NVIDIA, NVIDIA GeForce RTX 3060)"))).toBe(false);
  });
});

describe("the drawing off the screen", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("is known off, and asks for a frame when it is seen again", () => {
    let cb: (e: { isIntersecting: boolean }[]) => void = () => undefined;
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(f: typeof cb) {
          cb = f;
        }
        observe() {}
        disconnect() {}
      },
    );
    const shown = vi.fn();
    const v = watchShown(document.createElement("div"), shown);
    cb([{ isIntersecting: false }]);
    expect(v.shown).toBe(false);
    expect(shown).not.toHaveBeenCalled();
    cb([{ isIntersecting: true }]);
    expect(v.shown).toBe(true);
    expect(shown).toHaveBeenCalledTimes(1);
  });
});
