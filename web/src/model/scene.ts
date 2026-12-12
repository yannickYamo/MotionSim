// The product model as a whole: the product, its board fitted in its slot (lifted out at the
// board's level), its motors as the design chose them, and the cables that join them. Built from
// the design (its stages, its switches and their packages, its motor, the unit's figures), never
// drawn for one application by hand.

import { AXES, Builder, placed } from "./build";
import { frameOf } from "./boardform";
import type { Built, Facing, V3 } from "./build";
import { buildBoard } from "./board";
import { buildFromFile } from "./boardfile";
import type { Drawing } from "./boardfile";
import type { BoardInput } from "./board";
import { newArt } from "./boardart";
import type { Art } from "./boardart";
import { motorOf, proportions } from "./motors";
import type { MotorShape } from "./motors";
import type { ModelSpec, ProductSpec } from "./product";
import { airConditioner, plainCase, vacuum, washingMachine } from "./products-home";
import { car, hammerDrill, quadcopter, robotArm } from "./products-move";
import { homeEnergy, powerStation, siteUnit, solarHome } from "./products-energy";
import type { EnergyInput } from "./products-energy";

export interface SceneInput {
  /** The product: a drive's application icon, or a unit's application. */
  product: string;
  motor: MotorShape | null;
  board: BoardInput;
  energy?: EnergyInput;
  /** The doors, in the order the power meets them. */
  doors: string[];
  /** The user's own board, read from its file: drawn in place of the proposed one. */
  fromFile?: Drawing;
}

/** A cable: one end on the board (it moves when the board lifts out), the other in the product. */
export interface SceneCable {
  a: V3;
  z: V3;
  kind: "phase" | "power" | "dc" | "ac";
  door: string;
}

export interface SceneModel {
  /** The product it is: a drive's application icon, or a unit's application. */
  product: string;
  built: Built;
  art: Art;
  /** The picture's board: its frame's corner in the product, its size, and which way it faces. */
  board: { origin: V3; size: [number, number]; scale: number; facing: Facing };
  /** Each stage's switches where they are on the model, in the drawing's order. */
  dies: Record<string, V3[]>;
  nets: { kind: "power" | "gate" | "phase"; points: V3[] }[];
  cables: SceneCable[];
  /** How far the board lifts out of the product at the board's level. */
  lift: V3;
  doors: string[];
  /** The groups each door lights, and the door each group belongs to. */
  doorGroups: Record<string, string[]>;
  groupDoor: Record<string, string>;
  /** What the product view frames: none named, the whole product. */
  view: string[];
  /** The groups that are the board's, and lift with it. */
  boardGroups: string[];
  /** A stack's upper boards: their groups, how far each rises from the one below as the stack
   *  is opened, and the ties drawn between them (from the base, to the board) as it opens. */
  decks: { groups: string[]; spread: V3; ties: [V3, V3][] }[];
  /** The product's modelled form and what was drawn by hand in its place: how many numbers of
   *  each bucket of lines, how many solids, and which groups' bounds (modelled.ts swaps them). */
  modelled?: ModelSpec & { hand: { lines: Record<string, number>; solids: number; groups: string[] } };
}

const DRIVES: Record<string, (b: Builder, m: MotorShape | null) => ProductSpec> = {
  "wash-machine": washingMachine,
  robot: robotArm,
  hammer: hammerDrill,
  drone: quadcopter,
  "vacuum-cleaner": vacuum,
  "air-conditioning": airConditioner,
  car,
};

const UNITS: Record<string, (b: Builder, u: EnergyInput) => ProductSpec> = {
  unit: siteUnit,
  home_battery: homeEnergy,
  string_inverter: solarHome,
  power_station: powerStation,
};

/** The product is a power unit (an energy product), not a drive. */
export const isUnitProduct = (product: string): boolean => product in UNITS;

/** A cable's run: up off the board, across, and down to its end, as a harness is laid. */
export function routeOf(a: V3, z: V3): V3[] {
  const h = Math.max(a[2], z[2]) + 18;
  return [a, [a[0], a[1], h], [z[0], a[1], h], [z[0], z[1], h], z];
}

export function productOf(b: Builder, input: SceneInput): ProductSpec {
  const unit = UNITS[input.product];
  if (unit && input.energy) return unit(b, input.energy);
  return (DRIVES[input.product] ?? plainCase)(b, input.motor);
}

/** The whole model, from the design. */
export function buildScene(input: SceneInput): SceneModel {
  const b = new Builder();
  const product = productOf(b, input);
  const form = product.board;
  const modelled = product.model && { ...product.model, hand: handDrawn(b) };
  const art = newArt();
  b.origin = form.at;
  b.facing = form.facing;
  const board = input.fromFile
    ? buildFromFile(b, input.fromFile, form, art, input.board.inputGroup)
    : buildBoard(b, input.board, form, art);
  b.origin = [0, 0, 0];
  b.facing = "up";
  const place = (p: V3): V3 => placed(p, form.at, 1, form.facing);
  const ends: V3[] = [];
  if (input.motor) {
    const { r, len } = proportions(input.motor, 1);
    for (const m of product.motors) ends.push(motorOf(b, m.at, m.axis, r * m.size, len * m.size, input.motor));
  }
  const cables = cablesOf(product, board, place, ends);
  const doorGroups = groupsOf(input, product);
  const groupDoor: Record<string, string> = {};
  for (const [door, groups] of Object.entries(doorGroups)) for (const g of groups) groupDoor[g] = door;
  return {
    product: input.product,
    built: b.out,
    art,
    board: { origin: place(board.artAt), size: board.size, scale: 1, facing: form.facing },
    dies: Object.fromEntries(Object.entries(board.dies).map(([k, v]) => [k, v.map(place)])),
    nets: board.nets.map((n) => ({ kind: n.kind, points: n.points.map(place) })),
    cables,
    lift: form.lift,
    doors: input.doors,
    doorGroups,
    groupDoor,
    view: product.view ? viewGroup(b, product.view) : [],
    boardGroups: [
      "board",
      input.board.inputGroup,
      ...input.board.stages.map((s) => s.id).filter((id) => id !== "source" && id !== "input"),
      "aux",
      "control",
      ...board.panels.map((p) => p.groups[0]).filter((g) => g !== "board"),
    ],
    decks: decksOf(board, form, place),
    modelled,
  };
}

/** What the product drew by hand, counted before its board and motors are built after it. */
function handDrawn(b: Builder): { lines: Record<string, number>; solids: number; groups: string[] } {
  const lines: Record<string, number> = {};
  for (const [key, l] of b.out.lines) lines[key] = l.xyz.length;
  return { lines, solids: b.out.solids.length, groups: [...b.out.bounds.keys()] };
}

/** The stack's upper boards, opened along the boards' normal: each rises by its height over the
 *  base and a little more, tied to the base at four points. A group also drawn on a base board
 *  stays with the base. */
function decksOf(board: ReturnType<typeof buildBoard>, form: ProductSpec["board"], place: (p: V3) => V3) {
  const base = new Set(board.panels.filter((p) => p.at[2] <= 0).flatMap((p) => p.groups));
  const n = AXES[form.facing][2];
  return board.panels
    .filter((p) => p.at[2] > 0)
    .map((p) => {
      const [w, d] = frameOf(p.outline);
      // Opened by a quarter of the board's size over its height: a small stack stays in frame.
      const len = p.at[2] * 1.2 + 0.25 * Math.min(w, d);
      const pts: [number, number][] =
        p.outline.kind === "round"
          ? [45, 135, 225, 315].map((a) => [
              w / 2 + 0.8 * (w / 2) * Math.cos((a * Math.PI) / 180),
              d / 2 + 0.8 * (d / 2) * Math.sin((a * Math.PI) / 180),
            ])
          : [
              [6, 6],
              [w - 6, 6],
              [w - 6, d - 6],
              [6, d - 6],
            ];
      return {
        groups: p.groups.filter((g) => !base.has(g)),
        spread: [n[0] * len, n[1] * len, n[2] * len] as V3,
        ties: pts.map(([x, y]): [V3, V3] => [
          place([p.at[0] + x, p.at[1] + y, 0]),
          place([p.at[0] + x, p.at[1] + y, p.at[2]]),
        ]),
      };
    });
}

function cablesOf(
  product: ProductSpec,
  board: ReturnType<typeof buildBoard>,
  place: (p: V3) => V3,
  ends: V3[],
): SceneCable[] {
  const out: SceneCable[] = [];
  let fanned = false;
  for (const c of product.cables) {
    const from =
      c.from === "out" ? board.out.motor : c.from === "input" ? board.out.input : board.inlets[c.from.slice(6)];
    if (!from) continue;
    // The motor's cable goes to each motor's own terminal box, where the motors are drawn: once.
    const fan = c.door === "motor" && ends.length > 0;
    if (fan && fanned) continue;
    fanned ||= fan;
    for (const z of fan ? ends : [c.to]) out.push({ a: place(from), z, kind: c.kind, door: c.door });
  }
  return out;
}

/** Each door's groups: its own, its input's on the board, and the product's parts that are its. */
function groupsOf(input: SceneInput, product: ProductSpec): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  for (const d of input.doors) out[d] = [d];
  out[input.board.inputGroup === "board" ? "source" : doorOfInput(input.board.inputGroup)]?.push(
    input.board.inputGroup,
  );
  for (const [g, d] of Object.entries(product.doorOf)) if (out[d] && !out[d].includes(g)) out[d].push(g);
  return out;
}

const doorOfInput = (g: string): string => g.replace(/_in$/, "");

/** A box the product view frames, drawn as nothing. */
function viewGroup(b: Builder, [lo, hi]: [V3, V3]): string[] {
  // In the product's own frame, whatever the board's builder was last set to.
  const was = { origin: b.origin, facing: b.facing, scale: b.scale, local: b.local };
  Object.assign(b, { origin: [0, 0, 0], facing: "up", scale: 1, local: { o: [0, 0, 0], k: 1 } });
  b.in("view", 0);
  // Its eight corners: the view's outermost points are among them, whichever way it is seen.
  for (const x of [lo[0], hi[0]]) for (const y of [lo[1], hi[1]]) for (const z of [lo[2], hi[2]]) b.mark([x, y, z]);
  Object.assign(b, was);
  return ["view"];
}
