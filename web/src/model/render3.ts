// The product model drawn in WebGL: an orthographic camera at the isometric angle, fine lines in
// the lit-bench colours, the parts' faces hiding what is behind them, the case dimming what is in
// it, the board's top laid on as one picture, the board lifting out on its rig, the cables drawn
// as cables, and the stage under work lit in neon. Loaded only after the answer is on the page.

import {
  BoxGeometry,
  BufferGeometry,
  CanvasTexture,
  Color,
  CylinderGeometry,
  DoubleSide,
  Float32BufferAttribute,
  Group,
  LineBasicMaterial,
  Line,
  Mesh,
  MeshBasicMaterial,
  OrthographicCamera,
  Points,
  PointsMaterial,
  Raycaster,
  Scene,
  SRGBColorSpace,
  Vector2,
  Vector3,
  Plane,
  WebGLRenderer,
} from "three";
import type { Object3D } from "three";
import { Line2 } from "three/examples/jsm/lines/Line2.js";
import { LineGeometry } from "three/examples/jsm/lines/LineGeometry.js";
import { LineMaterial } from "three/examples/jsm/lines/LineMaterial.js";
import { LineSegments2 } from "three/examples/jsm/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/examples/jsm/lines/LineSegmentsGeometry.js";
import { placed } from "./build";
import type { Solid, V3 } from "./build";
import { drawArt } from "./boardart";
import { routeOf } from "./scene";
import type { SceneModel } from "./scene";
import { CABLE, FILL, LIT_FILL, NEON, cableInk, inkOf, tierInk, weightOf } from "./palette";
import { Camera3 } from "./camera3";
import { Inset, cardLook, insetMethods, showLods } from "./inset3";
import { LiftTween, areaOf, deckShift, easeOut, lifted, softwareGL, watchShown } from "./model3";
import type { Pose3 } from "./model3";
import { layDecks, makeDecks, sizeDecks } from "./decks3";
import type { Decks } from "./decks3";
import type { Model3 } from "./model3";
import { Lights } from "./linkdraw3";
import { modelledMesh } from "./mesh3";

const T = (p: V3): Vector3 => new Vector3(p[0], p[2], -p[1]);
const flat = (xyz: number[]): number[] => {
  const out: number[] = [];
  for (let i = 0; i < xyz.length; i += 3) out.push(xyz[i], xyz[i + 2], -xyz[i + 1]);
  return out;
};

function solidMesh(s: Solid, fill: MeshBasicMaterial): Mesh {
  if (s.kind === "mesh") return modelledMesh(s.pos, s.index, fill);
  if (s.kind === "box") {
    const m = new Mesh(new BoxGeometry(s.size[0], s.size[2], s.size[1]), fill);
    m.position.copy(T([s.at[0] + s.size[0] / 2, s.at[1] + s.size[1] / 2, s.at[2] + s.size[2] / 2]));
    return m;
  }
  const m = new Mesh(new CylinderGeometry(s.r, s.r, s.len, 24), fill);
  const c: V3 = [...s.at];
  c[s.axis === "x" ? 0 : s.axis === "y" ? 1 : 2] += s.len / 2;
  m.position.copy(T(c));
  if (s.axis === "x") m.rotation.z = Math.PI / 2;
  if (s.axis === "y") m.rotation.x = Math.PI / 2;
  return m;
}

/** The board's top as one textured quad, the size of the board, just above its copper. */
function boardTop(model: SceneModel, aniso: number): Mesh {
  const canvas = document.createElement("canvas");
  drawArt(canvas, model.art, Math.min(24, 4096 / Math.max(model.art.width, 1)));
  const tex = new CanvasTexture(canvas);
  tex.colorSpace = SRGBColorSpace;
  tex.anisotropy = aniso;
  const [w, d] = model.board.size;
  const { origin: o, scale: k, facing } = model.board;
  const g = new BufferGeometry();
  const corner = (x: number, y: number) => T(placed([x, y, 0.02], o, k, facing)).toArray();
  g.setAttribute(
    "position",
    new Float32BufferAttribute([...corner(0, 0), ...corner(w, 0), ...corner(w, d), ...corner(0, d)], 3),
  );
  g.setAttribute("uv", new Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 1], 2));
  g.setIndex([0, 2, 1, 0, 3, 2]);
  // A round board's picture is cut to its disc: what is outside it is not drawn.
  const map = {
    map: tex,
    side: DoubleSide,
    alphaTest: 0.5,
    polygonOffset: true,
    polygonOffsetFactor: 1,
    polygonOffsetUnits: 1,
  };
  return new Mesh(g, new MeshBasicMaterial(map));
}

interface Layers {
  lines: { group: string; lod: number; tier: string; obj: LineSegments2; mat: LineMaterial; n: number }[];
  /** Each group's glow, one per tier of its outline and edges (never its fine detail). */
  glow: { group: string; obj: LineSegments2 }[];
  solids: Mesh[];
  glass: Mesh[];
  dots: { pts: Points; path: Vector3[]; cable?: number }[];
  cables: { line: Line2; mat: LineMaterial; door: string; kind: string; a: V3; z: V3 }[];
  /** The board's picture and the nets' lines. */
  top: MeshBasicMaterial | null;
  nets: Line[];
  /** A stack's upper boards on their own holders, and their ties. */
  decks: Decks;
  /** The groups drawn on the boards. */
  board: Set<string>;
}

/** Where a group's objects go: on the board's rig, or in the product. */
let deckOf: Map<string, Object3D> = new Map();
const holderOf = (model: SceneModel, scene: Object3D, rig: Object3D, group: string): Object3D =>
  deckOf.get(group) ?? (model.boardGroups.includes(group) ? rig : scene);

function buildLines(model: SceneModel, scene: Scene, rig: Group, layers: Layers, w: number, h: number): void {
  for (const { group, lod, tier, xyz } of model.built.lines.values()) {
    // Fat lines, in CSS pixels whatever the screen's density: a WebGL line is one device pixel.
    const mat = new LineMaterial({ color: tierInk(inkOf(group, null), tier), linewidth: weightOf(group, lod, tier) });
    mat.resolution.set(w, h);
    const obj = new LineSegments2(new LineSegmentsGeometry().setPositions(flat(xyz)), mat);
    holderOf(model, scene, rig, group).add(obj);
    layers.lines.push({ group, lod, tier, obj, mat, n: xyz.length / 6 });
    if (lod !== 0 || tier === "fine" || group === "shell" || group === "crease") continue;
    const m = new LineMaterial({
      color: NEON.power,
      linewidth: 7,
      transparent: true,
      opacity: 0.22,
      depthWrite: false,
    });
    m.resolution.set(w, h);
    const glow = new LineSegments2(new LineSegmentsGeometry().setPositions(flat(xyz)), m);
    glow.visible = false;
    holderOf(model, scene, rig, group).add(glow);
    layers.glow.push({ group, obj: glow });
  }
}

function buildSolids(model: SceneModel, scene: Scene, rig: Group, layers: Layers): void {
  const opts = { polygonOffset: true, polygonOffsetFactor: 2, polygonOffsetUnits: 2 };
  const slab = new MeshBasicMaterial({ color: new Color("#15140f"), ...opts });
  // The case dims what is behind it and nothing in front: drawn after the lines, writing no depth.
  const glass = new MeshBasicMaterial({
    color: new Color("#141310"),
    transparent: true,
    opacity: 0.3,
    depthWrite: false,
    side: DoubleSide,
  });
  const veil = glass.clone();
  veil.opacity = 0.86;
  for (const s of model.built.solids) {
    const isGlass = s.group === "glass" || s.group === "veil";
    const face = s.group === "veil" ? veil : glass;
    const m = solidMesh(
      s,
      s.group === "board" ? slab : isGlass ? face : new MeshBasicMaterial({ color: new Color(FILL.rest), ...opts }),
    );
    m.userData.group = s.group;
    m.userData.modelled = s.kind === "mesh";
    holderOf(model, scene, rig, s.group).add(m);
    (isGlass ? layers.glass : layers.solids).push(m);
  }
}

/** The nets on the board: neon lines, and dots that run along them. */
function buildNets(model: SceneModel, rig: Group, layers: Layers): void {
  for (const n of model.nets) {
    const pts = n.points.map((p) => T([p[0], p[1], p[2] + 0.3]));
    const line = new Line(new BufferGeometry().setFromPoints(pts), new LineBasicMaterial({ color: NEON[n.kind] }));
    rig.add(line);
    layers.nets.push(line);
    layers.dots.push({ pts: dotsOf(rig, NEON[n.kind], 5), path: pts });
  }
}

/** The cables: each a drawn cable, a little heavier than the lines, its run laid as a harness. */
function buildCables(model: SceneModel, scene: Scene, layers: Layers, w: number, h: number): void {
  model.cables.forEach((c, i) => {
    const mat = new LineMaterial({ color: CABLE, linewidth: 2.4, transparent: true, opacity: 0.9 });
    mat.resolution.set(w, h);
    mat.clippingPlanes = FRAME;
    const line = new Line2(new LineGeometry(), mat);
    scene.add(line);
    layers.cables.push({ line, mat, door: c.door, kind: c.kind, a: c.a, z: c.z });
    const pts = dotsOf(scene, cableInk(c.kind), 6);
    (pts.material as PointsMaterial).clippingPlanes = FRAME;
    layers.dots.push({ pts, path: [], cable: i });
  });
}

/** The frame's four sides, set in from the drawing's edge: a cable that runs on past what is
 *  framed (a close-up) ends inside it, never cut by the edge. */
const FRAME = [0, 1, 2, 3].map(() => new Plane());
const EDGE_PX = 24;

/** The frame's sides where the camera stands now. */
function frameAt(cam: OrthographicCamera): void {
  const right = new Vector3(1, 0, 0).applyQuaternion(cam.quaternion);
  const up = new Vector3(0, 1, 0).applyQuaternion(cam.quaternion);
  const m = EDGE_PX / cam.zoom;
  const sides: [Vector3, number][] = [
    [right, cam.right / cam.zoom],
    [right.clone().negate(), -cam.left / cam.zoom],
    [up, cam.top / cam.zoom],
    [up.clone().negate(), -cam.bottom / cam.zoom],
  ];
  // Kept where the signed distance is positive: inside each side, `m` from it.
  sides.forEach(([n, half], k) => FRAME[k].set(n.clone().negate(), n.dot(cam.position) + half - m));
}

/** Lay each cable's run from where the board is now. */
function layCables(model: SceneModel, layers: Layers, k: number): void {
  layers.cables.forEach((c, i) => {
    const run = routeOf(lifted(c.a, model.lift, k), c.z).map(T);
    c.line.geometry.setPositions(run.flatMap((v) => [v.x, v.y, v.z]));
    c.line.computeLineDistances();
    for (const d of layers.dots) if (d.cable === i) d.path = run;
  });
}

function dotsOf(holder: Object3D, colour: string, n: number): Points {
  const g = new BufferGeometry().setFromPoints(Array.from({ length: n }, () => new Vector3()));
  const p = new Points(g, new PointsMaterial({ color: colour, size: 3.2, sizeAttenuation: false }));
  holder.add(p);
  return p;
}

/** A point `k` (0 to 1) of the way along a polyline. */
function alongPath(path: Vector3[], k: number, out: Vector3): void {
  const lens = path.slice(1).map((p, i) => p.distanceTo(path[i]));
  let left = k * lens.reduce((a, b) => a + b, 0);
  for (let i = 0; i < lens.length; i++) {
    if (left <= lens[i] || i === lens.length - 1) {
      out.lerpVectors(path[i], path[i + 1], lens[i] ? Math.min(1, left / lens[i]) : 0);
      return;
    }
    left -= lens[i];
  }
}

/** A line's state: in focus lit or stepped back; else lit, by its state, or at rest. */
const stateOf = (on: boolean, focus: boolean, state: string | null, board = false): string | null =>
  focus ? (on ? "focus" : state === "off" ? "off" : board ? "back" : "dim") : on ? "lit" : state;

/** Colour the lines by state, light the groups under work, and step the case and cables back up close. */
function paintLayers(layers: Layers, lit: string[], states: Record<string, string>, near: boolean, focus: boolean) {
  for (const l of layers.lines) {
    const on = lit.includes(l.group);
    const ink = inkOf(l.group, stateOf(on, focus, states[l.group] ?? null, layers.board.has(l.group)), near);
    l.mat.color.set(tierInk(ink, l.tier));
    l.mat.linewidth = weightOf(l.group, l.lod, l.tier) * (on && focus ? 1.3 : 1);
    // The part under work is seen through the case.
    if (l.mat.depthTest === on) {
      l.mat.depthTest = !on;
      l.mat.transparent = on;
      l.obj.renderOrder = on ? 10 : 0;
      l.mat.needsUpdate = true;
    }
  }
  paintRest(layers, lit, states, near, focus);
}

/** The glows, the case, the cables and their dots, the board's picture and the parts' fills. A
 *  cable is drawn only while its door is lit: at rest the product reads without its harness. */
function paintRest(layers: Layers, lit: string[], states: Record<string, string>, near: boolean, focus: boolean) {
  for (const { group: g, obj: glow } of layers.glow) {
    // At rest the boards' outlines glow faintly: the first glance says where the drive lives.
    const cue = !focus && !lit.length && /^board\d*$/.test(g);
    glow.visible = lit.includes(g) || cue;
    glow.material.color.set(focus ? NEON.power : NEON.lit);
    glow.material.opacity = cue ? 0.16 : 0.22;
  }
  for (const g of layers.glass) g.visible = !near;
  for (const c of layers.cables) {
    const on = lit.includes(c.door);
    c.line.visible = on;
    // In focus, one colour: the lit block's own, its cable included (no violet beside the orange).
    c.mat.color.set(focus ? NEON.power : cableInk(c.kind));
  }
  paintBoard(layers, lit, focus);
  for (const m of layers.solids) {
    const g = m.userData.group as string;
    // A lit part in focus: its outline in the accent over a light fill of it, never a solid patch.
    const fill = focus && lit.includes(g) ? LIT_FILL : (FILL[states[g]] ?? FILL.rest);
    if (g !== "board") (m.material as MeshBasicMaterial).color.set(fill);
  }
}

/** The board's picture, its nets and their dots: stepped back while a block off the board is in focus. */
function paintBoard(layers: Layers, lit: string[], focus: boolean): void {
  const boardOn = !focus || lit.includes("board");
  layers.top?.color.set(boardOn ? "#ffffff" : "#77736a");
  for (const n of layers.nets) n.visible = boardOn;
  for (const d of layers.dots) {
    d.pts.visible = d.cable === undefined ? boardOn : lit.includes(layers.cables[d.cable].door);
  }
}

/** The entrance: each bucket of lines drawn in from its first segment, eased out. True while it runs. */
function drawIn(layers: Layers, entry: { t0: number; ms: number }, now: number): boolean {
  if (!entry.ms) return false;
  const k = Math.min(1, Math.max(0, (now - entry.t0) / entry.ms));
  const e = easeOut(k);
  for (const l of layers.lines) l.obj.geometry.instanceCount = Math.ceil(l.n * e);
  if (k >= 1) entry.ms = 0;
  return k < 1;
}

/** Every fat line drawn at the drawing's size in CSS pixels. */
function sizeLines(layers: Layers, w: number, h: number): void {
  for (const { obj } of layers.glow) obj.material.resolution.set(w, h);
  for (const l of layers.lines) l.mat.resolution.set(w, h);
  sizeDecks(layers.decks, w, h);
  for (const c of layers.cables) c.mat.resolution.set(w, h);
}

/** The current's dots, carried along their nets and lit cables. */
function moveDots(layers: Layers, now: number, tmp: Vector3): void {
  for (const d of layers.dots) {
    if (!d.pts.visible || d.path.length < 2) continue;
    const pos = d.pts.geometry.getAttribute("position");
    for (let i = 0; i < pos.count; i++) {
      alongPath(d.path, (now / 2600 + i / pos.count) % 1, tmp);
      pos.setXYZ(i, tmp.x, tmp.y, tmp.z);
    }
    pos.needsUpdate = true;
  }
}

function setup(host: HTMLElement, model: SceneModel) {
  const renderer = new WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(softwareGL(renderer.getContext()) ? 1 : Math.min(2, window.devicePixelRatio || 1));
  renderer.localClippingEnabled = true;
  const [w, h] = areaOf(host);
  renderer.setSize(w, h);
  renderer.domElement.className = "model-canvas";
  host.prepend(renderer.domElement);
  const scene = new Scene();
  const rig = new Group();
  scene.add(rig);
  const layers: Layers = {
    ...{ lines: [], glow: [], solids: [], glass: [], dots: [], cables: [] },
    ...{ top: null, nets: [], decks: { holders: [], of: new Map(), ties: [] } },
    board: new Set(model.boardGroups),
  };
  layers.decks = makeDecks(model, rig, w, h);
  deckOf = layers.decks.of;
  buildLines(model, scene, rig, layers, w, h);
  buildSolids(model, scene, rig, layers);
  const top = boardTop(model, renderer.capabilities.getMaxAnisotropy());
  layers.top = top.material as MeshBasicMaterial;
  rig.add(top);
  buildNets(model, rig, layers);
  buildCables(model, scene, layers, w, h);
  return { renderer, scene, rig, layers, w, h };
}

/** The door under a point of the host: the first part's face the ray meets, never the board's slab. */
function pickAt(
  host: HTMLElement,
  model: SceneModel,
  layers: Layers,
  ray: Raycaster,
  cam: OrthographicCamera,
  at: number[],
) {
  const [aw, ah] = areaOf(host);
  ray.setFromCamera(new Vector2((at[0] / aw) * 2 - 1, -(at[1] / ah) * 2 + 1), cam);
  // A modelled part that is no block's (the cabinet, a pipe) lets the press through to what is behind it.
  const stops = ({ object: o }: { object: Object3D }): boolean =>
    o.userData.group !== "board" && (!o.userData.modelled || !!model.groupDoor[o.userData.group as string]);
  const hit = ray.intersectObjects(layers.solids, false).find(stops);
  const g = hit?.object.userData.group as string | undefined;
  return g ? (model.groupDoor[g] ?? null) : null;
}

/** A projected point in the host's pixels. */
function toHost(v: Vector3, host: HTMLElement): [number, number] {
  const [aw, ah] = areaOf(host);
  return [((v.x + 1) / 2) * aw, ((1 - v.y) / 2) * ah];
}

/** Where a framed group is: the board's lifted out, an upper board's opened too, by the targets. */
const shiftOf =
  (model: SceneModel, lift: LiftTween, opening: LiftTween) =>
  (g: string): V3 =>
    model.boardGroups.includes(g) ? lifted(deckShift(model, g, opening.target), model.lift, lift.target) : [0, 0, 0];

/** The board's rig lifted to `lift`, its stack opened to `open`, its cables laid from it. */
function layRig(model: SceneModel, rig: Group, layers: Layers, lift: number, open: number): void {
  rig.position.copy(T(lifted([0, 0, 0], model.lift, lift)));
  layDecks(model, layers.decks, open);
  layCables(model, layers, lift);
}

/** The rig laid again only where the lift or the opening moved (or a paint or a resize asked), not
 *  on every frame the dots run: each lay builds the cables' and ties' buffers anew. */
function rigLayer(model: SceneModel, rig: Group, layers: Layers) {
  let laid = [NaN, NaN];
  return (lift: number, open: number, force: boolean): void => {
    if (!force && laid[0] === lift && laid[1] === open) return;
    layRig(model, rig, layers, lift, open);
    laid = [lift, open];
  };
}

/** The drawing at its host's new size, the door's links with it. */
function resizeTo(
  host: HTMLElement,
  r: WebGLRenderer,
  camera: Camera3,
  layers: Layers,
  frame: (n: number) => void,
  lights: Lights,
) {
  const [cw, ch] = areaOf(host);
  lights.links.resize(cw, ch);
  r.setSize(cw, ch);
  camera.size(cw, ch);
  sizeLines(layers, cw, ch);
  frame(performance.now());
}

/** What is moving now, for the motion trace. */
const traceOf = (camera: Camera3, lift: LiftTween, open: LiftTween, entry: { t0: number; ms: number }) => ({
  camera: camera.now,
  lift: lift.k,
  open: open.k,
  drawn: entry.ms ? Math.min(1, (performance.now() - entry.t0) / entry.ms) : 1,
});

/** A drawing built again takes up where the last one stood. */
function resumeAt(was: Pose3, camera: Camera3, lift: LiftTween, open: LiftTween, frame: (n: number) => void) {
  camera.from(was.camera);
  lift.set(was.lift);
  open.set(was.open);
  frame(performance.now());
}

const REDUCE = "(prefers-reduced-motion: reduce)";

/** A lift or an opening begun towards `k` over `ms`, drawn from now. */
/** The camera with its matrices brought up to where it stands. */
const fresh = (c: OrthographicCamera): OrthographicCamera => (c.updateMatrixWorld(), c);

function startTween(t: LiftTween, k: number, ms: number, frame: (now: number) => void): Promise<void> {
  const done = t.start(k, ms, performance.now());
  frame(performance.now());
  return done;
}

/** The drawing's camera, sized, that knows where a lifted or opened group stands. */
function cameraOf(cam: OrthographicCamera, model: SceneModel, t: LiftTween[], size: number[], drawn: () => void) {
  const camera = new Camera3(cam, model.built.bounds, drawn);
  camera.shift = shiftOf(model, t[0], t[1]);
  camera.size(size[0], size[1]);
  return camera;
}

export function mount(host: HTMLElement, model: SceneModel): Model3 {
  const { renderer, scene, rig, layers, w, h } = setup(host, model);
  const [cam, reduce] = [new OrthographicCamera(-1, 1, 1, -1, -20000, 20000), matchMedia(REDUCE).matches];
  const [tween, opening] = [new LiftTween(), new LiftTween()];
  const camera = cameraOf(cam, model, [tween, opening], [w, h], () => frame(performance.now()));
  const [ray, tmp, entry] = [new Raycaster(), new Vector3(), { t0: 0, ms: 0 }];
  let raf = 0;
  const [view, lay] = [watchShown(host, () => frame(performance.now())), rigLayer(model, rig, layers)];
  const lights = new Lights(scene, [w, h], reduce),
    inset = new Inset(reduce, [rig]);
  /** One frame; `force` where something asked to be drawn now (a paint, a resize, a move begun). */
  function frame(now: number, force = true): void {
    const ppu = camera.pixelsPerUnit();
    const moving = [camera.step(now), drawIn(layers, entry, now), lights.step(now, ppu), inset.step(now)].some(Boolean);
    // Both stepped every frame: a lift standing still must not hold the stack's opening back.
    const lifting = [tween.step(now), opening.step(now)].some(Boolean);
    cancelAnimationFrame(raf);
    // Off the screen with only the nets' dots running: nothing is drawn until it is seen again.
    if (!force && !moving && !lifting && !view.shown) return;
    lay(tween.k, opening.k, force);
    showLods(layers, camera.pixelsPerUnit());
    frameAt(cam);
    if (!reduce) moveDots(layers, now, tmp);
    renderer.render(scene, cam);
    inset.render(renderer, scene, cam, areaOf(host), (p) => cardLook(layers, p, ppu));
    if (moving || lifting || (!reduce && view.shown)) raf = requestAnimationFrame((n) => frame(n, false));
  }
  const run = (t: LiftTween, k: number, ms: number): Promise<void> => startTween(t, k, ms, frame);
  frame(performance.now());
  return {
    camera,
    paint(lit, states, near, focus = false) {
      lights.paint(
        layers.glow.map((g) => g.obj),
        () => paintLayers(layers, lit, states, near, focus),
      );
      frame(performance.now());
    },
    // From a share already drawn, where a drawing built again carries the entrance on.
    enter(ms, from = 0) {
      if (reduce) return;
      Object.assign(entry, { t0: performance.now() - from * ms, ms });
      frame(performance.now());
    },
    ...lights.methods(() => frame(performance.now())),
    ...insetMethods(inset, model.built.bounds, frame),
    lift: (k, ms) => run(tween, k, ms),
    open: (k, ms) => (!model.decks.length || k === opening.target ? Promise.resolve() : run(opening, k, ms)),
    pick: (x, y) => pickAt(host, model, layers, ray, cam, [x, y]),
    trace: () => traceOf(camera, tween, opening, entry),
    resume: (was) => resumeAt(was, camera, tween, opening, frame),
    // The camera as it stands now, not as last drawn: a framing set this frame names its blocks where they are.
    project: (p, board = false) => toHost(T(board ? lifted(p, model.lift, tween.k) : p).project(fresh(cam)), host),
    resize: () => resizeTo(host, renderer, camera, layers, frame, lights),
    dispose() {
      cancelAnimationFrame(raf);
      lights.links.dispose();
      inset.dispose();
      view.stop();
      renderer.dispose();
      // The context let go now, not when it is collected: drawings built again would otherwise
      // pile up live contexts until the browser drops the oldest (its "too many" warning).
      renderer.forceContextLoss();
      renderer.domElement.remove();
    },
  };
}
