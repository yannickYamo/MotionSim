// A modelled part's faces in WebGL: what hides the lines behind it and what a press finds, as a
// box or a cylinder is for a part drawn by hand. Seen from both sides: a blade or a fin is a
// surface with no thickness.

import { BufferAttribute, BufferGeometry, DoubleSide, Mesh } from "three";
import type { MeshBasicMaterial } from "three";

export function modelledMesh(pos: Float32Array, index: Uint32Array, fill: MeshBasicMaterial): Mesh {
  const g = new BufferGeometry();
  g.setAttribute("position", new BufferAttribute(pos, 3));
  g.setIndex(new BufferAttribute(index, 1));
  fill.side = DoubleSide;
  return new Mesh(g, fill);
}
