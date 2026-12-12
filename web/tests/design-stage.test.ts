// The design's one stage for every preloaded application and the board path: it holds
// the board, the motor and every block's part; and a block lit is a minority of the picture
// (by the ink of the lines always drawn, by weight; the power budget lit the whole board, so nothing read as lit).
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { blockScene } from "../src/model/blockmap";
import type { SceneInput, SceneModel } from "../src/model/scene";
import { BLOCK_NAMES, blockGroups, blockLit, designAim } from "../src/model/focus";
import type { BlockId } from "../src/model/focus";
import { weightOf } from "../src/model/palette";

const fixture = JSON.parse(readFileSync("tests/fixtures/links-scenes.json", "utf8")) as Record<
  string,
  { input: SceneInput }
>;

/** The ink of the lines always drawn (the finer ones come only close up): their length times
 *  their weight (palette.ts), as the picture is drawn: a silhouette counts for more than a hatch. */
const ink = (s: SceneModel, keep: (g: string) => boolean): number => {
  let n = 0;
  for (const l of s.built.lines.values()) {
    if (l.lod !== 0 || !keep(l.group)) continue;
    const w = weightOf(l.group, l.lod, l.tier);
    for (let i = 0; i < l.xyz.length; i += 6)
      n += w * Math.hypot(l.xyz[i + 3] - l.xyz[i], l.xyz[i + 4] - l.xyz[i + 1], l.xyz[i + 5] - l.xyz[i + 2]);
  }
  return n;
};

describe("the design's stage", () => {
  for (const [app, { input }] of Object.entries(fixture)) {
    it(`${app}: frames its board, its motor and every block's part`, () => {
      const s = blockScene(input);
      const aim = designAim(s);
      const framed = new Set(aim.includes("view") ? [...s.built.bounds.keys()] : aim);
      expect(framed.has("board"), app).toBe(true);
      if (s.built.bounds.has("motor")) expect(framed.has("motor"), app).toBe(true);
      for (const id of Object.keys(BLOCK_NAMES) as BlockId[])
        for (const g of blockGroups(s, id)) expect(framed.has(g), `${app} ${id} ${g}`).toBe(true);
    });

    it(`${app}: lights each block as a minority of the drawn picture`, () => {
      const s = blockScene(input);
      const all = ink(s, () => true);
      for (const id of Object.keys(BLOCK_NAMES) as BlockId[]) {
        const lit = new Set(blockLit(s, id));
        expect(ink(s, (g) => lit.has(g)) / all, `${app} ${id}`).toBeLessThan(0.5);
      }
    });
  }
});
