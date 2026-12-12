// A stack's boards opened apart in WebGL: each upper board on its own holder inside the board's
// rig, risen along the boards' normal as the stack opens, and the lit ties drawn from the base
// to each board as it rises (the layers lifted apart, tied by light). Closed, nothing shows.

import { Group, Vector3 } from "three";
import { Line2 } from "three/examples/jsm/lines/Line2.js";
import { LineGeometry } from "three/examples/jsm/lines/LineGeometry.js";
import { LineMaterial } from "three/examples/jsm/lines/LineMaterial.js";
import type { V3 } from "./build";
import { lifted } from "./model3";
import { TIE } from "./palette";
import type { SceneModel } from "./scene";

/** The model's axes in three's: z up becomes y up. */
const T = (p: V3): Vector3 => new Vector3(p[0], p[2], -p[1]);

export interface Decks {
  holders: Group[];
  /** The group each deck's parts are held in, by the group's name. */
  of: Map<string, Group>;
  ties: { line: Line2; mat: LineMaterial; deck: number; a: V3; b: V3 }[];
}

/** Each deck's holder in the rig, and its ties (hidden until the stack opens). */
export function makeDecks(model: SceneModel, rig: Group, w: number, h: number): Decks {
  const out: Decks = { holders: [], of: new Map(), ties: [] };
  model.decks.forEach((d, i) => {
    const g = new Group();
    rig.add(g);
    out.holders.push(g);
    for (const name of d.groups) out.of.set(name, g);
    for (const [a, b] of d.ties) {
      const mat = new LineMaterial({ color: TIE, linewidth: 1.4, transparent: true, opacity: 0 });
      mat.resolution.set(w, h);
      const line = new Line2(new LineGeometry().setPositions([0, 0, 0, 0, 0, 1]), mat);
      line.visible = false;
      line.renderOrder = 12;
      // The ties are the rig's: they lift with the board, and each runs from the base to its deck.
      rig.add(line);
      out.ties.push({ line, mat, deck: i, a, b });
    }
  });
  return out;
}

/** The decks opened to `k` (0 closed, 1 open), their ties stretched to them. */
export function layDecks(model: SceneModel, decks: Decks, k: number): void {
  decks.holders.forEach((g, i) => g.position.copy(T(lifted([0, 0, 0], model.decks[i].spread, k))));
  for (const t of decks.ties) {
    const b = lifted(t.b, model.decks[t.deck].spread, k);
    t.line.geometry.setPositions([...T(t.a).toArray(), ...T(b).toArray()]);
    t.line.computeLineDistances();
    t.line.visible = k > 0.02;
    t.mat.opacity = Math.min(1, k * 1.4) * 0.9;
  }
}

/** The ties' lines at the drawing's size. */
export const sizeDecks = (decks: Decks, w: number, h: number): void => {
  for (const t of decks.ties) t.mat.resolution.set(w, h);
};
