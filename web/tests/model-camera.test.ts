// @vitest-environment happy-dom
// The model's camera: a part in focus framed at a size it reads at, under the words over the
// drawing's top, and a door with no part of its own leaving the camera where it stands.
import { describe, expect, it } from "vitest";
import { OrthographicCamera, Vector3 } from "three";
import { Camera3 } from "../src/model/camera3";
import { buildScene } from "../src/model/scene";
import type { SceneInput } from "../src/model/scene";
import type { V3 } from "../src/model/build";
import { blockFrame, blockGroups } from "../src/model/focus";

const washer: SceneInput = {
  product: "wash-machine",
  motor: { kind: "pmsm", magnets: "surface", poles: 48, outrunner: false },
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
};

const [W, H] = [356, 351];

function camera() {
  const s = buildScene(washer);
  const cam = new OrthographicCamera(-1, 1, 1, -1, -20000, 20000);
  const c = new Camera3(cam, s.built.bounds, () => undefined);
  c.size(W, H);
  return { s, cam, c };
}

/** A group's box on the screen, in pixels from the top left. */
function onScreen(cam: OrthographicCamera, s: ReturnType<typeof buildScene>, groups: string[]) {
  cam.updateMatrixWorld();
  const pts = groups.flatMap((g) => s.built.bounds.get(g)?.ext ?? []);
  const px = pts.map((p: V3) => {
    const v = new Vector3(p[0], p[2], -p[1]).project(cam);
    return [((v.x + 1) / 2) * W, ((1 - v.y) / 2) * H];
  });
  const xs = px.map((p) => p[0]);
  const ys = px.map((p) => p[1]);
  return { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) };
}

describe("the camera frames a part in focus", () => {
  it("sets a small part on the board at four tenths of the stage's short side, whole and in the middle", async () => {
    const { s, cam, c } = camera();
    for (const id of ["controller", "switch", "supply"] as const) {
      const f = blockFrame(s, id);
      await c.go(f.groups, f.pad, 0, blockGroups(s, id));
      const b = onScreen(cam, s, blockGroups(s, id));
      const side = Math.max(b.x1 - b.x0, b.y1 - b.y0);
      expect(side / Math.min(W, H), id).toBeGreaterThan(0.39);
      expect(b.x0, id).toBeGreaterThanOrEqual(0);
      expect(b.x1, id).toBeLessThanOrEqual(W);
      expect(b.y0, id).toBeGreaterThanOrEqual(0);
      expect(b.y1, id).toBeLessThanOrEqual(H);
    }
  });

  it("leaves a part that already reads large as the frame has it", async () => {
    const { s, cam, c } = camera();
    await c.go(["motor"], 0.3, 0);
    const alone = c.now.zoom;
    await c.go(["motor"], 0.3, 0, ["motor"]);
    expect(c.now.zoom).toBeCloseTo(alone, 9);
    expect(onScreen(cam, s, ["motor"]).y0).toBeGreaterThanOrEqual(0);
  });

  it("frames under the words over the drawing's top", async () => {
    const { s, cam, c } = camera();
    c.inset = 120;
    await c.go(["board"], 0.06, 0);
    expect(onScreen(cam, s, ["board"]).y0).toBeGreaterThanOrEqual(120);
  });

  it("stays where it stands for a door with no part of its own (the budget's)", async () => {
    const { c } = camera();
    await c.go(["board"], 0.06, 0);
    const was = c.now;
    await c.go(["budget"], 0.4, 0);
    expect(c.now.zoom).toBe(was.zoom);
    expect(c.now.target.every(Number.isFinite)).toBe(true);
  });
});

describe("an area not laid out yet", () => {
  it("leaves the camera where it stands, never a zoom of nothing (the flat drawing's scale(NaN))", () => {
    const s = buildScene(washer);
    const cam = new OrthographicCamera(-1, 1, 1, -1, -20000, 20000);
    const c = new Camera3(cam, s.built.bounds, () => undefined);
    c.size(0, 0);
    expect(Number.isFinite(c.now.zoom) && c.now.zoom > 0).toBe(true);
    expect(c.now.target.every(Number.isFinite)).toBe(true);
    c.size(W, H);
    expect(c.now.zoom).toBeGreaterThan(0);
  });
});

describe("an area resized as a move starts (the strip wrapping, the schematic's box on a phone)", () => {
  it("keeps the pose until the move, which then runs one way from it: no jump, no turn back", async () => {
    const { s, c } = camera();
    await c.go(s.view, 0.04, 0);
    const was = c.now.zoom;
    c.hold = true;
    c.size(W, H * 0.7);
    expect(c.now.zoom).toBe(was);
    void c.go(["inverter"], 0.22, 300);
    const t0 = performance.now();
    const zs = [was];
    for (let t = 0; t <= 300; t += 33) {
      c.step(t0 + t);
      zs.push(c.now.zoom);
    }
    c.step(t0 + 1000);
    zs.push(c.now.zoom);
    const up = zs[zs.length - 1] > was;
    for (let i = 1; i < zs.length; i++) expect(up ? zs[i] >= zs[i - 1] - 1e-9 : zs[i] <= zs[i - 1] + 1e-9).toBe(true);
  });

  it("lands a move under way on the fit for the new size", async () => {
    const { c } = camera();
    void c.go(["inverter"], 0.22, 300);
    const t0 = performance.now();
    c.step(t0 + 100);
    c.size(W, H * 0.7);
    c.step(t0 + 1000);
    const landed = c.now.zoom;
    await c.go(["inverter"], 0.22, 0);
    expect(landed).toBeCloseTo(c.now.zoom, 9);
  });
});

describe("a frame stamped before the move began", () => {
  // The flat drawing's scale(4e43) at first load: the ease run backwards.
  it("stands at the move's start, never thrown out by the ease run backwards", async () => {
    const { s, c } = camera();
    await c.go(s.view, 0.04, 0);
    const was = c.now.zoom;
    void c.go(["inverter"], 0.22, 300);
    c.step(performance.now() - 150);
    expect(c.now.zoom).toBeCloseTo(was, 9);
  });
});
