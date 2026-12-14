// The model's camera: orthographic at the isometric angle, fitted to what is looked at (the
// product, the board, a stage), and moved there by one ease-in-out of 380 ms; cut under reduced
// motion. The frustum is in screen pixels, so its zoom is pixels to the millimetre.

import { OrthographicCamera, Vector3 } from "three";
import type { Bounds, V3 } from "./build";
import type { CameraLike } from "./model3";

const DIR = new Vector3(1, 1, -1).normalize();
/** How much of the area's short side a part in focus fills, at least. */
const FILL = 0.4;
const io = (t: number): number => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const out = (t: number): number => 1 - Math.pow(1 - t, 3);

interface Pose {
  target: Vector3;
  zoom: number;
}

const corners = (b: Bounds): V3[] =>
  Array.from({ length: 8 }, (_, k) => [
    k & 1 ? b.max[0] : b.min[0],
    k & 2 ? b.max[1] : b.min[1],
    k & 4 ? b.max[2] : b.min[2],
  ]);

export class Camera3 implements CameraLike {
  /** Where a group is moved to when framed: the board's, where it is lifting out. */
  shift: (group: string) => V3 = () => [0, 0, 0];
  /** Pixels at the top that the words cover (the card on a phone): what is framed goes below them. */
  inset = 0;
  /** Set where a move is about to start (a level, a block in focus): the area resizing under it
   *  (the strip wrapping, the schematic's box on a phone) keeps the pose, and the move that
   *  follows frames the new size, so the camera never jumps to a fit it is about to leave. */
  hold = false;

  private w = 760;
  private h = 430;
  private pose: Pose = { target: new Vector3(), zoom: 1 };
  private tween: {
    from: Pose;
    to: Pose;
    t0: number;
    ms: number;
    ease: (t: number) => number;
    done: () => void;
  } | null = null;
  private aim: { groups: string[]; pad: number; core: string[] } = { groups: [], pad: 0.08, core: [] };

  constructor(
    private readonly cam: OrthographicCamera,
    private readonly bounds: Map<string, Bounds>,
    private readonly redraw: () => void,
  ) {}

  size(w: number, h: number): void {
    this.w = w;
    this.h = h;
    Object.assign(this.cam, { left: -w / 2, right: w / 2, top: h / 2, bottom: -h / 2 });
    const to = (): Pose => this.fit(this.aim.groups, this.aim.pad, this.aim.core);
    // A move under way lands on the fit for the new size; a move about to start takes it from here.
    if (this.tween) this.tween.to = to();
    else if (!this.hold) this.place(to());
    this.cam.updateProjectionMatrix();
  }

  /** Where the camera is now: its target and zoom (for the motion trace). */
  get now(): { target: [number, number, number]; zoom: number } {
    const t = this.pose.target;
    return { target: [t.x, t.y, t.z], zoom: this.pose.zoom };
  }

  /** Stand at a pose at once (a drawing built again, taking up where the last one stood). */
  from(p: { target: number[]; zoom: number }): void {
    this.tween = null;
    this.place({ target: new Vector3(p.target[0], p.target[1], p.target[2]), zoom: p.zoom });
  }

  pixelsPerUnit(): number {
    return this.cam.zoom;
  }

  /** How large these groups are seen: the longer side of their extent in the view (0: none drawn). */
  span(groups: string[]): number {
    const e = this.extent(groups);
    return e ? Math.max(e.hi.x - e.lo.x, e.hi.y - e.lo.y) : 0;
  }

  /** The groups' extent in the view's right and up (null where none of them is drawn). */
  private extent(names: string[]): { lo: Vector3; hi: Vector3 } | null {
    // Each group's outermost points in the view (its box's corners where it has none), moved by its lift.
    const pts = names.flatMap((g) => {
      const b = this.bounds.get(g);
      if (!b) return [];
      const s = this.shift(g);
      return (b.ext ?? corners(b)).map((p) => [p[0] + s[0], p[1] + s[1], p[2] + s[2]] as V3);
    });
    if (!pts.length) return null;
    this.cam.position.copy(DIR).multiplyScalar(2000);
    this.cam.lookAt(0, 0, 0);
    this.cam.updateMatrixWorld();
    const inv = this.cam.matrixWorldInverse;
    const lo = new Vector3(Infinity, Infinity, 0);
    const hi = new Vector3(-Infinity, -Infinity, 0);
    for (const p of pts) {
      const v = new Vector3(p[0], p[2], -p[1]).applyMatrix4(inv);
      lo.min(v);
      hi.max(v);
    }
    return { lo, hi };
  }

  /** The pose that frames these groups (all of them where none is named), and, where a part in
   *  focus is named (`core`), close enough that it fills at least FILL of the stage's short side,
   *  set in the frame's middle. Where nothing named is drawn, the camera stays where it is. */
  fit(groups: string[], pad: number, core: string[] = []): Pose {
    const all = this.extent(groups.length ? groups : [...this.bounds.keys()]);
    if (!all) return { target: this.pose.target.clone(), zoom: this.pose.zoom };
    const { lo, hi } = all;
    // The words over the drawing's top (the trail, the card on a phone): framed below them.
    const h = Math.max(this.h * 0.4, this.h - this.inset);
    // A negative margin is a share instead: the groups' longer side at that share of the stage's
    // shorter side, set in its middle (the design's stage).
    let zoom =
      pad < 0
        ? (-pad * Math.min(this.w, h)) / Math.max(hi.x - lo.x, hi.y - lo.y)
        : Math.min(this.w / ((hi.x - lo.x) * (1 + 2 * pad)), h / ((hi.y - lo.y) * (1 + 2 * pad)));
    let [cx, cy] = [(lo.x + hi.x) / 2, (lo.y + hi.y) / 2];
    const part = core.length ? this.extent(core) : null;
    if (part) [zoom, cx, cy] = this.closer(part, zoom, [cx, cy], h);
    const right = new Vector3(1, 0, 0).applyQuaternion(this.cam.quaternion);
    const up = new Vector3(0, 1, 0).applyQuaternion(this.cam.quaternion);
    const mid = cy + (this.h - h) / 2 / zoom;
    const target = right.multiplyScalar(cx).add(up.multiplyScalar(mid));
    return { target, zoom };
  }

  /** Closer in where the part in focus would read small: its larger side at FILL of the stage's
   *  short side (never closer than the part alone framed), the frame's middle moved to the part's,
   *  so it is set in the middle with what is round it on every side. */
  private closer(part: { lo: Vector3; hi: Vector3 }, zoom: number, mid: number[], h: number): number[] {
    const [pw, ph] = [part.hi.x - part.lo.x, part.hi.y - part.lo.y];
    if (Math.max(pw, ph) <= 0) return [zoom, ...mid];
    const most = Math.min(this.w / (pw * 1.16), h / (ph * 1.16));
    const want = Math.min(most, (FILL * Math.min(this.w, this.h)) / Math.max(pw, ph));
    if (want <= zoom) return [zoom, ...mid];
    return [want, (part.lo.x + part.hi.x) / 2, (part.lo.y + part.hi.y) / 2];
  }

  private place(p: Pose): void {
    // A pose fitted to an area not laid out yet (no width, or the card covering all of it) has
    // no zoom: the camera stays where it stands until the area has a size (the flat drawing's
    // `scale(NaN)` at first load).
    if (!(p.zoom > 0 && Number.isFinite(p.zoom) && [p.target.x, p.target.y, p.target.z].every(Number.isFinite))) return;
    this.pose = { target: p.target.clone(), zoom: p.zoom };
    this.cam.position.copy(p.target).addScaledVector(DIR, 2000);
    this.cam.lookAt(p.target);
    this.cam.zoom = p.zoom;
    this.cam.updateProjectionMatrix();
  }

  /** Take these groups as what is framed, standing where it is: a resize frames them anew. */
  keep(groups: string[], pad = 0.08, core: string[] = []): void {
    this.aim = { groups, pad, core };
  }

  /** Frame these groups, moving there in `ms` (at once under reduced motion); with a part in focus
   *  (`core`), close enough that it reads. `easeOut` for a move the hand asked for on the panel
   *  (a block's door): it starts at once and settles, where a change of level eases both ways. */
  go(groups: string[], pad = 0.08, ms = 380, core: string[] = [], easeOut = false): Promise<void> {
    this.hold = false;
    this.aim = { groups, pad, core };
    const to = this.fit(groups, pad, core);
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches || ms <= 0;
    if (still) {
      this.tween = null;
      this.place(to);
      this.redraw();
      return Promise.resolve();
    }
    return new Promise((done) => {
      const from = { target: this.pose.target.clone(), zoom: this.pose.zoom };
      this.tween?.done();
      this.tween = { from, to, t0: performance.now(), ms, ease: easeOut ? out : io, done };
      this.redraw();
    });
  }

  /** Move on the tween to `now`; true while it is still moving. */
  step(now: number): boolean {
    const t = this.tween;
    if (!t) {
      this.place(this.pose);
      return false;
    }
    // A frame stamped before the move began (a rAF's time is its frame's start) is its start, never
    // a step back: the ease extrapolated there throws the zoom to 1e43 (the flat drawing's error).
    const k = Math.min(1, Math.max(0, (now - t.t0) / t.ms));
    const e = t.ease(k);
    // The zoom eases on its logarithm, so the move in and the move out read as one speed.
    const zoom = Math.exp(Math.log(t.from.zoom) + (Math.log(t.to.zoom) - Math.log(t.from.zoom)) * e);
    // The target moves with the view's width, not with time: the move is a zoom about the one
    // point that stays put on the screen, so a zoom out never swings across the product close up.
    const [a, b] = [1 / t.from.zoom, 1 / t.to.zoom];
    const w = Math.abs(b - a) > 1e-3 * Math.max(a, b) ? (1 / zoom - a) / (b - a) : e;
    this.place({ target: new Vector3().lerpVectors(t.from.target, t.to.target, w), zoom });
    if (k < 1) return true;
    this.tween = null;
    t.done();
    return false;
  }
}
