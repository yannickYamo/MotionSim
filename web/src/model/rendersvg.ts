// The product model drawn flat, for a machine without hardware WebGL: the same lines in the same
// isometric view, projected once into SVG paths, so a move of the camera is one transform on a
// group and holds 60 fps in software. No faces hide what is behind, and nothing glows; the board's
// top is the same picture, laid on by an affine transform; the board lifts on its own group.

import { OrthographicCamera, Vector3 } from "three";
import { placed } from "./build";
import type { V3 } from "./build";
import { drawArt } from "./boardart";
import { routeOf } from "./scene";
import type { SceneModel } from "./scene";
import { NEON, TIE, cableInk, inkOf, tierInk, weightOf } from "./palette";
import { Camera3 } from "./camera3";
import { LiftTween, areaOf, deckShift, lifted } from "./model3";
import type { Model3, Pose3 } from "./model3";
import type { Link } from "./links3";

const NS = "http://www.w3.org/2000/svg";

/** The isometric view's plane: a point's (x, y) on it, y down, in mm. */
function viewOf(): (p: V3) => [number, number] {
  const cam = new OrthographicCamera(-1, 1, 1, -1, -20000, 20000);
  cam.position.set(1, 1, -1).normalize().multiplyScalar(2000);
  cam.lookAt(0, 0, 0);
  cam.updateMatrixWorld();
  const inv = cam.matrixWorldInverse.clone();
  return (p) => {
    const v = new Vector3(p[0], p[2], -p[1]).applyMatrix4(inv);
    return [v.x, -v.y];
  };
}

function el<K extends keyof SVGElementTagNameMap>(name: K, attrs: Record<string, string>): SVGElementTagNameMap[K] {
  const e = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
}

/** Every bucket of lines as one path, projected once. */
function paths(
  model: SceneModel,
  view: (p: V3) => [number, number],
  root: SVGGElement,
  rig: SVGGElement,
  decks: SVGGElement[],
) {
  const out: { group: string; lod: number; tier: string; path: SVGPathElement }[] = [];
  for (const { group, lod, tier, xyz } of model.built.lines.values()) {
    let d = "";
    for (let i = 0; i < xyz.length; i += 6) {
      const [ax, ay] = view([xyz[i], xyz[i + 1], xyz[i + 2]]);
      const [bx, by] = view([xyz[i + 3], xyz[i + 4], xyz[i + 5]]);
      d += `M${ax.toFixed(1)} ${ay.toFixed(1)}L${bx.toFixed(1)} ${by.toFixed(1)}`;
    }
    const path = el("path", {
      d,
      fill: "none",
      "vector-effect": "non-scaling-stroke",
      stroke: tierInk(inkOf(group, null), tier),
      "stroke-width": String(weightOf(group, lod, tier)),
    });
    const deck = model.decks.findIndex((dk) => dk.groups.includes(group));
    (deck >= 0 ? decks[deck] : model.boardGroups.includes(group) ? rig : root).append(path);
    out.push({ group, lod, tier, path });
  }
  return out;
}

/** The board's top: its picture, mapped onto the board's face in the view. */
function boardImage(model: SceneModel, view: (p: V3) => [number, number]): SVGImageElement {
  const canvas = document.createElement("canvas");
  const s = Math.min(12, 2048 / Math.max(model.art.width, 1));
  drawArt(canvas, model.art, s);
  const { origin: o, scale: k, size, facing } = model.board;
  const O = view(o);
  const X = view(placed([1, 0, 0], o, k, facing)).map((v, i) => v - O[i]);
  const Y = view(placed([0, 1, 0], o, k, facing)).map((v, i) => v - O[i]);
  const e = [O[0] + size[1] * Y[0], O[1] + size[1] * Y[1]];
  const m = [X[0] / s, X[1] / s, -Y[0] / s, -Y[1] / s, e[0], e[1]].map((v) => v.toFixed(4)).join(" ");
  return el("image", {
    href: canvas.toDataURL(),
    width: String(canvas.width),
    height: String(canvas.height),
    transform: `matrix(${m})`,
  });
}

/** Each door's box in the view, for a press to find. */
function doorBoxes(model: SceneModel, view: (p: V3) => [number, number]) {
  const out: { door: string; board: boolean; lo: number[]; hi: number[]; area: number }[] = [];
  for (const [group, b] of model.built.bounds) {
    const door = model.groupDoor[group];
    if (!door) continue;
    const pts = Array.from({ length: 8 }, (_, k) =>
      view([k & 1 ? b.max[0] : b.min[0], k & 2 ? b.max[1] : b.min[1], k & 4 ? b.max[2] : b.min[2]]),
    );
    const lo = [Math.min(...pts.map((p) => p[0])), Math.min(...pts.map((p) => p[1]))];
    const hi = [Math.max(...pts.map((p) => p[0])), Math.max(...pts.map((p) => p[1]))];
    out.push({ door, board: model.boardGroups.includes(group), lo, hi, area: (hi[0] - lo[0]) * (hi[1] - lo[1]) });
  }
  return out.sort((a, b) => a.area - b.area);
}

/** The drawing's elements: the view's root, the board's rig, its lines and its cables. */
function drawing(host: HTMLElement, model: SceneModel, view: (p: V3) => [number, number]) {
  const svg = el("svg", { class: "model-canvas model-flat", "aria-hidden": "true" });
  const root = el("g", {});
  const rig = el("g", {});
  const wires = el("g", {});
  // The open door's links: drawn whole, their arrowheads where they arrive (links3.ts).
  const link = el("g", { class: "model-flat-links", fill: "none", stroke: NEON.power });
  svg.append(root);
  root.append(rig, wires, link);
  const image = boardImage(model, view);
  rig.append(image);
  // A stack's upper boards on their own groups, and the ties drawn to them as the stack opens.
  const decks = model.decks.map(() => el("g", {}));
  rig.append(...decks);
  const ties = model.decks.flatMap((dk, i) =>
    dk.ties.map(([a, b]) => {
      const p = el("path", {
        fill: "none",
        stroke: TIE,
        "stroke-width": "1.4",
        "vector-effect": "non-scaling-stroke",
      });
      rig.append(p);
      return { p, deck: i, a, b };
    }),
  );
  const lines = paths(model, view, root, rig, decks);
  const cables = model.cables.map((c) => {
    const p = el("path", { fill: "none", "stroke-width": "2", "vector-effect": "non-scaling-stroke" });
    wires.append(p);
    return { c, p };
  });
  host.prepend(svg);
  return { svg, root, rig, lines, cables, image, link, decks, ties };
}

class FlatModel implements Model3 {
  readonly camera: Camera3;
  private readonly view = viewOf();
  private readonly cam = new OrthographicCamera(-1, 1, 1, -1, -20000, 20000);
  private readonly tween = new LiftTween();
  private readonly opening = new LiftTween();
  private readonly d: ReturnType<typeof drawing>;
  private readonly boxes: ReturnType<typeof doorBoxes>;
  private size = [760, 430];
  private raf = 0;
  private pose = { tx: 0, ty: 0, z: 1 };

  constructor(
    private readonly host: HTMLElement,
    private readonly model: SceneModel,
  ) {
    this.d = drawing(host, model, this.view);
    this.boxes = doorBoxes(model, this.view);
    this.camera = new Camera3(this.cam, model.built.bounds, () => this.frame(performance.now()));
    this.camera.shift = (g) =>
      model.boardGroups.includes(g)
        ? lifted(deckShift(model, g, this.opening.target), model.lift, this.tween.target)
        : [0, 0, 0];
    this.size = areaOf(host);
    this.camera.size(this.size[0], this.size[1]);
    this.frame(performance.now());
  }

  private frame(now: number): void {
    const { model, view, d, size } = this;
    const moving = this.camera.step(now);
    // Both stepped every frame: a lift standing still must not hold the stack's opening back.
    const lifting = [this.tween.step(now), this.opening.step(now)].some(Boolean);
    const t = new Vector3().copy(this.cam.position).sub(new Vector3(1, 1, -1).normalize().multiplyScalar(2000));
    const [tx, ty] = view([t.x, -t.z, t.y]);
    this.pose = { tx, ty, z: this.cam.zoom };
    d.root.setAttribute(
      "transform",
      `translate(${size[0] / 2} ${size[1] / 2}) scale(${this.pose.z}) translate(${-tx} ${-ty})`,
    );
    const [lx, ly] = view(lifted([0, 0, 0], model.lift, this.tween.k));
    d.rig.setAttribute("transform", `translate(${lx} ${ly})`);
    this.layDecks();
    for (const { c, p } of d.cables) {
      const run = routeOf(lifted(c.a, model.lift, this.tween.k), c.z).map(view);
      p.setAttribute("d", run.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join(""));
    }
    const z = this.pose.z;
    for (const l of d.lines) l.path.style.display = l.lod === 0 || (l.lod === 1 ? z > 1.2 : z > 4) ? "" : "none";
    cancelAnimationFrame(this.raf);
    if (moving || lifting) this.raf = requestAnimationFrame((n) => this.frame(n));
  }

  paint(lit: string[], states: Record<string, string>, near: boolean, focus = false): void {
    for (const l of this.d.lines) {
      const on = lit.includes(l.group);
      const off = states[l.group] === "off" ? "off" : this.model.boardGroups.includes(l.group) ? "back" : "dim";
      const state = focus ? (on ? "focus" : off) : on ? "lit" : (states[l.group] ?? null);
      l.path.setAttribute("stroke", tierInk(inkOf(l.group, state, near), l.tier));
      l.path.setAttribute("stroke-width", String(weightOf(l.group, l.lod, l.tier) * (on ? 1.4 : 1)));
    }
    // A cable is drawn only while its door is lit: at rest the product reads without its harness.
    for (const { c, p } of this.d.cables) {
      p.setAttribute("stroke", focus ? NEON.power : cableInk(c.kind));
      p.style.display = lit.includes(c.door) ? "" : "none";
    }
    this.d.image.style.opacity = focus && !lit.includes("board") ? "0.55" : "";
  }

  links(set: Link[]): void {
    const g = this.d.link;
    g.replaceChildren();
    for (const l of set)
      for (const r of l.runs) {
        const pts = r.pts.map(this.view);
        const d = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join("");
        g.append(
          el("path", { d, "data-link-key": l.key, "stroke-width": "1.6", "vector-effect": "non-scaling-stroke" }),
        );
        if (r.head) g.append(this.head(pts, l.key));
      }
  }

  /** An arrowhead at a run's end, pointing the way it arrives, a fixed size on the screen. */
  private head(pts: [number, number][], key: string): SVGElement {
    const [a, b] = [pts[pts.length - 2], pts[pts.length - 1]];
    const k = 8 / this.pose.z;
    const ang = Math.atan2(b[1] - a[1], b[0] - a[0]);
    const at = (t: number, r: number) =>
      `${(b[0] + Math.cos(ang + t) * r).toFixed(2)} ${(b[1] + Math.sin(ang + t) * r).toFixed(2)}`;
    return el("path", {
      d: `M${at(Math.PI - 0.45, k)}L${b[0].toFixed(2)} ${b[1].toFixed(2)}L${at(Math.PI + 0.45, k)}`,
      "data-link-key": key,
      "stroke-width": "1.6",
      "vector-effect": "non-scaling-stroke",
    });
  }

  hotLink(key: string | null): void {
    for (const p of this.d.link.querySelectorAll<SVGElement>("[data-link-key]")) {
      const on = key === null || p.getAttribute("data-link-key") === key;
      p.setAttribute("stroke-opacity", on ? "1" : "0.35");
    }
  }

  enter(ms: number, from = 0): void {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    // Each path draws itself in along its length, once.
    for (const l of this.d.lines) {
      l.path.setAttribute("pathLength", "1");
      l.path.animate(
        { strokeDasharray: ["0 1", "1 0"] },
        { duration: ms, delay: -from * ms, easing: "cubic-bezier(0.23, 1, 0.32, 1)" },
      );
    }
  }

  /** The stack's upper boards opened to where the tween is, their ties stretched to them. */
  private layDecks(): void {
    const { model, view, d } = this;
    const k = this.opening.k;
    const [ox, oy] = view([0, 0, 0]);
    d.decks.forEach((g, i) => {
      const [x, y] = view(lifted([0, 0, 0], model.decks[i].spread, k));
      g.setAttribute("transform", `translate(${x - ox} ${y - oy})`);
    });
    for (const t of d.ties) {
      const [a, b] = [view(t.a), view(lifted(t.b, model.decks[t.deck].spread, k))];
      t.p.setAttribute(
        "d",
        k > 0.02 ? `M${a[0].toFixed(1)} ${a[1].toFixed(1)}L${b[0].toFixed(1)} ${b[1].toFixed(1)}` : "",
      );
      t.p.setAttribute("stroke-opacity", (Math.min(1, k * 1.4) * 0.9).toFixed(2));
    }
  }

  open(k: number, ms: number): Promise<void> {
    if (!this.model.decks.length || k === this.opening.target) return Promise.resolve();
    const done = this.opening.start(k, ms, performance.now());
    this.frame(performance.now());
    return done;
  }

  lift(k: number, ms: number): Promise<void> {
    const done = this.tween.start(k, ms, performance.now());
    this.frame(performance.now());
    return done;
  }

  pick(x: number, y: number): string | null {
    const { pose, size } = this;
    const [vx, vy] = [(x - size[0] / 2) / pose.z + pose.tx, (y - size[1] / 2) / pose.z + pose.ty];
    const [lx, ly] = this.view(lifted([0, 0, 0], this.model.lift, this.tween.k));
    const hit = this.boxes.find((b) => {
      const [ox, oy] = b.board ? [lx, ly] : [0, 0];
      return vx >= b.lo[0] + ox && vx <= b.hi[0] + ox && vy >= b.lo[1] + oy && vy <= b.hi[1] + oy;
    });
    return hit?.door ?? null;
  }

  project(p: V3, board = false): [number, number] {
    const [vx, vy] = this.view(board ? lifted(p, this.model.lift, this.tween.k) : p);
    const { pose, size } = this;
    return [(vx - pose.tx) * pose.z + size[0] / 2, (vy - pose.ty) * pose.z + size[1] / 2];
  }

  trace() {
    return { camera: this.camera.now, lift: this.tween.k, open: this.opening.k, drawn: 1 };
  }

  resume(was: Pose3): void {
    this.camera.from(was.camera);
    this.tween.set(was.lift);
    this.opening.set(was.open);
    this.frame(performance.now());
  }

  /** The flat drawing has no inset: the links' callouts are set on the drawing itself. */
  inset(): boolean {
    return false;
  }
  projectInset(): null {
    return null;
  }
  resize(): void {
    this.size = areaOf(this.host);
    this.camera.size(this.size[0], this.size[1]);
    this.frame(performance.now());
  }

  dispose(): void {
    cancelAnimationFrame(this.raf);
    this.d.svg.remove();
  }
}

export const mount = (host: HTMLElement, model: SceneModel): Model3 => new FlatModel(host, model);
