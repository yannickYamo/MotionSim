// What the model is built from, read from the design as it stands: a drive's path, part and motor,
// or a unit's file. And each door's state and reason, in the one vocabulary of the page.

import { Refused } from "../api";
import type { PathStage } from "../api";
import { APPLICATION, DESIGN, REQUIREMENTS, RESULTS } from "../steps";
import { modifyOnStep } from "../actions/blockacts";
import { app, draw, res, ui, underTest } from "../store";
import { inverterState, motorState } from "../views/doorsetup";
import { held, isUnitApp, shownUnit, unitAppNow, unitFinal, unitOn, usualNow, usualUnit } from "../unit/journey";
import { partAlone } from "../views/partfirst";
import { drawnBoard } from "../board/found";
import type { UnitFile } from "../unit/types";
import { packOf } from "../unit/why";
import { stagesNow } from "../views/pathline";
import { pkgClassOf } from "./packages";
import type { SceneInput } from "./scene";
import type { BoardInput, StageSpec } from "./board";
import type { MotorShape } from "./motors";
import type { EnergyInput } from "./products-energy";

export const NAMES: Record<string, string> = {
  budget: "Power budget",
  switch: "Power switch",
  supply: "Supply",
  controller: "Controller",
  source: "Source",
  front_end: "Front end",
  link: "DC link",
  aux: "Control supplies",
  inverter: "Inverter",
  control: "Control",
  motor: "Motor",
  solar: "Solar stage",
  pack: "Battery",
  boost: "Boost",
  charger: "Chargers",
};

/** The path's stages as the engine answered them, else as the design stands. */
function stages(): PathStage[] {
  const a = res.path?.answer;
  return a && !(a instanceof Refused) ? a.stages : stagesNow();
}

const deviceOf = (id: string | undefined) => app.setup.devices.find((d) => d.id === id);

/** The motor as the design has it: its kind, its magnets, its poles; an outrunner on a drone. */
function motorShape(icon: string, kind = app.state.kind): MotorShape {
  const m = app.state.motors[kind] ?? {};
  return {
    kind,
    magnets: String(m.magnets ?? "surface"),
    poles: 2 * (Number(m.pole_pairs) || 2),
    outrunner: kind === "bldc" && icon === "drone",
  };
}

/** The motor such products are usually built with, read from the practice card's motor row,
 *  for an application shown before its design is taken. */
const KINDS: [RegExp, string][] = [
  [/stepper/i, "stepper"],
  [/induction/i, "induction"],
  [/reluctance/i, "synrm"],
  [/brushed|series/i, "dc"],
  [/bldc|brushless dc/i, "bldc"],
];
export function practiceKind(id: string): string {
  const row = deviceOf(id)?.practice?.rows.find((r) => r.name === "Motor")?.what ?? "";
  return KINDS.find(([re]) => re.test(row))?.[1] ?? "pmsm";
}

/** How many switches the drive's bridge has, from its motor's kind. */
function switchesOf(kind: string): number {
  if (kind === "dc" || kind === "dc_series") return 4;
  return kind === "stepper" ? 8 : 6;
}

/** A drive's board: the path's stages, the part's packaging, the cooling chosen. */
function driveBoard(ids: string[], switches: number, partId = underTest()): BoardInput {
  const part = deviceOf(partId);
  const link = stages().find((s) => s.id === "link")?.capacitance ?? 470e-6;
  const cooling = app.state.conditions.cooling;
  const st: StageSpec[] = [{ id: "source" }];
  if (ids.includes("front_end")) st.push({ id: "front_end", switches: 1, magnet: "choke" });
  st.push({ id: "link" }, { id: "inverter", switches });
  const out = switches === 6 ? { ways: 3, words: "U V W" } : { ways: switches === 8 ? 4 : 2, words: "M+ M-" };
  return {
    stages: st,
    caps: Math.min(8, Math.max(2, Math.ceil(link / 330e-6))),
    pkg: part ? pkgClassOf(part) : "to220",
    positions: part?.positions ?? 1,
    sink: cooling !== "board" && cooling !== "none",
    aux: ids.includes("aux"),
    out,
    inputGroup: "source_in",
  };
}

/** A drive: its product from its application, its board from its path and part, its motor from its kind. */
function driveInput(): SceneInput {
  // Every drive has its control supplies: drawn from the first step on, before the engine has
  // worked them out, so the Supply block has its part and its chip on every step.
  const ids = [...new Set([...stages().map((s) => s.id as string), "aux"])];
  const icon = deviceOf(app.state.application)?.practice?.icon ?? "";
  const board = driveBoard(ids, switchesOf(app.state.kind));
  const doors = [...board.stages.map((s) => s.id), "aux", "control", "motor"];
  return { product: icon, motor: motorShape(icon), board, doors, fromFile: drawnBoard() };
}

/** An application shown on its card before its design is taken: its product, the motor and the
 *  path such products are usually built with, and its made-up part's packaging (or the part
 *  brought first's, on the first screen). */
function pickedInput(id: string, part = id): SceneInput {
  const d = deviceOf(id);
  const icon = d?.practice?.icon ?? "";
  const kind = practiceKind(id);
  const ids = ["source", ...(d?.practice?.source === "mains" ? ["front_end"] : []), "link", "aux", "inverter"];
  const board = driveBoard(ids, switchesOf(kind), part);
  const doors = [...board.stages.map((s) => s.id), "aux", "control", "motor"];
  return { product: icon, motor: motorShape(icon, kind), board, doors };
}

/** The application shown on its step: the one picked among the tiles, else the design's own. */
export const shownApp = (): string =>
  ui.firstPick || (app.state.devices.length && !ui.tiles && !unitOn() ? app.state.application : "");

/** On the first screen's ways in, the product drawn beside them: the tile under the pointer or the
 *  keyboard, the application the part brought suits best, the one the draft names; else the last
 *  one used, else the first application. "" where the first screen's ways are not shown. */
export function previewApp(): string {
  if (app.state.step !== APPLICATION || ui.firstPick || shownApp() || (unitOn() && !ui.tiles)) return "";
  const first = app.setup.devices.find((d) => d.practice && d.use && !d.stage_part)?.id ?? "";
  // Start from a part and Describe it draw the power stage's schematic: a product only
  // while an application ranked for the part is under the pointer or the keyboard. Start from your
  // board: the plain case, round the board once it is read.
  if (ui.way === "board") return PLAIN;
  if (ui.way !== "app") return ui.way === "part" ? ui.preview : "";
  return ui.preview || app.state.application || first;
}

/** No product: the case the model draws for a board read from a file, before its product is picked. */
const PLAIN = "plain";

/** The bus stage as the unit builds it: a bridge pair through a transformer, or a boost's choke. */
function busStage(u: UnitFile): StageSpec | null {
  if (!u.boost) return null;
  const bridges = u.boost.kind === "dab" || u.boost.kind === "cllc";
  return { id: "boost", switches: bridges ? 8 : 2, magnet: bridges ? "transformer" : "choke" };
}

/** A unit's stages on its board, in the order the power meets them. */
function unitStages(u: UnitFile): StageSpec[] {
  const st: StageSpec[] = [{ id: "input" }];
  const strings = Number(u.solar?.strings) || 1;
  if (u.solar) st.push({ id: "solar", switches: 2, magnet: "choke", inlet: 2 * strings, inletWords: "PV" });
  if (u.chargers) st.push({ id: "charger", switches: 4, magnet: "choke", inlet: 3, inletWords: "AC" });
  const bus = busStage(u);
  if (bus) st.push(bus);
  st.push({ id: "link" }, { id: "inverter", switches: u.output.v_ll >= 380 ? 6 : 4, magnet: "filter" });
  return st;
}

function unitBoard(u: UnitFile): BoardInput {
  const part = deviceOf(String(u.inverter.device ?? u.solar?.device ?? ""));
  const three = u.output.v_ll >= 380;
  const big = u.output.rated_kva >= 50;
  return {
    stages: unitStages(u),
    caps: Math.min(8, Math.max(2, Math.round(u.output.rated_kva / 4))),
    pkg: big ? "module" : part ? pkgClassOf(part) : "to247",
    positions: big ? 2 : (part?.positions ?? 1),
    sink: true,
    aux: !!u.aux,
    out: three ? { ways: 4, words: "L1 L2 L3 N" } : { ways: 3, words: "L N PE" },
    inputGroup: "pack_in",
  };
}

function energyOf(u: UnitFile): EnergyInput {
  return {
    modules: u.solar ? Number(u.solar.series) * Number(u.solar.strings) : 0,
    kwh: packOf(u).kwh,
    chargers: u.chargers?.count ?? 0,
    solar: !!u.solar,
    grid: !!u.grid,
  };
}

/** A unit: its product from its application, its board from its stages, its boxes from its figures. */
function unitInput(u: UnitFile, product = unitAppNow()): SceneInput {
  const board = unitBoard(u);
  const has = (id: string) => board.stages.some((s) => s.id === id);
  const doors = ["solar", "pack", "charger", "boost", "inverter", "aux", "control"].filter(
    (d) => d === "pack" || d === "inverter" || d === "control" || has(d) || (d === "aux" && !!u.aux),
  );
  return { product, motor: null, board, energy: energyOf(u), doors };
}

/** What the model is built from now, or null where there is nothing to build. */
export function sceneInput(): SceneInput | null {
  const preview = previewApp();
  if (preview) return previewInput(preview);
  const picked = app.state.step === APPLICATION ? ui.firstPick : "";
  if (picked && !isUnitApp(picked))
    return picked === app.state.application && !unitOn() ? driveInput() : pickedInput(picked);
  if (unitOn() || isUnitApp(picked)) {
    const u = shownUnit();
    return u ? unitInput(u) : null;
  }
  return driveInput();
}

/** The first screen's product: a unit's usual file once the engine has said it (asked here, drawn
 *  when it comes), a drive's as its application card would show it, with the part brought first. */
function previewInput(id: string): SceneInput | null {
  if (isUnitApp(id)) {
    const u = usualNow(id);
    if (!u)
      void usualUnit(id).then(
        () => draw.stage(),
        () => undefined,
      );
    return u ? unitInput(u, id) : null;
  }
  if (id === PLAIN) {
    const board = driveBoard(["source", "link", "aux", "inverter"], 6, "");
    const fromFile = drawnBoard();
    // The user's board lights each block found on it; the plain case alone, its own three.
    const doors = fromFile ? ["front_end", "link", "inverter", "aux", "control"] : ["inverter", "aux", "control"];
    return { product: PLAIN, motor: null, board, doors, fromFile };
  }
  return pickedInput(id, partAlone()?.id ?? id);
}

export interface DoorState {
  level: string;
  why: string;
  /** Its word where it is not its level's: a pass with a design action is "Passes", tinted as a caution. */
  word?: string;
}

/** Each door's state and the reason it is so: the path's stages, the part's verdict, the unit's stages. */
export function doorStates(): Record<string, DoorState> {
  const out: Record<string, DoorState> = {};
  if (unitOn()) {
    const a = unitFinal() ? held.answer : null;
    for (const s of a?.stages ?? []) out[s.id] = { level: s.level, why: s.said };
    return out;
  }
  for (const s of stages()) if (s.level && s.level !== "undecided") out[s.id] = { level: s.level, why: s.said ?? "" };
  // The chips say what the doors say: the switch and the motor judged on their own checks, once
  // the part has its answer at the design point (D401).
  const inv = inverterState();
  if (inv) out.inverter = { level: inv.tone, why: inv.why, word: inv.word };
  const motor = motorState();
  if (motor) out.motor = { level: motor.tone, why: motor.why, word: motor.word };
  return out;
}

/** How far the design has taken shape, which the model is drawn at: the product alone on its
 *  application, with its motor once what it must do is set, and whole from the design on. */
export type Shape = "board" | "product" | "duty" | "design";

export function shapeNow(): Shape {
  const step = app.state.step;
  // Start from your board: the board read, drawn in full with the blocks found on it lit.
  if (step === APPLICATION && ui.way === "board" && previewApp() === PLAIN) return "board";
  if (step === APPLICATION) return "product";
  return step === REQUIREMENTS ? "duty" : "design";
}

/** The model is shown from the moment an application is chosen: beside its card, through what it
 *  must do and the design (a block's step under Modify included), and on the answer. The full
 *  set-ups opened any other way keep their own drawing. */
export function wanted(): boolean {
  const step = app.state.step;
  if (step === APPLICATION)
    return !!previewApp() || (!ui.tiles && (!!ui.firstPick || (unitOn() ? !!shownUnit() : !!shownApp())));
  if (step !== REQUIREMENTS && step !== DESIGN && step !== RESULTS && !modifyOnStep()) return false;
  // A unit's design and answer are led by its circuit (unit/circuit.ts): its picture is the
  // steps' before them.
  if (unitOn()) return step !== DESIGN && step !== RESULTS && !!shownUnit();
  return app.state.devices.length > 0;
}
