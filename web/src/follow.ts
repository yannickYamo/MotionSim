// Where the motor and the design point start. They start where the device under test
// belongs: the kind of motor it suits, that motor's example wound for the supply the device
// suits, and a point on it. The rule is one, and does not depend on the order things were
// done in: what the user typed stays as typed; everything they have not touched is the
// starting point for the device under test now.

import type { MotorKind, Setup, Suggest } from "./api";
import { kindHeld } from "./drive";
import { fieldsOf, inductanceKeys, remagnetised } from "./motorentry";
import { POINT_KEYS } from "./state";
import type { Point, State } from "./state";

/** One figure that moved when the starting point did. */
export interface Change {
  /** Where the figure lives in the state, as its box is bound. */
  path: string;
  label: string;
  unit: string;
  from: string | number;
  to: string | number;
}

const POINT_LABELS: Record<keyof Point, [string, string]> = {
  v_dc: ["Supply voltage", "V"],
  rpm: ["Speed", "rpm"],
  torque: ["Torque", "N·m"],
  f_khz: ["Switching frequency", "kHz"],
  pwm: ["Modulation", ""],
};

/** What the stage runs from, in the words of the supply's own choice. */
const SUPPLY: Record<State["supply"], string> = { "one-way": "Power supply", battery: "Battery", mains: "Mains" };

/** The point a kind of motor starts at for this device; without one, the page's own example. */
function startOf(kind: string, setup: Setup, suggest: Suggest | null): Point {
  const start = suggest?.motors[kind]?.start ?? setup.motors[kind].start;
  return { v_dc: start.v_dc, rpm: start.rpm, torque: start.torque, f_khz: start.f_sw / 1000, pwm: "" };
}

/** Each kind of motor's figures: the example for this device, with the user's own laid over. */
function settleMotors(state: State, setup: Setup, suggest: Suggest | null, changes: Change[]): void {
  for (const [kind, spec] of Object.entries(setup.motors)) {
    const example = { ...spec.values, ...suggest?.motors[kind]?.values };
    state.motors[kind] = settledMotor(state, kind, example, kind === state.kind ? spec : null, changes);
  }
}

/** Whether a motor is asked for a figure, as its magnets have it: one inductance, or the two axes'. */
const askedFor = (kind: string, key: string, now: Record<string, string | number>): boolean =>
  key !== "l" || fieldsOf(kind, [{ key, label: "", help: "" }], now).some((f) => f.key === key);

/** The figures held, as the example's magnets have them where the user typed none: the inductance
 *  held in the other form (the last application's one L against this one's Ld and Lq, or back) is
 *  let go, so the example's own is asked and put in, never the last motor's carried over. */
function heldFor(
  now: Record<string, string | number>,
  example: Record<string, string | number>,
  own: Set<string>,
): Record<string, string | number> {
  const magnets = example.magnets;
  if (magnets === undefined || own.has("magnets") || magnets === now.magnets) return now;
  const keep = inductanceKeys(String(magnets));
  const held: Record<string, string | number> = { ...now, magnets };
  for (const k of ["l", "ld", "lq"]) if (!keep.includes(k) && !own.has(k)) delete held[k];
  return held;
}

/** One kind of motor's figures moved to its example where the user has not typed their own.
 *  `shown`: the kind on the page, whose figures that move are said; null for any other. */
function settledMotor(
  state: State,
  kind: string,
  example: Record<string, string | number>,
  shown: MotorKind | null,
  changes: Change[],
): Record<string, string | number> {
  const own = new Set(state.motorOwn[kind] ?? []);
  const now = heldFor(state.motors[kind] ?? {}, example, own);
  const next = { ...now };
  for (const [key, value] of Object.entries(example)) {
    if (key === "type" || own.has(key) || now[key] === value || !askedFor(kind, key, now)) continue;
    next[key] = value;
    const field = shown && [...shown.fields, ...(shown.optional ?? [])].find((f) => f.key === key);
    if (!field) continue;
    const change = { path: `motors.${kind}.${key}`, label: field.label ?? key, unit: field.unit ?? "" };
    changes.push({ ...change, from: now[key] ?? "", to: value });
  }
  return next.magnets === undefined ? next : remagnetised(next, String(next.magnets));
}

/** The link's voltage is no longer a front end's to hold: the figure it held is let go, for
 *  every kind of motor, so the supply's voltage is the part's own start again. */
/** What one phase of a mains usually gives, W: 16 A at 230 V. A drive over it is fed from three. */
export const ONE_PHASE_MOST = 3700;

/** The design point's shaft power, W. */
export const shaftPower = (state: State): number =>
  ((Number(state.conditions.rpm) || 0) * Math.PI * (Number(state.conditions.torque) || 0)) / 30;

/** The usual voltage of a mains, one phase against three (line to line), where each is found. */
const USUAL_MAINS: [string, string][] = [
  ["230", "400"],
  ["120", "208"],
];

/** The usual voltage of the other count of phases, for a usual one; a figure of the user's own is kept. */
export function usualMains(state: State): void {
  const c = state.conditions;
  const three = c.mains_phases === "3";
  const pair = USUAL_MAINS.find((u) => u[three ? 0 : 1] === c.mains_v.trim());
  if (pair) c.mains_v = pair[three ? 1 : 0];
}

/** The drive is put on the mains: a point over what one phase gives starts on three phases,
 *  where the mains is still the usual one phase the page opens on. Returns whether it moved. */
export function ontoMains(state: State): boolean {
  const c = state.conditions;
  if (c.mains_phases !== "1" || shaftPower(state) <= ONE_PHASE_MOST) return false;
  if (!USUAL_MAINS.some((u) => u[0] === c.mains_v.trim())) return false;
  c.mains_phases = "3";
  usualMains(state);
  return true;
}

export function offTheLink(state: State): void {
  state.conditions.link_own = "";
  state.pointOf = Object.fromEntries(
    Object.entries(state.pointOf).map(([kind, typed]) => [
      kind,
      Object.fromEntries(Object.entries(typed).filter(([key]) => key !== "v_dc")),
    ]),
  );
}

/** A part that cannot stand the link a mains makes (the mains' crest is above the supply the
 *  part suits) is not left on the mains another part was put on: the supply goes back to what
 *  this part runs from, and the link's voltage with it. Returns what moved, to be said. */
export function leaveMains(state: State, suggest: Suggest | null): Change | null {
  if (state.supply !== "mains" || !suggest) return null;
  const crest = Math.SQRT2 * (Number(state.conditions.mains_v) || 230);
  if (suggest.v_supply >= crest) return null;
  const back = suggest.application?.supply ?? "one-way";
  state.supply = back;
  state.supplyOwn = false;
  state.conditions.fe_device = ""; // no front end off the mains, nor its part
  offTheLink(state);
  return { path: "supply", label: "Supply", unit: "", from: SUPPLY.mains, to: SUPPLY[back] };
}

/** What such an application's drive usually runs from, as the page opens it: a product that plugs
 *  into the wall (a washer, an air conditioner) on its AC mains, with its front end; else its own
 *  supply. Null where no application is known. A part that cannot stand the mains' link is put
 *  back on a DC supply by leaveMains. */
export function usualSupplyOf(suggest: Suggest | null): State["supply"] | null {
  const a = suggest?.application;
  if (!a) return null;
  if (a.mains) return "mains";
  return a.supply ?? null;
}

/** The figures of the point that follow the part. On the mains the link's voltage is the front
 *  end's to hold, unless the user typed one: it is left out. */
const pointKeys = (state: State): (keyof Point)[] =>
  state.supply === "mains" && !state.conditions.link_own ? POINT_KEYS.filter((k) => k !== "v_dc") : [...POINT_KEYS];

/**
 * Put every figure the user has not typed where the device under test starts it, and say
 * what moved. `suggest`: what suits the device under test; null when there is none, and the
 * page's own examples are the starting point.
 */
export function settle(state: State, setup: Setup, suggest: Suggest | null): Change[] {
  const changes: Change[] = [];
  if (!kindHeld(state) && suggest) {
    const kinds = Object.keys(suggest.motors).filter((k) => setup.motors[k]);
    const recommended = kinds.find((k) => suggest.motors[k].fit === "recommended");
    if (recommended && recommended !== state.kind) {
      const label = (k: string) => setup.motors[k].label;
      changes.push({ path: "kind", label: "Kind of motor", unit: "", from: label(state.kind), to: label(recommended) });
      state.kind = recommended;
    }
  }
  const supply = usualSupplyOf(suggest);
  if (supply && !state.supplyOwn && state.supply !== supply) {
    changes.push({ path: "supply", label: "Supply", unit: "", from: SUPPLY[state.supply], to: SUPPLY[supply] });
    state.supply = supply;
  }
  settlePack(state, suggest);
  settleMotors(state, setup, suggest, changes);
  const point = { ...startOf(state.kind, setup, suggest), ...state.pointOf[state.kind] };
  for (const key of pointKeys(state)) {
    const from = state.conditions[key];
    const to = point[key];
    if (from === to) continue;
    (state.conditions as Record<string, unknown>)[key] = to;
    const [label, unit] = POINT_LABELS[key];
    // The modulation going back to the usual one for the motor is said by its box.
    if (key !== "pwm") changes.push({ path: `conditions.${key}`, label, unit, from, to });
  }
  return changes;
}

/** The battery the application's products carry, put in where the user has typed none of its
 *  figures: it is then judged through the motion from the start, as such a product's is. */
function settlePack(state: State, suggest: Suggest | null): void {
  const pack = suggest?.application?.pack;
  const c = state.conditions;
  const now = () => JSON.stringify([c.pack_capacity, c.pack_i_discharge, c.pack_i_charge, c.pack_absorber]);
  // Untouched: empty, or still the pack an application put in. Anything typed is the user's.
  const untouched = now() === JSON.stringify(["", "", "", ""]) || now() === c.pack_put;
  if (!pack || state.supply !== "battery" || !untouched) return;
  c.pack_capacity = String(pack.capacity);
  c.pack_i_discharge = pack.i_discharge === undefined ? "" : String(pack.i_discharge);
  c.pack_i_charge = pack.i_charge === undefined ? "" : String(pack.i_charge);
  c.pack_absorber = pack.absorber ?? "";
  c.pack_put = now();
}

/** A figure put back where it was before the starting point moved: it is the user's own
 *  from then on, and stays. */
export function putBack(state: State, setup: Setup, change: Change): void {
  const [group, kind, key] = change.path.split(".");
  if (group === "kind") {
    const was = Object.keys(setup.motors).find((k) => setup.motors[k].label === change.from);
    if (was) state.kind = was;
    state.kindPicked = true;
  } else if (group === "motors") {
    state.motors[kind][key] = change.from;
    state.motorOwn[kind] = [...new Set([...(state.motorOwn[kind] ?? []), key])];
  } else if (group === "supply") {
    state.supply = change.from === SUPPLY.battery ? "battery" : change.from === SUPPLY.mains ? "mains" : "one-way";
    state.supplyOwn = true;
  } else if (group === "conditions") {
    own(state, kind as keyof Point, change.from);
  }
}

/** A figure of the supply or the point the user typed: theirs for this kind of motor. */
function own(state: State, key: keyof Point, value: string | number): void {
  (state.conditions as Record<string, unknown>)[key] = value;
  state.pointOf = { ...state.pointOf, [state.kind]: { ...state.pointOf[state.kind], [key]: value } };
}

/** The load as it stood before the starting point moved. */
export interface LoadBefore {
  kind: State["loadKind"];
  figures: State["load"];
  segments: State["segments"];
  phases: State["phases"];
  inertiaOwn: boolean;
}

/** The load put back where it was with the rest: the user's own from then on. Says whether it moved. */
export function loadBack(state: State, was: LoadBefore | undefined): boolean {
  if (!was || was.kind === state.loadKind) return false;
  Object.assign(state, { loadKind: was.kind, load: was.figures, segments: was.segments, phases: was.phases });
  state.inertiaOwn = was.inertiaOwn;
  state.loadPicked = was.kind;
  return true;
}
