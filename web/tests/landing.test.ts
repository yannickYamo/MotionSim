// The answer's landing is one motion from the motion tokens: the headline, the key figures,
// then the sections under them, every part in by 450 ms, moving nothing that is laid out,
// and still under reduced motion.

import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";
import { landing as lands, newVisit } from "../src/views/landing";

const css = readFileSync(new URL("../src/style.css", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");

/** The top-level rules whose selector names the landing (`.enters`). */
const landing = [...css.matchAll(/(?<=^|\})\s*([^{}@]*\.enters[^{}]*)\{([^{}]*)\}/g)].map((m) => ({
  selector: m[1].replace(/\s+/g, " ").trim(),
  body: m[2],
}));
const token = (name: string): number => Number(new RegExp(`${name}:\\s*(\\d+)ms`).exec(css)![1]);
const ms = (text: string | undefined): number => (text ? Number(/(\d+)ms/.exec(text)![1]) : 0);

/** When each part of the landing has ended: its delay and its duration, by selector. */
function ends(): Record<string, number> {
  const out: Record<string, { delay: number; duration: number }> = {};
  for (const rule of landing) {
    const animation = /animation:\s*([^;]+);/.exec(rule.body)?.[1];
    const delay = /animation-delay:\s*([^;]+);/.exec(rule.body)?.[1];
    for (const selector of rule.selector.split(/,\s*(?![^(]*\))/)) {
      const part = (out[selector] ??= { delay: 0, duration: 0 });
      if (animation) {
        part.duration = token(/var\((--dur-\d)\)/.exec(animation)![1]);
        const own = animation.replace(/var\([^)]*\)/g, "");
        if (/\d+ms/.test(own)) part.delay = ms(own);
      }
      if (delay) part.delay = ms(delay);
    }
  }
  return Object.fromEntries(Object.entries(out).map(([k, v]) => [k, v.delay + v.duration]));
}

describe("the answer's landing", () => {
  it("is timed from the motion tokens alone, on the one easing", () => {
    const animated = landing.filter((r) => /animation:/.test(r.body));
    expect(animated.length).toBeGreaterThanOrEqual(2);
    for (const r of animated)
      expect(r.body, r.selector).toMatch(/animation:\s*[\w-]+ var\(--dur-\d\) var\(--ease-out\)/);
  });

  it("has every part in by 450 ms: the headline, the three figures, then the sections together", () => {
    const at = ends();
    expect(Math.max(...Object.values(at))).toBeLessThanOrEqual(token("--dur-4"));
    expect(token("--dur-4")).toBe(450);
    // A figure's delay is its own; its duration is the figures' one.
    const each = at[".key-figures.enters .readout"];
    const figures = [1, 2, 3].map((n) => at[`.key-figures.enters .readout:nth-child(${n})`] + each);
    expect(Math.max(...figures)).toBeLessThanOrEqual(token("--dur-4"));
    expect(figures).toEqual([...figures].sort((a, b) => a - b));
    const sections = at[".key-figures.enters ~ .cand-body > :is(.path-answer, details.more)"];
    expect(sections).toBe(at[".candidate.alone:has(.key-figures.enters) .finding-group"]);
    expect(sections).toBeGreaterThan(figures[2]);
  });

  it("happens once a visit, and a part drawn again while it lands carries on from where it was", () => {
    const clock = vi.spyOn(Date, "now").mockReturnValue(5000);
    const root = {
      style: { set: {} as Record<string, string>, setProperty: (k: string, v: string) => void (root.style.set[k] = v) },
    };
    vi.stubGlobal("document", { documentElement: root });
    newVisit();
    expect(lands("figures")).toBe(" enters");
    expect(root.style.set["--landed-figures"]).toBe("0ms");
    clock.mockReturnValue(5130);
    expect(lands("figures")).toBe(" enters");
    expect(root.style.set["--landed-figures"]).toBe("130ms");
    // The headline's landing is its own: it begins when the verdict is first said.
    expect(lands("verdict")).toBe(" enters");
    expect(root.style.set["--landed-verdict"]).toBe("0ms");
    clock.mockReturnValue(5450);
    expect(lands("figures")).toBe("");
    expect(lands("verdict")).toBe(" enters");
    clock.mockReturnValue(9000);
    expect(lands("verdict")).toBe("");
    vi.unstubAllGlobals();
    clock.mockRestore();
  });

  it("reaches what is on the page: the sections are inside the body beside the figures", () => {
    // The selector is read against the markup the answer is built with (views/tabs/verdict.ts).
    const built = readFileSync(new URL("../src/views/tabs/verdict.ts", import.meta.url), "utf8");
    expect(built).toMatch(/<div class="cand-body">/);
    expect(css).toMatch(/\.key-figures\.enters ~ \.cand-body > :is\(\.path-answer, details\.more\)/);
    expect(css).not.toMatch(/\.key-figures\.enters ~ :is\(/);
  });

  it("moves nothing that is laid out: opacity and a transform, no size or place", () => {
    for (const name of ["rise", "verdict-in"]) {
      const frames = new RegExp(`@keyframes ${name}\\s*\\{([\\s\\S]*?\\})\\s*\\}`).exec(css)![1];
      const set = [...frames.matchAll(/([\w-]+)\s*:/g)].map((m) => m[1]);
      expect(
        set.filter((p) => !["opacity", "transform"].includes(p)),
        name,
      ).toEqual([]);
    }
  });

  it("is still under reduced motion: no part moves, the headline alone keeps a fade", () => {
    const reduced = /@media \(prefers-reduced-motion: reduce\)\s*\{\s*\*,[\s\S]*?\n\}/.exec(css)![0];
    expect(reduced).toMatch(/animation: none !important/);
    expect(reduced).toMatch(/transition: none !important/);
    expect(reduced).toMatch(/\.verdict-line\.enters\s*\{\s*animation: fade-in/);
    expect(/@keyframes fade-in\s*\{([\s\S]*?\})\s*\}/.exec(css)![1]).not.toMatch(/transform/);
  });
});
