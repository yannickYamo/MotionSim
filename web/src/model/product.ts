// What a product tells the model: its size, where its motors sit, the board it is built with and
// where that board sits, and where its cables go. Every product and its board are drawn in real
// millimetres: the board is never scaled to fit.

import { Builder } from "./build";
import type { Axis, V3 } from "./build";
import type { BoardForm } from "./boardform";

export interface MotorPlace {
  at: V3;
  axis: Axis;
  /** The motor's overall size (its diameter, about), in mm. */
  size: number;
}

/** A cable from the board (its output, its input, or a stage's inlet) to a point of the product. */
export interface CableSpec {
  from: "out" | "input" | `inlet:${string}`;
  to: V3;
  kind: "phase" | "power" | "dc" | "ac";
  /** The door that lights it. */
  door: string;
}

/** A product modelled in a modelling tool (tools/model3d), loaded as a model where WebGL draws:
 *  its file, and the drawing's group each of its named parts is drawn and lit as (its own name
 *  where none is given). */
export interface ModelSpec {
  id: string;
  groups: Record<string, string>;
  /** Where the model's own origin stands in the product, where not at the product's. */
  at?: V3;
  /** The named parts this unit has none of (an array it was not given, a charger post too many). */
  without?: string[];
  /** What the product view frames once the model is drawn, where the model is a section of what
   *  the lines drawn by hand show whole. */
  view?: [V3, V3];
}

export interface ProductSpec {
  size: V3;
  motors: MotorPlace[];
  /** The board this product is built with, where it sits, and the housing that holds it. */
  board: BoardForm;
  cables: CableSpec[];
  /** Groups of the product that belong to a door (the battery to the source, the array to the solar stage). */
  doorOf: Record<string, string>;
  /** Where the product view is framed, where not the whole product: a corner of it in the box. */
  view?: [V3, V3];
  /** Its modelled form: drawn in place of the lines above where the model is loaded. */
  model?: ModelSpec;
}

/** A closed outline through the points. */
export const loop = (b: Builder, pts: V3[]): void => b.poly(pts, true);

/** A rectangle on a face: on the front (y fixed), from (x0, z0) to (x1, z1). */
export function front(b: Builder, y: number, x0: number, z0: number, x1: number, z1: number): void {
  loop(b, [
    [x0, y, z0],
    [x1, y, z0],
    [x1, y, z1],
    [x0, y, z1],
  ]);
}

/** A rectangle on a side (x fixed), from (y0, z0) to (y1, z1). */
export function side(b: Builder, x: number, y0: number, z0: number, y1: number, z1: number): void {
  loop(b, [
    [x, y0, z0],
    [x, y1, z0],
    [x, y1, z1],
    [x, y0, z1],
  ]);
}

/** Louvres or slots: `n` short lines across a rectangle on the front. */
export function slots(b: Builder, y: number, rect: [number, number, number, number], n: number): void {
  const [x0, z0, x1, z1] = rect;
  for (let k = 0; k < n; k++) {
    const z = z0 + ((z1 - z0) * (k + 0.5)) / n;
    b.seg([x0, y, z], [x1, y, z]);
  }
}

/** A case: its edges and the glass that dims what is inside it. */
export function caseOf(b: Builder, at: V3, size: V3, opaque = false): void {
  b.box(at, size, false);
  b.glass(at, size, opaque);
}
