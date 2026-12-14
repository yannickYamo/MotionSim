// The product in view, on the answer: the product as a line model with its board in it, each part
// a door. A press zooms to the part (the board lifts out of the product for a part on it); there
// it says its state and why, opens its set-up, or turns into its drawing on the page (schematic.ts,
// or the unit's plate), its parts flying onto their symbols. Esc goes back out a level. The
// renderer is loaded once the answer is on the page; without WebGL the flat drawing stands in.

import { APPLICATION } from "../steps";
import { app, ui } from "../store";
import { isUnitApp, unitName, unitOn } from "../unit/journey";
import type { SceneModel } from "./scene";
import { arrows, chromeMarkup } from "./chrome";
import type { Level } from "./chrome";
import { doorStates, sceneInput, shapeNow, wanted } from "./input";
import { foundGroups } from "../board/found";
import type { DoorState, Shape } from "./input";
import { BLOCK_OF_STAGE, blockScene, blockStates } from "./blockmap";
import type { Model3, Pose3 } from "./model3";
import { light, morphIn, morphOut, targets } from "./morph3";
import { areaOf } from "./model3";
import { swapOut } from "./swap";
import { BLOCK_NAMES, blockAnchor, blockFrame, blockLit, designAim, placeLabel, topInset } from "./focus";
import { hardwareGl } from "./gl";
import type { BlockId } from "./focus";
import type { Chip, Link } from "./links3";
import { drawStageLinks, lightLink, setChips } from "./stagelinks";

export type { BlockId };

const at: {
  level: Level;
  door: string | null;
  key: string;
  model: Model3 | null;
  scene: SceneModel | null;
  /** The block of the design in focus. */
  focus: BlockId | null;
  /** The block the camera is closed in on: the open door's. */
  aim: BlockId | null;
  /** The product whose entrance has played, and the one the drawing on the page is of. */
  entered: string;
  /** The shape the drawing was last framed for: a step to another shape frames it anew. */
  framed: Shape | "";
  drawn: string;
} = {
  level: "product",
  door: null,
  key: "",
  model: null,
  scene: null,
  focus: null,
  aim: null,
  entered: "",
  drawn: "",
  framed: "",
};

/** The entrance: the product's lines drawing in, inside the tool's 450 ms. */
export const ENTER_MS = 420;

/** Where a block's door is opened, and which block is open on the design; the page sets them
 *  (main.ts). openPart answers false for a door it has no block for, and nothing opens. */
export const hooks: {
  openPart: ((id: string) => boolean) | null;
  /** Whether a door has a block to be set up in: where it has none, no "Set it up" is offered. */
  canOpen: ((id: string) => boolean) | null;
  lit: (() => string) | null;
  /** The Controller block's state, as its block says it (set by the page: the model fetches nothing). */
  controller: (() => DoorState | null) | null;
  /** The Control block's state, as its block says it (set by the page). */
  control: (() => DoorState | null) | null;
  /** A door opened at its part on the drawing: the design's panel shows the same block. */
  follow: ((id: string) => void) | null;
  /** A pointer on a link of the drawing: its chip in the door lit (null: none). */
  linkHover: ((key: string | null) => void) | null;
  /** A link of the drawing pressed: the other block's door opened, as its chip does. */
  linkPress: ((link: Link) => void) | null;
} = {
  openPart: null,
  canOpen: null,
  lit: null,
  controller: null,
  control: null,
  follow: null,
  linkHover: null,
  linkPress: null,
};

/** A door's "Set it up": the door of its block, on the design, lit. A door with no block of its own
 *  offers no such press (canOpen), and never lands on the design with nothing open. */
function setUp(door: string): void {
  hooks.openPart?.(door);
}

const box = (): HTMLElement | null => document.querySelector<HTMLElement>(".plate-box");

/** The door's part is on the board (it lifts out to be looked at), not in the product around it. */
function onBoard(door: string): boolean {
  const s = at.scene;
  if (!s) return false;
  if (s.boardGroups.includes(door)) return true;
  return !(s.doorGroups[door] ?? []).some((g) => !s.boardGroups.includes(g) && s.built.bounds.has(g));
}

function productName(): string {
  const picked = app.state.step === APPLICATION ? ui.firstPick : "";
  if (isUnitApp(picked)) return unitName(picked);
  if (unitOn() && !picked) return unitName();
  const use = app.setup.devices.find((d) => d.id === (picked || app.state.application))?.use ?? "Your product";
  return use.replace(/^./, (c) => c.toUpperCase());
}

/** Each door's state, by its block: a drive's parts, a unit's stages as its panel judges them.
 *  Nothing is judged before the design is: no figure is said on the product alone. */
function statesNow(): ReturnType<typeof doorStates> {
  if (shapeNow() !== "design") return {};
  const parts = doorStates();
  // The controller lights as its block says it: amber where its step does not fit.
  const ctl = hooks.controller?.();
  // The control lights as its block says it: proposed for the motor, once the design is worked out.
  const control = unitOn() ? null : hooks.control?.();
  const blocks = unitOn() ? blockStates(parts, BLOCK_OF_STAGE) : blockStates(parts);
  return { ...blocks, ...(ctl ? { controller: ctl } : {}), ...(control ? { control } : {}) };
}

/** The groups not drawn yet, while the design takes shape: the board and the motor on the product
 *  alone, the board once what it must do is set. They stand faint, and fill in with the design. */
function ghosts(shape: Shape): Record<string, string> {
  const s = at.scene;
  if (!s || shape === "design" || shape === "board") return {};
  const faint = [...s.boardGroups, ...(shape === "product" ? (s.doorGroups.motor ?? []) : [])];
  return Object.fromEntries(faint.map((g) => [g, "ghost"]));
}

/** Each group's state, from its door's. */
function groupStates(): Record<string, string> {
  const out: Record<string, string> = ghosts(shapeNow());
  const states = statesNow();
  for (const [door, groups] of Object.entries(at.scene?.doorGroups ?? {})) {
    const s = states[door]?.level;
    if (s) for (const g of groups) out[g] = s;
  }
  return out;
}

/** What is lit with no block in focus: the part zoomed to, else the block open on the design. */
function litNow(): string[] {
  if (at.door && at.level !== "product" && at.level !== "board") return at.scene?.doorGroups[at.door] ?? [];
  // Start from your board: every block found on it lit at once.
  if (shapeNow() === "board") return foundGroups();
  const open = shapeNow() === "design" ? (hooks.lit?.() ?? "") : "";
  return open ? (at.scene?.doorGroups[open] ?? []) : [];
}

function paint(): void {
  const lit0 = at.focus && at.scene ? blockLit(at.scene, at.focus) : [];
  if (lit0.length) return at.model?.paint(lit0, groupStates(), false, true);
  at.model?.paint(litNow(), groupStates(), at.level !== "product");
}

/** The strip wraps where its presses do not fit on one row: the drawing gives it its height. */
function holdStrip(host: HTMLElement, ui: HTMLElement): void {
  const tall = ui.querySelector<HTMLElement>(".model-doors")?.offsetHeight ?? 0;
  if (!tall || host.style.getPropertyValue("--strip") === `${tall}px`) return;
  host.style.setProperty("--strip", `${tall}px`);
  at.model?.resize();
}

/** The model's words and presses, over its drawing. */
function chrome(): void {
  const host = document.getElementById("model");
  const plateBox = box();
  if (!host || !plateBox || !at.scene) return;
  let ui = host.querySelector<HTMLElement>(".model-ui");
  if (!ui) {
    ui = document.createElement("div");
    ui.className = "model-ui";
    host.append(ui);
  }
  const door = at.door;
  const kept = keyOf(document.activeElement, ui);
  ui.innerHTML = chromeMarkup({
    level: at.level,
    door,
    product: productName(),
    doors: at.scene.doors,
    states: statesNow(),
    shape: shapeNow(),
    hasSchematic: !!door && targets(plateBox, door).length > 0,
    canSetUp: !!door && (hooks.canOpen?.(door) ?? false),
    onBoard: !!door && onBoard(door),
    unit: unitOn(),
    places: ["lab-place", "bench-place", "unit-twin", "pack-place"].filter((id) => document.getElementById(id)),
  });
  // The words are drawn again: the keyboard stays on the press it was on, and the part in sight.
  if (kept) refocus(ui, kept, door);
  holdStrip(host, ui);
}

/** The keyboard back on the press it was on; where that press is gone or hidden at this level (Its
 *  schematic, at the schematic), on the way back out, else on the part's own door: never lost to
 *  the page, so Esc still goes up a level. */
function refocus(ui: HTMLElement, kept: string, door: string | null): void {
  const was = ui.querySelector<HTMLElement>(kept);
  was?.focus({ preventScroll: true });
  if (was && document.activeElement === was) return;
  const near =
    ui.querySelector<HTMLElement>(".model-back") ??
    (door ? ui.querySelector<HTMLElement>(`[data-model-door="${CSS.escape(door)}"]`) : null);
  near?.focus({ preventScroll: true });
}

/** A selector for the model's press that has the keyboard, to find it again once redrawn. */
function keyOf(el: Element | null, ui: HTMLElement): string | null {
  if (!(el instanceof HTMLElement) || !ui.contains(el)) return null;
  for (const a of ["data-model-door", "data-model-level", "data-model-setup", "data-model-place"]) {
    const v = el.getAttribute(a);
    if (v !== null) return `[${a}="${CSS.escape(v)}"]`;
  }
  return null;
}

/** Build the drawing again where the design changed what it is built from. False with nothing to draw. */
function rebuild(host: HTMLElement): boolean {
  const input = sceneInput();
  if (!input) return false;
  const key = JSON.stringify(input);
  if (key === at.key) return true;
  at.key = key;
  // A drive's and a unit's doors alike are the design's blocks, named as the panel names them.
  at.scene = blockScene(input);
  if (at.door && !at.scene.doors.includes(at.door)) [at.level, at.door] = ["product", null];
  void mountModel(host, at.scene);
  return true;
}

/** Show or hide the model, and build it again where the design changed what it is built from. */
export function renderModel(): void {
  const host = document.getElementById("model");
  const plateBox = box();
  if (!host || !plateBox) return;
  const on = wanted();
  plateBox.dataset.level = on ? at.level : "";
  host.hidden = !on;
  document.getElementById("plate")?.toggleAttribute("inert", on && at.level !== "schematic");
  // Put away or off the screen, the product draws in again when it is next shown (chosen again
  // after a start over), and a drawing built meanwhile is not taken up from a pose never seen.
  if (!on || !seen(host)) at.entered = "";
  if (!on) return;
  if (!rebuild(host)) return;
  // The plate drawn again under the schematic: the door's own symbols light on it again.
  light(plateBox, at.level === "schematic" ? at.door : null);
  // Before the design, the product is seen whole: never a part close up.
  if (shapeNow() !== "design" && at.level !== "product") void go("product", null, 0);
  reframe();
  paint();
  chrome();
  enterOnce(host);
}

/** A step to another shape of the drawing (what it must do to the design) frames the stage that
 *  shape is seen at, once, eased; on the same shape nothing moves it. */
function reframe(): void {
  const shape = shapeNow();
  if (shape === at.framed || !at.model) return;
  const first = !at.framed;
  at.framed = shape;
  if (!first && at.level === "product") void go("product", null, FOCUS_MS);
}

/** Whether the drawing's place is on the page to be seen (not hidden by it or a parent). */
const seen = (host: HTMLElement): boolean => !host.checkVisibility || host.checkVisibility();

/** The product's lines draw in once per product, when it is first seen: a drawing built while its
 *  place is not on the screen (a product chosen before, on the first screen) draws in when shown. */
function enterOnce(host: HTMLElement): void {
  const product = at.scene?.product;
  if (!at.model || !product || at.entered === product || at.drawn !== product) return;
  if (!seen(host)) return;
  at.entered = product;
  // Below the fold (a phone's application step), the drawing waits, blank, until it is scrolled to.
  whenInView(host, () => at.entered === product && at.model?.enter(ENTER_MS));
}

let inView: IntersectionObserver | null = null;

/** Run `go` once a third of the drawing is on the screen: at once where it already is, where the
 *  page cannot tell, and under reduced motion (nothing draws in, so there is nothing to wait for). */
function whenInView(host: HTMLElement, go: () => void): void {
  inView?.disconnect();
  const r = host.getBoundingClientRect();
  const shown = !r.height || (r.bottom > 0 && r.top < innerHeight - Math.min(r.height, innerHeight) / 3);
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (shown || still || typeof IntersectionObserver === "undefined") {
    host.classList.remove("is-waiting");
    return go();
  }
  host.classList.add("is-waiting");
  inView = new IntersectionObserver(
    (seen) => {
      if (!seen.some((e) => e.isIntersecting)) return;
      inView?.disconnect();
      host.classList.remove("is-waiting");
      go();
    },
    { threshold: 0.33 },
  );
  inView.observe(host);
}

// The motion trace, for the frame-by-frame audit: what the drawing is doing at this instant.
// Only on a page opened with ?trace; nothing else reads it.
if (typeof location !== "undefined" && new URLSearchParams(location.search).has("trace")) {
  Object.assign(window, {
    motionTrace: () => ({
      level: at.level,
      door: at.door,
      focus: at.focus,
      model: at.model?.trace() ?? null,
      scene: at.key,
    }),
  });
}

/** The drawing on the page let go for one of `product`. The same product's pose is returned, to be
 *  taken up from; another product's drawing fades out under the new one as it draws in (swap.ts). */
function letGo(host: HTMLElement, product: string): Pose3 | null {
  if (!at.model) return null;
  if (at.drawn === product) {
    const was = at.entered === product ? at.model.trace() : null;
    at.model.dispose();
    return was;
  }
  if (!seen(host)) at.model.dispose();
  else {
    swapOut(host, at.model);
    at.entered = "";
  }
  return null;
}

async function mountModel(host: HTMLElement, scene: SceneModel): Promise<void> {
  const lib = hardwareGl() ? await import("./render3") : await import("./rendersvg");
  // A product modelled in a modelling tool is drawn from its model where WebGL draws; where the
  // model cannot be loaded, and on the flat drawing, its hand-drawn lines stand.
  if (hardwareGl() && scene.modelled) await (await import("./modelled")).modelIn(scene).catch(() => undefined);
  // The first drawing on a page waits for the words to be painted: they never wait for it.
  if (!at.model) await new Promise((go) => requestAnimationFrame(() => setTimeout(go, 0)));
  if (at.scene !== scene) return;
  // The same product built again (a block of the design came or went, a part changed, an answer
  // landed): the new drawing stands exactly where the old one stood. Nothing it is built from
  // moves the view; only a press does (the stage's one framing, 42).
  const was = letGo(host, scene.product);
  at.model = lib.mount(host, scene);
  at.drawn = scene.product;
  wire(host);
  paint();
  if (was) {
    at.model.resume(was);
    aimLevel(at.model, scene);
  }
  // Built again while it was drawing in (its card's figures came): the entrance carries on.
  if (was && was.drawn < 1) at.model.enter(ENTER_MS, was.drawn);
  if (!was) await go(at.level, at.door, 0);
  enterOnce(host);
  placeFocusLabel();
  // The links already drawn stand as they were: a rebuild never draws them in again.
  drawLinks(!!was);
  host.classList.add("is-ready");
}

/** The camera's ease to a level: inside 450 ms with the name's fade after it (model.css). */
export const FOCUS_MS = 320;

/** The block's name over its part, where it stands on the stage. */
function placeFocusLabel(): void {
  const host = document.getElementById("model");
  const m = at.model;
  if (!host) return;
  const a = at.focus && at.scene ? blockAnchor(at.scene, at.focus) : null;
  const shown = a && m && at.level === "product" && !moving ? m.project(a.top) : null;
  // The words over the drawing's top (its name, the card on a phone) are not covered by the name.
  const top = topOf(host);
  placeLabel(host, shown && at.focus ? BLOCK_NAMES[at.focus] : null, shown, m ? areaOf(host) : [0, 0], top);
}

/** Where the words over the drawing's top end, in the host's pixels. */
function topOf(host: HTMLElement): number {
  const over = host.querySelector<HTMLElement>(".model-top");
  return over ? over.offsetTop + over.offsetHeight + 8 : 8;
}

/** Light a block of the design on the product: its part in the power neon with its name, the rest
 *  stepped back, the camera eased in on it; from a close-up the user pressed for, it goes back to
 *  the product the way it came. Null returns to no block and the whole product. Answers whether
 *  the product has the block's part (a unit has no motor). */
export function focusBlock(id: BlockId | null, aim = true): boolean {
  // The drawing is already on that block's part, closer (its door opened, or its schematic): the
  // panel following the door lights nothing again, and never takes the drawing back out.
  if (id && at.door === id && (at.level === "stage" || at.level === "schematic")) return true;
  const same = id === at.focus;
  at.focus = id;
  // The camera closes in on an open door's block alone: a row the keyboard passes over is lit
  // where the drawing stands.
  const framed = at.aim;
  if (aim) at.aim = id;
  const has = !!id && !!at.scene && blockLit(at.scene, id).length > 0;
  // A block asked for before its parts are drawn (the design's board still being built, a unit's
  // design opened from its answer) stays asked for: it lights when the drawing has it.
  if (at.model && at.aim !== framed) void go("product", null, FOCUS_MS);
  else if (!same && at.model) {
    paint();
    placeFocusLabel();
  }
  return has || (!!id && !at.scene);
}

/** The open door's chips, each drawn as its link (none takes them away). */
export function showLinks(chips: Chip[]): void {
  // The block's name is set again with them: the stage may have been framed since it was first set.
  placeFocusLabel();
  if (setChips(chips)) drawLinks(false);
}

/** One link lit, from its chip hovered or focused (null: none). */
export function hotLink(key: string | null): void {
  lightLink(at.model, key);
}

/** The moves begun: the links and the block's name are set by the last one, once it has landed. */
let moves = 0;
let moving = false;

/** The links of the open door on the stage: drawn at the product's own framing only, and never
 *  while the camera moves (they are set on the parts as they are seen). */
function drawLinks(instant: boolean): void {
  const host = document.getElementById("model");
  const on = at.level === "product" && shapeNow() === "design" && !moving;
  if (host) drawStageLinks({ host, m: at.model, s: at.scene, on, instant, top: topOf(host) }, hooks);
}

/** Before a move, the links and the block's name go; once the last move has landed on the
 *  product, they come back where its parts now stand. */
function linksAround(landed: boolean): void {
  moving = !landed;
  if (!landed || at.level === "product") {
    placeFocusLabel();
    drawLinks(false);
  }
}

/** A door or a level pressed: the product is looked at again, no block in focus. */
function unfocus(): void {
  if (!at.focus) return;
  at.focus = at.aim = null;
  placeFocusLabel();
}

/** The drawing's box is a phone's: its card stands under the trail, over the drawing. */
const narrowBox = (): boolean => (box()?.clientWidth ?? 1000) <= 560;

/** What a level frames, and its margin: the product, the board, a door's part, or its schematic;
 *  `core` the part the camera closes in on within it (none: the frame alone). */
function aimOf(s: SceneModel, level: Level, door: string | null): { groups: string[]; pad: number; core: string[] } {
  // The design's stage is the answer's, the whole product centred; with a block's door open it
  // closes in on that block's part, the product still round it.
  if (level === "product") {
    const core = at.aim && shapeNow() === "design" ? blockFrame(s, at.aim).groups : [];
    return { groups: designAim(s), pad: 0.04, core };
  }
  if (level === "board" || !door) return { groups: s.boardGroups, pad: 0.06, core: [] };
  const lifted = onBoard(door);
  const groups = (s.doorGroups[door] ?? [door]).filter(
    (g) => s.boardGroups.includes(g) === lifted && s.built.bounds.has(g),
  );
  return { groups: groups.length ? groups : [door], pad: lifted ? 0.4 : 0.22, core: [] };
}

/** Frame a level. */
function frameLevel(m: Model3, s: SceneModel, level: Level, door: string | null, ms: number): Promise<void> {
  // The trail, and on a phone the card under it, sit over the drawing's top: framed under them.
  m.camera.inset = topInset(document.getElementById("model"), narrowBox());
  const aim = aimOf(s, level, door);
  // On the design the move answers a block's door: it starts at once and settles.
  return m.camera.go(aim.groups, aim.pad, ms, aim.core, level === "product" && shapeNow() === "design");
}

/** A drawing built again keeps the level's framing as its aim, without a move: the area resized
 *  frames the same parts at the new size. */
function aimLevel(m: Model3, s: SceneModel): void {
  const aim = aimOf(s, at.level, at.door);
  m.camera.keep(aim.groups, aim.pad, aim.core);
}

/** The board is lifted out at its own level and for a part on it. */
const liftOf = (level: Level, door: string | null): number =>
  level === "board" || (door !== null && level !== "product" && onBoard(door)) ? 1 : 0;

async function go(level: Level, door: string | null, ms = 380): Promise<void> {
  const m = at.model;
  const s = at.scene;
  const plateBox = box();
  if (!m || !s || !plateBox) return;
  const [was, wasDoor] = [at.level, at.door];
  m.camera.hold = true;
  at.level = level;
  at.door = level === "product" || level === "board" ? null : door;
  if (was === "schematic" && level !== "schematic" && wasDoor) await morphOut(plateBox, m, s, wasDoor);
  plateBox.dataset.level = level;
  document.getElementById("plate")?.toggleAttribute("inert", level !== "schematic");
  light(plateBox, level === "schematic" ? at.door : null);
  paint();
  chrome();
  if (!(await moved(m, s, ms))) return;
  if (level === "schematic" && at.door) await morphIn(plateBox, m, s, at.door);
}

/** The move to the level now set: the board lifted or set back, the camera framing it. The links
 *  are the stage's own: they go as it is left, and come back once it has landed. False where
 *  another move began meanwhile: that one sets them. */
async function moved(m: Model3, s: SceneModel, ms: number): Promise<boolean> {
  const k = liftOf(at.level, at.door);
  const move = ++moves;
  linksAround(false);
  await Promise.all([m.lift(k, ms), m.open(k, ms), frameLevel(m, s, at.level, at.door, ms)]);
  if (move !== moves) return false;
  linksAround(true);
  return true;
}

/** A press on a door: zoom to it; pressed again where it has a drawing, its schematic. */
function open(door: string): void {
  unfocus();
  const again = at.level === "stage" && at.door === door;
  const plateBox = box();
  if (again && plateBox && targets(plateBox, door).length) void go("schematic", door);
  else void go("stage", door);
  // The panel shows the block whose door opened: one state for the drawing and the design.
  hooks.follow?.(door);
}

/** Out one level: schematic to its part, a part on the board to the board, else to the product. */
export function zoomOut(): boolean {
  if (!at.model || at.level === "product") return false;
  unfocus();
  const up: Level =
    at.level === "schematic" ? "stage" : at.level === "stage" && at.door && onBoard(at.door) ? "board" : "product";
  void go(up, at.door);
  return true;
}

/** One of the answer's places, brought into view from the strip and lit once: already in view, a
 *  scroll is no answer, so the press is seen to land. */
function toPlace(id: string): void {
  const el = document.getElementById(id);
  if (!el) return;
  el.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  el.focus({ preventScroll: true });
  el.classList.remove("is-arrived");
  void el.offsetWidth;
  el.classList.add("is-arrived");
}

function onClick(host: HTMLElement, e: MouseEvent): void {
  const t = e.target as HTMLElement;
  const hit = (attr: string) => t.closest<HTMLElement>(`[${attr}]`)?.getAttribute(attr);
  const door = hit("data-model-door");
  const level = hit("data-model-level") as Level | null | undefined;
  const place = hit("data-model-place");
  const setup = hit("data-model-setup");
  // A press of the model's own is the model's: the page redraws under it, and must not read it again.
  if (door || setup || place || level) e.stopPropagation();
  if (door) return open(door);
  if (setup) return setUp(setup);
  if (place) return toPlace(place);
  if (level) {
    unfocus();
    return void go(level, at.door);
  }
  if (t.classList.contains("model-canvas") && at.model) {
    const r = host.getBoundingClientRect();
    const d = at.model.pick(e.clientX - r.left, e.clientY - r.top);
    if (d) open(d);
  }
}

function wire(host: HTMLElement): void {
  if (host.dataset.wired) return;
  host.dataset.wired = "1";
  host.addEventListener("click", (e) => onClick(host, e));
  host.addEventListener("keydown", arrows);
  host.addEventListener("pointermove", (e) => {
    const t = e.target as HTMLElement;
    if (!t.classList.contains("model-canvas") || !at.model) return;
    const r = host.getBoundingClientRect();
    t.style.cursor = at.model.pick(e.clientX - r.left, e.clientY - r.top) ? "pointer" : "";
  });
  box()?.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && zoomOut()) e.preventDefault();
  });
  new ResizeObserver(() => {
    at.model?.resize();
    placeFocusLabel();
    drawLinks(true);
  }).observe(host);
}
