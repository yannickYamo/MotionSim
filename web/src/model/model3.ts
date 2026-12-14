// What the page asks of a drawn model, whichever draws it: WebGL (render3.ts) or the flat SVG
// fallback (rendersvg.ts) on a machine without it.

import type { V3 } from "./build";
import type { Link } from "./links3";
import type { InsetBox } from "./inset3";

export interface CameraLike {
  /** Frame these groups (all where none is named), moving there in `ms`. */
  go(groups: string[], pad?: number, ms?: number, core?: string[], easeOut?: boolean): Promise<void>;
  /** Pixels at the top that the words cover: what is framed goes below them. */
  inset: number;
  /** A move is about to start: the area resizing keeps the pose until it does. */
  hold: boolean;
  /** How large these groups are seen: the longer side of their extent in the view. */
  span(groups: string[]): number;
  /** Take these groups as what is framed without moving (a drawing built again, standing still). */
  keep(groups: string[], pad?: number, core?: string[]): void;
}

export interface Model3 {
  readonly camera: CameraLike;
  /** Light these groups (or none), tint each group by its state, and step the case back up close.
   *  In `focus`, the lit groups take the power neon and everything else steps back. */
  paint(lit: string[], states: Record<string, string>, near: boolean, focus?: boolean): void;
  /** The entrance: the product's lines draw themselves in over `ms`, once (not under reduced motion). */
  enter(ms: number, from?: number): void;
  /** The open door's links (links3.ts): new ones draw in, gone ones out, on the door's one
   *  motion; `instant` where they stand already drawn (a drawing built again). */
  links(set: Link[], instant?: boolean): void;
  /** One link lit (its chip hovered), the others stepped back; null, all alike. */
  hotLink(key: string | null): void;
  /** Lift the board out of the product (1) or set it back in (0), in `ms`. */
  lift(k: number, ms: number): Promise<void>;
  /** Open a stack of boards apart (1), tied by light, or close it (0), in `ms`. */
  open(k: number, ms: number): Promise<void>;
  /** The door under a point of the host, or null. */
  pick(x: number, y: number): string | null;
  /** Where a point of the model is in the host, in CSS pixels; `board` for a point that lifts with it. */
  project(p: V3, board?: boolean): [number, number];
  /** The detail inset: these groups (the board) drawn again in a box of the stage, or none.
   *  True where it draws them: the flat drawing has no inset, and a group it does not hold is not drawn. */
  inset(groups: string[] | null, card: InsetBox | null, view: InsetBox | null): boolean;
  /** Where a point of the model is drawn in the inset, in the host's pixels; null with none. */
  projectInset(p: V3): [number, number] | null;
  resize(): void;
  dispose(): void;
  /** Where the drawing stands now: the camera, the lift, the stack's opening, and how much of the
   *  entrance is drawn (1 when done). Read by a rebuild (resume) and by the motion trace. */
  trace(): Pose3;
  /** Take up where another drawing of the same product stood (its camera, lift and opening), so
   *  a rebuild eases on from there instead of cutting. */
  resume(was: Pose3): void;
}

/** Where a drawing stands: its camera, its lift, its stack's opening, how much of its entrance is drawn. */
export interface Pose3 {
  camera: { target: number[]; zoom: number };
  lift: number;
  open: number;
  drawn: number;
}

/** The entrance's ease: out, strong at the start, settling. */
export const easeOut = (t: number): number => 1 - Math.pow(1 - t, 3);

const ease = (t: number): number => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

/** The board's lift as it moves: eased between where it was and where it goes. */
export class LiftTween {
  k = 0;
  private from = 0;
  private to = 0;
  private t0 = 0;
  private ms = 0;
  private done: (() => void) | null = null;

  /** The lift it is going to, for the camera to frame. */
  get target(): number {
    return this.to;
  }

  /** Stand at `k` at once, as a drawing built again takes up where the last one was. */
  set(k: number): void {
    this.done?.();
    this.done = null;
    [this.k, this.from, this.to] = [k, k, k];
  }

  start(to: number, ms: number, now: number): Promise<void> {
    this.done?.();
    this.from = this.k;
    this.to = to;
    this.t0 = now;
    this.ms = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : ms;
    return new Promise((r) => (this.done = r));
  }

  /** Move on to `now`; true while it is still moving. */
  step(now: number): boolean {
    if (!this.done) return false;
    const t = this.ms > 0 ? Math.min(1, Math.max(0, (now - this.t0) / this.ms)) : 1;
    this.k = this.from + (this.to - this.from) * ease(t);
    if (t < 1) return true;
    const d = this.done;
    this.done = null;
    d();
    return false;
  }
}

/** A point of the board where the lift has carried it. */
export const lifted = (p: V3, lift: V3, k: number): V3 => [p[0] + lift[0] * k, p[1] + lift[1] * k, p[2] + lift[2] * k];

/** The strip under the model that holds its doors, in CSS pixels. */
export const STRIP = 56;

/** The drawing's area in the host: all of it but the doors' strip (taller on a phone). */
export const areaOf = (host: HTMLElement): [number, number] => {
  const strip = host.querySelector<HTMLElement>(".model-doors")?.offsetHeight || STRIP;
  return [host.clientWidth || 760, Math.max(120, (host.clientHeight || 486) - strip)];
};

/** Where a group is moved by a stack's opening, at `k`: an upper board's groups rise with it. */
export function deckShift(model: { decks: { groups: string[]; spread: V3 }[] }, group: string, k: number): V3 {
  const i = model.decks.findIndex((d) => d.groups.includes(group));
  return i < 0 ? [0, 0, 0] : lifted([0, 0, 0], model.decks[i].spread, k);
}

/** Whether the GL is drawn on the processor (no graphics card): there every fat line's pixels are
 *  paid on the CPU, and a pixel ratio of 2 would pay them four times. */
export function softwareGL(gl: WebGLRenderingContext | WebGL2RenderingContext): boolean {
  const info = gl.getExtension("WEBGL_debug_renderer_info");
  const name = info ? String(gl.getParameter(info.UNMASKED_RENDERER_WEBGL)) : "";
  return /swiftshader|llvmpipe|software/i.test(name);
}

/** Whether the drawing is on the screen, kept by an observer; `onShown` when it comes back. */
export function watchShown(host: HTMLElement, onShown: () => void): { shown: boolean; stop: () => void } {
  const out = { shown: true, stop: () => seen.disconnect() };
  const seen = new IntersectionObserver(([e]) => {
    out.shown = !!e?.isIntersecting;
    if (out.shown) onShown();
  });
  seen.observe(host);
  return out;
}
