// The products' smooth bodies (skin.ts): drawn by their outline as the iso view sees it, nothing
// that faces away drawn, and the car and the drone read as the products at the product's level.
import { describe, expect, it } from "vitest";
import { Builder } from "../src/model/build";
import type { V3 } from "../src/model/build";
import { lathe } from "../src/model/skin";
import { buildScene } from "../src/model/scene";
import { weightOf } from "../src/model/palette";
import type { SceneInput } from "../src/model/scene";

const pts = (b: Builder): V3[] => {
  const out: V3[] = [];
  for (const { xyz } of b.out.lines.values())
    for (let i = 0; i < xyz.length; i += 3) out.push([xyz[i], xyz[i + 1], xyz[i + 2]]);
  return out;
};

/** A ball of radius 100 about the origin, lathed along z. */
function ball(): Builder {
  const b = new Builder();
  const prof: [number, number][] = Array.from({ length: 13 }, (_, k) => {
    const a = (k / 12) * Math.PI;
    return [-100 * Math.cos(a), 100 * Math.sin(a)];
  });
  lathe(b, [0, 0, 0], "z", prof, { nu: 48, nv: 64, roundV: [0.5] });
  return b;
}

describe("a smooth body is drawn as the eye sees it", () => {
  it("draws a ball's outline, the circle that faces the view edge-on", () => {
    // Its outline is the great circle normal to the view (1, 1, 1): every point on it.
    const outline = pts(ball()).filter((p) => Math.abs(p[0] + p[1] + p[2]) < 5);
    expect(outline.length).toBeGreaterThan(40);
    for (const p of outline) expect(Math.hypot(...p)).toBeCloseTo(100, -1);
  });

  it("never draws what faces away: the ball's equator only on its near half", () => {
    // The equator (roundV 0.5) is laid on the ball; its far half faces away from the eye.
    const far = pts(ball()).filter((p) => p[0] + p[1] + p[2] < -20);
    expect(far).toHaveLength(0);
  });
});

const drive = (product: string, poles: number, outrunner: boolean): SceneInput => ({
  product,
  motor: { kind: "pmsm", magnets: "surface", poles, outrunner },
  board: {
    stages: [{ id: "source" }, { id: "link" }, { id: "inverter", switches: 6 }],
    caps: 4,
    pkg: "to247",
    positions: 1,
    sink: true,
    aux: true,
    out: { ways: 3, words: "U V W" },
    inputGroup: "source_in",
  },
  doors: ["source", "link", "inverter", "aux", "control", "motor"],
});

const shellLod0 = (s: ReturnType<typeof buildScene>): number =>
  [...s.built.lines.values()].filter((l) => l.group === "shell" && l.lod === 0).reduce((n, l) => n + l.xyz.length, 0);

describe("the line's tiers", () => {
  it("draws a case's outline in the case's group and its creases a tier under it", () => {
    const s = buildScene(drive("car", 8, false));
    const n = (g: string) => [...s.built.lines.values()].filter((l) => l.group === g).length;
    expect(n("shell")).toBeGreaterThan(0);
    expect(n("crease")).toBeGreaterThan(0);
    expect(weightOf("crease", 0)).toBeLessThan(weightOf("shell", 0));
  });
});

describe("the car and the drone read as the products", () => {
  it("draws the car's body as one curved skin, not a box: many short lines, none behind its far side", () => {
    const s = buildScene(drive("car", 8, false));
    expect(shellLod0(s) / 6).toBeGreaterThan(600);
    // The far side (y = 0) of the body faces away below the shoulder: nothing drawn there.
    const far = [...s.built.lines.values()]
      .filter((l) => l.group === "shell" || l.group === "crease")
      .flatMap((l) => Array.from({ length: l.xyz.length / 3 }, (_, i) => l.xyz.slice(3 * i, 3 * i + 3)))
      .filter(([x, y, z]) => x > 600 && x < 3900 && y < 60 && z < 700 && z > 300);
    expect(far).toHaveLength(0);
  });

  it("draws the drone's propellers at the product's level, and seats its pack and stack in the plate", () => {
    const s = buildScene(drive("drone", 14, true));
    const high = [...s.built.lines.values()].filter((l) => l.group === "shell" && l.lod === 0);
    const tops = high.flatMap((l) => l.xyz.filter((_, i) => i % 3 === 2)).filter((z) => Math.abs(z - 72) < 0.01);
    expect(tops.length).toBeGreaterThan(100);
    const board = s.built.bounds.get("board")!;
    expect(board.max[2]).toBeLessThan(44);
  });
});
