// A product modelled in a modelling tool (tools/model3d: headless Blender, exported as GLB), drawn
// in the drawing's own look: its edges taken from its mesh as lines in the three tiers, its faces
// hiding what is behind them. Fetched with the 3-D drawing, only for a product that has a model.
//
// The lines of a mesh, for the drawing's one fixed view: its outline (an edge between a face
// turned to the viewer and one turned away) is the heavy tier, a crease (two faces meeting past
// an angle) the edge tier, and a mesh marked fine (fins, louvres, a guard's rings) the fine tier.
// A wire (a mesh of edges alone) is drawn as it is and hides nothing.

import type { BufferGeometry, Mesh, Object3D } from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { growBounds } from "./build";
import type { Bounds, Solid, Tier, V3 } from "./build";
import type { SceneModel } from "./scene";
import car from "./assets/car.glb?url";
import hammerDrill from "./assets/hammer-drill.glb?url";
import outdoorUnit from "./assets/outdoor-unit.glb?url";
import homeBattery from "./assets/home-battery.glb?url";
import solarHome from "./assets/solar-home.glb?url";
import siteUnit from "./assets/site-unit.glb?url";
import powerStation from "./assets/power-station.glb?url";
import quadcopter from "./assets/quadcopter.glb?url";
import robotJoint from "./assets/robot-joint.glb?url";
import plainDrive from "./assets/plain-drive.glb?url";
import vacuumCleaner from "./assets/vacuum-cleaner.glb?url";
import washingMachine from "./assets/washing-machine.glb?url";

const FILES: Record<string, string> = {
  "outdoor-unit": outdoorUnit,
  "home-battery": homeBattery,
  "solar-home": solarHome,
  "site-unit": siteUnit,
  "power-station": powerStation,
  "robot-joint": robotJoint,
  "hammer-drill": hammerDrill,
  quadcopter,
  car,
  "plain-drive": plainDrive,
  "vacuum-cleaner": vacuumCleaner,
  "washing-machine": washingMachine,
};

/** The way to the viewer, in the model's frame (camera3.ts looks from there). */
const VIEW: V3 = [1, 1, 1].map((v) => v / Math.sqrt(3)) as V3;
/** The angle past which two faces' edge is drawn, where the mesh names none (degrees). */
const CREASE = 30;

/** A part's lines by tier (in the model's millimetres, z up) and its faces (as the scene holds them). */
export interface Part {
  name: string;
  lines: Record<Tier, number[]>;
  faces: { pos: Float32Array; index: Uint32Array }[];
}

/** One mesh's points joined where they are the same point, and its triangles over them. */
function welded(g: BufferGeometry, at: Object3D): { pts: number[]; tris: number[] } {
  const p = g.getAttribute("position").clone().applyMatrix4(at.matrixWorld);
  const ids = new Map<string, number>();
  const pts: number[] = [];
  const of: number[] = [];
  for (let i = 0; i < p.count; i++) {
    // The file's frame is the scene's (y up); the model's is z up.
    const q = [p.getX(i), -p.getZ(i), p.getY(i)];
    const key = q.map((v) => Math.round(v * 100)).join(",");
    let id = ids.get(key);
    if (id === undefined) {
      id = pts.length / 3;
      ids.set(key, id);
      pts.push(...q);
    }
    of.push(id);
  }
  const index = g.getIndex();
  const tris = index ? Array.from(index.array, (i) => of[i]) : of;
  return { pts, tris };
}

const at = (pts: number[], i: number): V3 => [pts[3 * i], pts[3 * i + 1], pts[3 * i + 2]];

/** A triangle's normal, or null where it has no area. */
function normalOf(a: V3, b: V3, c: V3): V3 | null {
  const [u, v] = [b.map((x, k) => x - a[k]), c.map((x, k) => x - a[k])];
  const n: V3 = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
  const len = Math.hypot(...n);
  return len > 1e-9 ? [n[0] / len, n[1] / len, n[2] / len] : null;
}

const dot = (a: V3, b: V3): number => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/** Each edge of the triangles with the normals of the faces that meet on it. */
function edgesOf(pts: number[], tris: number[]): Map<number, { a: number; b: number; n: V3[] }> {
  const edges = new Map<number, { a: number; b: number; n: V3[] }>();
  const count = pts.length / 3;
  for (let t = 0; t < tris.length; t += 3) {
    const ids = [tris[t], tris[t + 1], tris[t + 2]];
    const n = normalOf(at(pts, ids[0]), at(pts, ids[1]), at(pts, ids[2]));
    if (!n) continue;
    for (let k = 0; k < 3; k++) {
      const [a, b] = [ids[k], ids[(k + 1) % 3]];
      const key = Math.min(a, b) * count + Math.max(a, b);
      const e = edges.get(key);
      if (e) e.n.push(n);
      else edges.set(key, { a, b, n: [n] });
    }
  }
  return edges;
}

/** The tier an edge is drawn in, or null where it is not drawn: an outline, a crease, or the rim of
 *  a surface; never an edge turned away on a closed body, nor one inside a smooth or flat face. */
function tierOf(n: V3[], sheet: boolean, crease: number): Tier | null {
  if (n.length !== 2) return "edge";
  const [f0, f1] = [dot(n[0], VIEW) > 0, dot(n[1], VIEW) > 0];
  if (f0 !== f1) return "sil";
  if (!sheet && !f0 && !f1) return null;
  return dot(n[0], n[1]) < crease ? "edge" : null;
}

/** One mesh's lines into its part, and its faces. */
function takeMesh(part: Part, m: Mesh): void {
  const { pts, tris } = welded(m.geometry, m);
  const data = m.userData as { tier?: string; sheet?: number; crease?: number };
  const push = (tier: Tier, a: number, b: number): void => {
    part.lines[data.tier === "fine" ? "fine" : tier].push(...at(pts, a), ...at(pts, b));
  };
  if ((m as Object3D & { isLineSegments?: boolean }).isLineSegments) {
    for (let i = 0; i + 1 < tris.length; i += 2) push("edge", tris[i], tris[i + 1]);
    return;
  }
  const crease = Math.cos(((data.crease ?? CREASE) * Math.PI) / 180);
  for (const e of edgesOf(pts, tris).values()) {
    const tier = tierOf(e.n, !!data.sheet, crease);
    if (tier) push(tier, e.a, e.b);
  }
  const pos = m.geometry.getAttribute("position").clone().applyMatrix4(m.matrixWorld);
  const index = m.geometry.getIndex();
  part.faces.push({
    pos: new Float32Array(pos.array),
    index: index ? new Uint32Array(index.array) : Uint32Array.from({ length: pos.count }, (_, i) => i),
  });
}

/** The file's named parts: each node under its root, with every mesh under it. */
async function load(id: string): Promise<Part[]> {
  const gltf = await new GLTFLoader().loadAsync(FILES[id]);
  gltf.scene.updateMatrixWorld(true);
  const root = gltf.scene.children.length === 1 ? gltf.scene.children[0] : gltf.scene;
  return root.children.map((node) => {
    const part: Part = { name: node.name, lines: { sil: [], edge: [], fine: [] }, faces: [] };
    node.traverse((o) => {
      const m = o as Mesh;
      if (m.geometry) takeMesh(part, m);
    });
    return part;
  });
}

const TIERS: Tier[] = ["sil", "edge", "fine"];
const loaded = new Map<string, Promise<Part[]>>();
const swapped = new WeakMap<SceneModel, Promise<void>>();

/** The scene's product drawn from its model: the lines and solids drawn by hand taken out, the
 *  model's put in under the same groups, so the lit blocks, the camera and a press work as before. */
export function modelIn(scene: SceneModel): Promise<void> {
  const spec = scene.modelled;
  if (!spec) return Promise.resolve();
  let done = swapped.get(scene);
  if (!done) {
    if (!loaded.has(spec.id)) loaded.set(spec.id, load(spec.id));
    done = loaded.get(spec.id)!.then((parts) => swap(scene, parts));
    swapped.set(scene, done);
  }
  return done;
}

/** The parts put in the scene in place of what was drawn by hand: each where the model stands in
 *  the product, but for those the unit has none of; the view framed as the model asks. */
export function swap(scene: SceneModel, parts: Part[]): void {
  const { built, modelled: spec } = scene;
  if (!spec) return;
  for (const [key, n] of Object.entries(spec.hand.lines)) {
    const l = built.lines.get(key);
    l?.xyz.splice(0, n);
    if (l && !l.xyz.length) built.lines.delete(key);
  }
  built.solids.splice(0, spec.hand.solids);
  for (const g of spec.hand.groups) built.bounds.delete(g);
  const [dx, dy, dz] = spec.at ?? [0, 0, 0];
  const solids: Solid[] = [];
  for (const part of parts.filter((p) => !spec.without?.includes(p.name))) {
    const group = spec.groups[part.name] ?? part.name;
    for (const tier of TIERS) addLines(scene, lineGroup(group, tier), tier, moved(part.lines[tier], dx, dy, dz));
    // The faces are held in the scene's own frame: y up, the model's y away from the viewer.
    for (const f of part.faces) solids.push({ group, kind: "mesh", pos: moved(f.pos, dx, dz, -dy), index: f.index });
  }
  // Before the board's own solids, as the product's were.
  built.solids.unshift(...solids);
  if (spec.view && built.bounds.delete("view")) frame(built.bounds, spec.view);
}

/** The view's box as the model gives it: its eight corners, whichever way it is seen. */
function frame(bounds: Map<string, Bounds>, [lo, hi]: [V3, V3]): void {
  for (const x of [lo[0], hi[0]])
    for (const y of [lo[1], hi[1]]) for (const z of [lo[2], hi[2]]) growBounds(bounds, "view", [x, y, z]);
}

/** Points moved by the model's place in the product (as they are where it stands at the origin). */
function moved<T extends number[] | Float32Array>(xyz: T, dx: number, dy: number, dz: number): T {
  if (!dx && !dy && !dz) return xyz;
  return xyz.map((v, i) => v + (i % 3 === 0 ? dx : i % 3 === 1 ? dy : dz)) as T;
}

/** The case's outline is the shell's; its seams, openings and louvres are its creases, a tier under. */
const lineGroup = (group: string, tier: Tier): string => (group === "shell" && tier !== "sil" ? "crease" : group);

function addLines(scene: SceneModel, group: string, tier: Tier, xyz: number[]): void {
  if (!xyz.length) return;
  const key = `${group}|0|${tier}`;
  const { lines, bounds } = scene.built;
  let bucket = lines.get(key);
  if (!bucket) {
    bucket = { group, lod: 0, tier, xyz: [] };
    lines.set(key, bucket);
  }
  for (let i = 0; i < xyz.length; i += 3) {
    bucket.xyz.push(xyz[i], xyz[i + 1], xyz[i + 2]);
    growBounds(bounds, group, [xyz[i], xyz[i + 1], xyz[i + 2]]);
  }
}
