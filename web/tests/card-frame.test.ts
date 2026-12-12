// @vitest-environment happy-dom
// A board's door draws its detail card's frame only round a board drawn in it. The flat drawing (a
// software GL's) has no inset: with a frame there, the card stood empty over the product, its
// callouts at its edges and their leaders fanned across the drawing from the board on it.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import type { V3 } from "../src/model/build";
import type { Model3 } from "../src/model/model3";
import { blockScene } from "../src/model/blockmap";
import type { SceneInput } from "../src/model/scene";
import type { Chip } from "../src/model/links3";
import { drawStageLinks, setChips } from "../src/model/stagelinks";

const washer = (
  JSON.parse(readFileSync("tests/fixtures/links-scenes.json", "utf8")) as Record<
    string,
    { input: SceneInput; chips: Chip[] }
  >
).example;

/** A drawing seen square on, small, so a card magnifies its board; `inset` whether it draws one. */
function drawing(inset: boolean): Model3 {
  const project = (p: V3): [number, number] => [380 + p[0] * 0.25, 260 - p[2] * 0.25 + p[1] * 0.1];
  const stub = {
    links: () => undefined,
    hotLink: () => undefined,
    project,
    inset: (groups: string[] | null, card: unknown) => inset && !!groups && !!card,
    projectInset: (p: V3) => (inset ? project(p) : null),
  };
  return stub as unknown as Model3;
}

function frameOf(inset: boolean): { card: boolean; dots: number } {
  document.body.innerHTML = `<div id="model" style="width:760px;height:540px"></div>`;
  const host = document.getElementById("model")!;
  setChips(washer.chips.filter((c) => c.block === "switch"));
  const stage = { host, m: drawing(inset), s: blockScene(washer.input), on: true, instant: true, top: 40 };
  drawStageLinks(stage, { linkHover: null, linkPress: null });
  return { card: !!host.querySelector(".model-inset-card"), dots: host.querySelectorAll(".model-link-dot").length };
}

describe("the detail card's frame", () => {
  it("stands round a board the drawing draws in it", () => {
    const got = frameOf(true);
    expect(got.card).toBe(true);
    expect(got.dots).toBeGreaterThan(0);
  });

  it("is not drawn where the drawing has no inset: the callouts go on the drawing", () => {
    const got = frameOf(false);
    expect(got.card).toBe(false);
    expect(got.dots).toBeGreaterThan(0);
  });
});
