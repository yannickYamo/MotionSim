// The open block's links drawn in WebGL (links3.ts gives their runs): each a thin neon line that
// draws itself in from the giver to the taker along the copper or the cable (its way and the other
// block are said in its callout, linknotes.ts), a few dots running the flow's way. One motion for
// the whole door: the links and the block's glow come in together over LINK_MS on one ease-out,
// and go the same way; a door opened mid-motion retargets each line from where it stands, never a
// snap or a replay. Under reduced motion every change is instant, and the dots stand still (they
// are not drawn).

import { BufferGeometry, Group, Points, PointsMaterial, Vector3 } from "three";
import type { Material, Object3D } from "three";
import { Line2 } from "three/examples/jsm/lines/Line2.js";
import { LineGeometry } from "three/examples/jsm/lines/LineGeometry.js";
import { LineMaterial } from "three/examples/jsm/lines/LineMaterial.js";
import type { V3 } from "./build";
import type { Link } from "./links3";
import { LINK_MS } from "./links3";
export { LINK_MS };
import { NEON } from "./palette";

/** The door's one motion: the links drawing in and the block's glow coming up, together. */

/** The UI's strong ease-out, cubic-bezier(0.23, 1, 0.32, 1): no overshoot, settling fast. */
export function easeUi(t: number): number {
  if (t <= 0) return 0;
  if (t >= 1) return 1;
  const [x1, y1, x2, y2] = [0.23, 1, 0.32, 1];
  const bez = (s: number, a: number, b: number) => 3 * a * s * (1 - s) ** 2 + 3 * b * s * s * (1 - s) + s ** 3;
  // The curve's parameter for this time, by bisection: the x of a bezier rises with its parameter.
  let [lo, hi] = [0, 1];
  for (let i = 0; i < 24; i++) {
    const mid = (lo + hi) / 2;
    if (bez(mid, x1, x2) < t) lo = mid;
    else hi = mid;
  }
  return bez((lo + hi) / 2, y1, y2);
}

/** A value eased toward its target, retargeted from where it stands. */
export class Toward {
  k = 0;
  private from = 0;
  private to = 0;
  private t0 = 0;

  get target(): number {
    return this.to;
  }

  aim(to: number, now: number, instant: boolean): void {
    if (instant) [this.k, this.from, this.to] = [to, to, to];
    else if (to !== this.to) [this.from, this.to, this.t0] = [this.k, to, now];
  }

  /** Move on to `now`; true while still moving. */
  step(now: number): boolean {
    if (this.k === this.to) return false;
    const t = Math.min(1, Math.max(0, (now - this.t0) / LINK_MS));
    this.k = this.from + (this.to - this.from) * easeUi(t);
    if (t >= 1) this.k = this.to;
    return this.k !== this.to;
  }
}

const T = (p: V3): Vector3 => new Vector3(p[0], p[2], -p[1]);

/** The stretch of a polyline from its start to `k` of its length, and the way it heads there. */
function partOf(pts: Vector3[], k: number): { pts: Vector3[]; dir: Vector3 } {
  const lens = pts.slice(1).map((p, i) => p.distanceTo(pts[i]));
  let left = k * lens.reduce((a, b) => a + b, 0);
  const out = [pts[0].clone()];
  for (let i = 0; i < lens.length; i++) {
    const dir = pts[i + 1].clone().sub(pts[i]).normalize();
    if (left <= lens[i] || i === lens.length - 1) {
      out.push(pts[i].clone().addScaledVector(dir, Math.min(left, lens[i])));
      return { pts: out, dir };
    }
    out.push(pts[i + 1].clone());
    left -= lens[i];
  }
  return { pts: out, dir: new Vector3(1, 0, 0) };
}

interface Drawn {
  link: Link;
  k: Toward;
  runs: { pts: Vector3[]; line: Line2; mat: LineMaterial }[];
  dots: Points | null;
  /** How it was last laid: its share drawn, its strength, lit or not, and the zoom. */
  laid: string;
}

/** The line's weight, in CSS pixels whatever the zoom. */
const WEIGHT = 1.8;

/** The links on the drawing: set with the open door's, lit one at a time from its chip. */
export class LinkLayer {
  private drawn = new Map<string, Drawn>();
  private hotKey: string | null = null;
  private readonly root = new Group();
  private size: [number, number];

  constructor(
    holder: Object3D,
    size: [number, number],
    private readonly reduce: boolean,
  ) {
    this.size = size;
    this.root.renderOrder = 30;
    holder.add(this.root);
  }

  /** The open door's links: new ones draw in, gone ones draw out, kept ones stay as they are. */
  set(links: Link[], now: number, instant = false): void {
    const keep = new Set(links.map((l) => l.key));
    for (const d of this.drawn.values()) if (!keep.has(d.link.key)) d.k.aim(0, now, instant || this.reduce);
    for (const l of links) {
      let d = this.drawn.get(l.key);
      if (d && JSON.stringify(d.link.runs) !== JSON.stringify(l.runs)) {
        this.drop(d);
        d = undefined;
      }
      if (!d) {
        d = this.make(l);
        this.drawn.set(l.key, d);
      }
      d.link = l;
      d.k.aim(1, now, instant || this.reduce);
    }
  }

  /** One link lit (its chip hovered or focused), the others stepped back; null, all alike. */
  hot(key: string | null): void {
    this.hotKey = key;
  }

  resize(w: number, h: number): void {
    this.size = [w, h];
    for (const d of this.drawn.values()) for (const r of d.runs) r.mat.resolution.set(w, h);
  }

  private make(link: Link): Drawn {
    const runs = link.runs.map((r) => {
      const mat = new LineMaterial({ color: NEON.power, linewidth: WEIGHT, transparent: true, depthTest: false });
      mat.resolution.set(...this.size);
      const line = new Line2(new LineGeometry(), mat);
      line.renderOrder = 30;
      this.root.add(line);
      return { pts: r.pts.map(T), line, mat };
    });
    // The flow's dots on the main run: under reduced motion none, so nothing moves.
    let dots: Points | null = null;
    if (!this.reduce) {
      const g = new BufferGeometry().setFromPoints([0, 1, 2].map(() => new Vector3()));
      const m = new PointsMaterial({ color: NEON.lit, size: 3.4, sizeAttenuation: false, transparent: true });
      m.depthTest = false;
      dots = new Points(g, m);
      dots.renderOrder = 32;
      this.root.add(dots);
    }
    return { link, k: new Toward(), runs, dots, laid: "" };
  }

  private drop(d: Drawn): void {
    for (const r of d.runs) {
      this.root.remove(r.line);
      r.line.geometry.dispose();
      r.mat.dispose();
    }
    if (d.dots) {
      this.root.remove(d.dots);
      d.dots.geometry.dispose();
      (d.dots.material as Material).dispose();
    }
    this.drawn.delete(d.link.key);
  }

  /** Each link drawn to where its motion stands; true while any still moves. `zoom` is the
   *  camera's pixels per unit, for the arrowheads' size. */
  step(now: number, zoom: number): boolean {
    let moving = false;
    for (const d of [...this.drawn.values()]) {
      moving = d.k.step(now) || moving;
      if (d.k.k <= 0 && d.k.target === 0) {
        this.drop(d);
        continue;
      }
      this.lay(d, now, zoom);
    }
    return moving;
  }

  /** How strong a link is drawn: full while it is the one lit or none is, else stepped back. */
  private strength(key: string): number {
    return this.hotKey === null || this.hotKey === key ? 1 : 0.35;
  }

  private lay(d: Drawn, now: number, zoom: number): void {
    const k = d.k.k;
    const s = this.strength(d.link.key);
    const hot = this.hotKey === d.link.key;
    this.dotsOf(d, now, k, s);
    // The lines laid again only where they changed: their dots run every frame, they do not.
    const laid = `${k}|${s}|${hot}|${zoom}`;
    if (laid === d.laid) return;
    d.laid = laid;
    for (const r of d.runs) {
      const part = partOf(r.pts, k);
      // A new geometry for a new count of points: the renderer keeps a geometry's first count.
      r.line.geometry.dispose();
      r.line.geometry = new LineGeometry().setPositions(part.pts.flatMap((v) => [v.x, v.y, v.z]));
      r.mat.opacity = Math.min(1, k * 1.6) * s;
      r.mat.linewidth = hot ? WEIGHT * 1.5 : WEIGHT;
    }
  }

  /** The flow's dots carried along the main run, once it is drawn. */
  private dotsOf(d: Drawn, now: number, k: number, s: number): void {
    if (!d.dots) return;
    const main = d.runs[0];
    const pos = d.dots.geometry.getAttribute("position");
    for (let i = 0; i < pos.count; i++) {
      const v = partOf(main.pts, ((now / 1800 + i / pos.count) % 1) * k).pts.at(-1)!;
      pos.setXYZ(i, v.x, v.y, v.z);
    }
    pos.needsUpdate = true;
    (d.dots.material as PointsMaterial).opacity = k >= 1 ? s : 0;
  }

  /** Whether any link is drawn (the frame loop runs on while the dots do). */
  get shown(): boolean {
    return this.drawn.size > 0;
  }

  dispose(): void {
    for (const d of [...this.drawn.values()]) this.drop(d);
    this.root.removeFromParent();
  }
}

/** The lit block's glow comes up with its links: each glow just shown starts from nothing and
 *  eases to its own opacity on the same motion. */
export class GlowFade {
  private fading = new Map<LineMaterial, { to: number; k: Toward }>();

  constructor(private readonly reduce: boolean) {}

  /** The glows as painted now: those newly shown fade in. `was` is which were shown before. */
  shown(glows: { visible: boolean; material: LineMaterial }[], was: Set<LineMaterial>, now: number): void {
    if (this.reduce) return;
    for (const g of glows) {
      if (!g.visible || was.has(g.material)) continue;
      const k = new Toward();
      k.aim(1, now, false);
      this.fading.set(g.material, { to: g.material.opacity, k });
      g.material.opacity = 0;
    }
  }

  step(now: number): boolean {
    for (const [m, f] of this.fading) {
      const moving = f.k.step(now);
      m.opacity = f.to * f.k.k;
      if (!moving) this.fading.delete(m);
    }
    return this.fading.size > 0;
  }
}

/** The door's lights on a drawing: its links and the lit block's glow, on the one motion. */
export class Lights {
  readonly links: LinkLayer;
  private readonly glows: GlowFade;

  constructor(holder: Object3D, size: [number, number], reduce: boolean) {
    this.links = new LinkLayer(holder, size, reduce);
    this.glows = new GlowFade(reduce);
  }

  /** Both moved on to `now`; true while either still moves. */
  step(now: number, zoom: number): boolean {
    return [this.links.step(now, zoom), this.glows.step(now)].some(Boolean);
  }

  /** Paint, and fade in each glow the paint showed. */
  paint(glows: { visible: boolean; material: LineMaterial }[], paint: () => void): void {
    const was = new Set(glows.filter((g) => g.visible).map((g) => g.material));
    paint();
    this.glows.shown(glows, was, performance.now());
  }

  /** The model's own presses for its links, each drawn at once by `redraw`. */
  methods(redraw: () => void): {
    links: (set: Link[], instant?: boolean) => void;
    hotLink: (key: string | null) => void;
  } {
    return {
      links: (set, instant = false) => {
        this.links.set(set, performance.now(), instant);
        redraw();
      },
      hotLink: (key) => {
        this.links.hot(key);
        redraw();
      },
    };
  }
}
