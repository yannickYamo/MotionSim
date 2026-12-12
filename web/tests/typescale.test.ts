// The type scale: its sizes in rem, so a larger text size set in the browser grows the page's words;
// nothing read under 12 px; and the lab's surfaces flat, with no gradient but an edge's fade.
import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const style = readFileSync("src/style.css", "utf8");
const lab = readdirSync("src/control")
  .filter((f) => f.endsWith(".css"))
  .map((f) => [f, readFileSync(`src/control/${f}`, "utf8")] as const);

describe("the type scale", () => {
  it("sets its sizes in rem, 12 px at the least", () => {
    const tokens = [...style.matchAll(/--t-([a-z-]+):\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]);
    expect(tokens.map(([k]) => k)).toEqual(expect.arrayContaining(["small", "body", "title", "figure", "data"]));
    for (const [k, v] of tokens) {
      expect(v, k).toMatch(/^[\d.]+rem$/);
      expect(parseFloat(v) * 16, k).toBeGreaterThanOrEqual(12);
    }
    expect(style).toMatch(/font:\s*400 var\(--t-body\)/);
  });

  it("keeps the lab flat: a gradient only as the fade at a panned edge", () => {
    for (const [f, css] of lab) {
      const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
      for (const m of plain.matchAll(/([a-z-]+):[^;]*gradient\(/g)) expect(m[1], f).toBe("mask-image");
    }
  });
});
