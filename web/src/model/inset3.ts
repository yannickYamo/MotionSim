// The detail inset of a service manual: the board drawn again larger, in the same isometric
// projection and line tiers, in a fixed box of the stage. The same scene seen by a second camera
// that looks the way the main one does, fitted to the board's parts and cut to its depth, drawing
// only the board (its parts, nets and dots; the callouts say the links), rendered into its own
// picture on the ground's colour and laid over the stage in its box, so it comes and goes on the
// door's one fade (LINK_MS) as one piece.

import { CARD_ROOM } from "./callouts";
import {
  Color,
  Mesh,
  MeshBasicMaterial,
  OrthographicCamera,
  PlaneGeometry,
  Scene,
  Vector3,
  WebGLRenderTarget,
} from "three";
import type { Object3D, WebGLRenderer } from "three";
import type { LineMaterial } from "three/examples/jsm/lines/LineMaterial.js";
import type { Bounds, V3 } from "./build";
import { Toward } from "./linkdraw3";
import { OFF } from "./palette";

/** A model point in the scene's frame (render3.ts T: z up in the model, y up in the scene). */
const world = (p: V3): Vector3 => new Vector3(p[0], p[2], -p[1]);

/** A box on the stage, in the host's CSS pixels. */
export interface InsetBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** What the inset shows: the board's corners in the scene, the card on the stage, and the part
 *  of the card the board is drawn in (the rest holds the callouts' columns). */
interface Shown {
  corners: Vector3[];
  card: InsetBox;
  view: InsetBox;
}

/** How much thicker the card draws each line than the product does. */
const CARD_WEIGHT = 1.5;

/** The layer only what the card draws is on: the board, never the case round it nor a link off it. */
const CARD_LAYER = 1;

/** The share of the view left round the board. */
const ROOM = CARD_ROOM;

export class Inset {
  readonly cam = new OrthographicCamera(-1, 1, 1, -1, 0.1, 10);
  /** How much of the card is shown: eased in and out with the door's links. */
  readonly k = new Toward();
  private shown: Shown | null = null;
  private main: OrthographicCamera | null = null;
  private target: WebGLRenderTarget | null = null;
  private readonly plate: Mesh<PlaneGeometry, MeshBasicMaterial> = new Mesh(
    new PlaneGeometry(2, 2),
    new MeshBasicMaterial({ transparent: true, depthTest: false, depthWrite: false }),
  );
  private readonly over = new Scene();
  private readonly flat = new OrthographicCamera(-1, 1, 1, -1, -1, 1);

  /** `roots`: what the card draws (the board's rig, the links), each on the card's own layer. */
  constructor(
    private readonly reduce: boolean,
    private readonly roots: Object3D[],
  ) {
    this.over.add(this.plate);
    this.cam.layers.set(CARD_LAYER);
  }

  /** Show the board's corners in this card (its view the board's part of it), or let it go. */
  set(corners: Vector3[] | null, card: InsetBox | null, view: InsetBox | null, now: number): void {
    if (corners && card && view) this.shown = { corners, card, view };
    this.k.aim(corners && card ? 1 : 0, now, this.reduce);
  }

  /** Look the way the main camera looks, framing the board with room, cut to its depth. */
  private aim(main: OrthographicCamera): void {
    const [c, s] = [this.cam, this.shown!];
    c.position.copy(main.position);
    c.quaternion.copy(main.quaternion);
    c.updateMatrixWorld();
    const v = s.corners.map((p) => p.clone().applyMatrix4(c.matrixWorldInverse));
    const lo = [0, 1, 2].map((k) => Math.min(...v.map((p) => p.getComponent(k))));
    const hi = [0, 1, 2].map((k) => Math.max(...v.map((p) => p.getComponent(k))));
    const [cx, cy] = [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2];
    let [hw, hh] = [((hi[0] - lo[0]) / 2) * (1 + ROOM * 2), ((hi[1] - lo[1]) / 2) * (1 + ROOM * 2)];
    if (hw / hh > s.view.w / s.view.h) hh = (hw * s.view.h) / s.view.w;
    else hw = (hh * s.view.w) / s.view.h;
    const depth = Math.max(hi[2] - lo[2], 1e-3);
    Object.assign(c, { left: cx - hw, right: cx + hw, top: cy + hh, bottom: cy - hh, zoom: 1 });
    // The board's slab and a little more: the case in front of it and behind it is not drawn here.
    [c.near, c.far] = [-hi[2] - depth * 0.15, -lo[2] + depth * 0.15];
    c.updateProjectionMatrix();
  }

  /** Pixels per scene unit in the inset: what its finer lines are shown by. */
  pixelsPerUnit(): number {
    const s = this.shown;
    return s ? s.view.w / (this.cam.right - this.cam.left) : 0;
  }

  /** Move the fade on; true while it moves. */
  step(now: number): boolean {
    const moving = this.k.step(now);
    if (!this.k.k && !this.k.target) this.shown = null;
    return moving;
  }

  /** Draw the inset over the stage, after the main view: the board into its own picture on the
   *  ground's colour, then that picture laid in its card at the fade's strength. `lod` shows the
   *  lines fine enough for a scale (-1: back to the main view's). */
  render(r: WebGLRenderer, scene: Scene, main: OrthographicCamera, area: number[], lod: (ppu: number) => void): void {
    const s = this.shown;
    this.main = main;
    if (!s || this.k.k <= 0) return;
    this.aim(main);
    const dpr = r.getPixelRatio();
    const [w, h] = [Math.round(s.card.w * dpr), Math.round(s.card.h * dpr)];
    const plate = this.plate.material;
    if (!this.target || this.target.width !== w || this.target.height !== h) {
      this.target?.dispose();
      this.target = new WebGLRenderTarget(w, h);
      plate.map = this.target.texture;
      plate.needsUpdate = true;
    }
    const mats: LineMaterial[] = [];
    for (const root of this.roots)
      root.traverse((o: Object3D) => {
        o.layers.enable(CARD_LAYER);
        const m = (o as Object3D & { material?: LineMaterial }).material;
        if (m?.isLineMaterial) mats.push(m);
      });
    const [was, alpha] = [r.getClearColor(new Color()), r.getClearAlpha()];
    this.target.viewport.set(0, 0, w, h);
    r.setRenderTarget(this.target);
    r.setClearColor(OFF, 1);
    r.clear();
    // The board in the card's view (a target's own viewport, in its pixels); the columns round it
    // stay the ground.
    const v = s.view;
    this.target.viewport.set(v.x - s.card.x, s.card.h - (v.y - s.card.y) - v.h, v.w, v.h).multiplyScalar(dpr);
    r.setRenderTarget(this.target);
    // At about three times the size the product's widths would break up: each line is drawn half
    // as thick again, never under a pixel, and set back after.
    const widths = mats.map((m) => m.linewidth);
    for (const m of mats) {
      m.resolution.set(v.w, v.h);
      m.linewidth = Math.max(m.linewidth * CARD_WEIGHT, 1.2);
    }
    lod(this.pixelsPerUnit());
    r.render(scene, this.cam);
    lod(-1);
    mats.forEach((m, i) => {
      m.resolution.set(area[0], area[1]);
      m.linewidth = widths[i];
    });
    r.setRenderTarget(null);
    r.setClearColor(was, alpha);
    plate.opacity = this.k.k;
    const auto = r.autoClear;
    r.autoClear = false;
    r.setViewport(s.card.x, area[1] - s.card.y - s.card.h, s.card.w, s.card.h);
    r.render(this.over, this.flat);
    r.autoClear = auto;
    r.setViewport(0, 0, area[0], area[1]);
  }

  /** Where a world point is drawn in the card, in the host's pixels, or null with none. */
  project(p: Vector3): [number, number] | null {
    const s = this.shown;
    if (!s || !this.main || !this.k.target) return null;
    this.aim(this.main);
    const q = p.clone().project(this.cam);
    return [s.view.x + ((q.x + 1) / 2) * s.view.w, s.view.y + ((1 - q.y) / 2) * s.view.h];
  }

  dispose(): void {
    this.target?.dispose();
  }
}

/** The inset's methods for a drawing: show these groups (the board) in a card, or let it go; and
 *  where a model point is drawn in it. */
export function insetMethods(inset: Inset, bounds: Map<string, Bounds>, frame: (n: number) => void) {
  return {
    inset(groups: string[] | null, card: InsetBox | null, view: InsetBox | null): boolean {
      // Each part's own corners, not the corners of one box round them all: seen at an angle, the
      // box of a whole board is far larger than the board, and the board would not fill its card.
      const b = (groups ?? []).map((g) => bounds.get(g)).filter((x) => !!x);
      const corners = b.flatMap((x) =>
        [0, 1, 2, 3, 4, 5, 6, 7].map((i) =>
          world([i & 1 ? x.max[0] : x.min[0], i & 2 ? x.max[1] : x.min[1], i & 4 ? x.max[2] : x.min[2]]),
        ),
      );
      inset.set(b.length ? corners : null, card, view, performance.now());
      frame(performance.now());
      return b.length > 0 && !!card && !!view;
    },
    projectInset: (p: V3): [number, number] | null => inset.project(world(p)),
  };
}

/** The drawing's lines as the card's look needs them: their detail tier and their glow. */
interface Looked {
  lines: { lod: number; obj: Object3D }[];
  glow: { obj: Object3D }[];
}

/** The finer lines shown only as close as they read (pixels per unit). */
export function showLods(layers: Pick<Looked, "lines">, ppm: number): void {
  for (const l of layers.lines) l.obj.visible = l.lod === 0 || (l.lod === 1 ? ppm > 1.2 : ppm > 4);
}

/** The detail card's look while it is drawn (`ppu` its scale): its finer lines by its own scale and
 *  no glow, a lit part its outline over a light fill; -1 gives the main view's back (`main`). */
const glowing: Object3D[] = [];
export function cardLook(layers: Looked, ppu: number, main: number): void {
  showLods(layers, ppu < 0 ? main : ppu);
  if (ppu < 0) for (const o of glowing.splice(0)) o.visible = true;
  else
    for (const { obj } of layers.glow)
      if (obj.visible) {
        glowing.push(obj);
        obj.visible = false;
      }
}
