// What a drive's design gives the blocks' "so what" (sowhat.ts): every figure a sentence may
// name, written as the page writes figures, and every fact a sentence may rest on, each from the
// design as it stands and its answer. Null until it is known: nothing here is typed in.

import type { PathAnswer } from "../api";
import { MADE_UP, MADE_UP_FAST } from "../controllerstate";
import { requirementsNow, figure } from "../engine/requirements";
import { eng, escape, num, percent, ratio, watts } from "../format";
import { pathNow } from "../actions/path";
import { frontEndNow } from "../actions/frontend";
import { counted, soWhat } from "../sowhat";
import type { Known } from "../sowhat";
import { app, res, underTest } from "../store";
import { controllerAnswer } from "./controllerask";
import { judgedPart } from "./doorsetup";
import { solved } from "./frontend";
import { charged } from "./protect";

type Filled = Record<string, string | null>;

/** The power the shaft gives at the design point, W. */
export const shaftW = (): number => {
  const c = app.state.conditions;
  return (Number(c.torque) * Number(c.rpm) * 2 * Math.PI) / 60;
};

/** A figure as a sentence writes it: to three figures, its thousands set apart from ten thousand up
 *  (1400 rpm and a 1200 V class as the rows write them, 100 000 rpm). */
export const written = (v: number): string => (Math.abs(v) >= 1e4 ? ratio(v) : String(Number(v.toPrecision(3))));

/** A figure with its unit, or null where there is none to write. */
const fig = (v: number | null | undefined, unit: string): string | null =>
  typeof v === "number" && Number.isFinite(v) && v > 0 ? `${written(v)} ${unit}` : null;
const power = (w: number | null | undefined): string | null =>
  typeof w === "number" && Number.isFinite(w) && w > 0 ? watts(w) : null;

const NAMED: [number, string][] = [
  [1 / 4, "a quarter"],
  [1 / 3, "a third"],
  [1 / 2, "half"],
  [2 / 3, "two thirds"],
  [3 / 4, "three quarters"],
];
/** A share as a sentence says it: the common fraction it lies on, else in percent. */
export function share(x: number): string {
  return NAMED.find(([v]) => Math.abs(x - v) <= 0.04)?.[1] ?? percent(x, 0);
}

/** How many times one figure is another: "twice", "3.4 times". */
export const times = (x: number): string => (Math.abs(x - 2) <= 0.15 ? "twice" : `${num(x, 2)} times`);

/** The shares of the loss that tell conduction and switching apart: within these, they are even. */
const EVEN = [0.45, 0.55];

/** The battery at full charge, V; null on any other supply. */
function fullCharge(): number | null {
  const c = app.state.conditions;
  if (app.state.supply !== "battery") return null;
  return Number(c.v_charged) || charged(Number(c.v_dc) || 0, c.pack_chemistry) || null;
}

/** The motor's back-EMF between lines at the design speed, V, where its speed constant gives it. */
function backEmf(): number | null {
  const { state } = app;
  const kv = Number(state.motors[state.kind]?.kv);
  return state.kind === "pmsm" && kv > 0 ? Number(state.conditions.rpm) / kv : null;
}

/** The motor in force, its figures as numbers (0 where it has none), and the design's electrical frequency. */
function motorNow(): { pairs: number; l: number; iMax: number; fEl: number } {
  const { state } = app;
  const m = state.motors[state.kind] ?? {};
  const pairs = Number(m.pole_pairs) || 0;
  return {
    pairs,
    l: Number(m.l ?? m.ld) || 0,
    iMax: Number(m.i_max) || 0,
    fEl: (Number(state.conditions.rpm) / 60) * pairs,
  };
}

/** The design point, its bus and its motor. */
function designSlots(): Filled {
  const c = app.state.conditions;
  const m = motorNow();
  return {
    shaft_w: power(shaftW()),
    torque: fig(Number(c.torque), "N·m"),
    rpm: fig(Number(c.rpm), "rpm"),
    bus_v: fig(Number(c.v_dc), "V"),
    khz: fig(Number(c.f_khz), "kHz"),
    f_el: m.fEl > 0 ? eng(m.fEl, "Hz") : null,
    poles: m.pairs > 0 ? counted(2 * m.pairs) : null,
    l_motor: m.l > 0 ? eng(m.l, "H") : null,
    i_limit: fig(m.iMax, "A"),
    v_charged: fig(fullCharge(), "V"),
    emf_v: fig(backEmf(), "V"),
  };
}

/** What was asked of the product, each requirement by its name, and its cells where it has them. */
function askedSlots(): Filled {
  const asked = requirementsNow()?.requirements ?? [];
  const cells = asked.find((r) => r.key.endsWith(".cells"))?.value;
  const each = asked.map((r) => [`req.${r.key.split(".").pop()}`, `${figure(r.value)} ${r.unit}`]);
  return {
    ...(Object.fromEntries(each) as Filled),
    cells: cells ? counted(cells) : null,
    cell_cut: cells ? percent(1 / (cells + 1), 0) : null,
  };
}

/** The part under test: its class, alone and over the bus, and what it loses at the design point. */
function partSlots(): Filled {
  const part = app.setup.devices.find((d) => d.id === underTest());
  const v = Number(app.state.conditions.v_dc);
  const c = judgedPart();
  const r = c?.result;
  return {
    v_class: fig(part?.v_max, "V"),
    class_x: part && v > 0 ? times(part.v_max / v) : null,
    i_peak: fig(c?.i_peak, "A"),
    loss_w: power(r?.loss),
    cond_w: power(r?.conduction),
    sw_w: power(r?.switching),
    lead_share: r && r.loss > 0 ? share(Math.max(r.conduction, r.switching) / r.loss) : null,
  };
}

/** The front end and the control supplies, from their answers. */
function stageSlots(a: PathAnswer | null): Filled {
  const fe = solved()?.result;
  const aux = a?.stages.find((s) => s.id === "aux");
  return {
    mains_w: power(fe?.p_in),
    fe_loss: power(fe?.loss),
    pf: fe ? fe.power_factor.toFixed(2) : null,
    supply_w: power(aux?.drawn),
    gate_v: fig(aux?.rails?.[0]?.v_out, "V"),
  };
}

/** The controller's step: its rate, its share of the processor, and its steps in a turn of the current. */
function controllerSlots(): Filled {
  const ctrl = controllerAnswer().answer;
  const rate = ctrl?.scheme?.f_control ?? 0;
  const load = ctrl?.chosen.step?.load;
  const fEl = motorNow().fEl;
  return {
    control_khz: fig(rate / 1000, "kHz"),
    cpu_load: typeof load === "number" ? percent(load, 0) : null,
    steps_turn: rate > 0 && fEl > 0 ? num(rate / fEl, 2) : null,
  };
}

/** One of two words by a yes or no, or null where it is not known. */
const either = (known: boolean, yes: boolean, a: string, b: string): string | null => (known ? (yes ? a : b) : null);

/** The facts of the design itself: its part, its motor, its supply and its bus. */
function designFacts(): Filled {
  const { state } = app;
  const v = Number(state.conditions.v_dc);
  const part = underTest();
  const emf = backEmf();
  const full = fullCharge() ?? 0;
  return {
    part: either(!!part, part === state.application, "ours", "other"),
    kind: state.kind,
    magnets: String(state.motors[state.kind]?.magnets ?? "") || null,
    supply: state.supply,
    emf: either(emf !== null && v > 0, (emf ?? 0) > v, "above", "below"),
    touch: either(full > 0, full < 60, "safe", "not"),
    sixty: either(full > 0, full >= 45 && full < 60, "tight", "roomy"),
    traction: v >= 600 ? "high" : "low",
    pwm: String(state.conditions.pwm).startsWith("discontinuous") ? "clamped" : "continuous",
  };
}

/** Which of conduction and switching leads the part's loss, once it is judged. */
function leadFact(): string | null {
  const r = judgedPart()?.result;
  if (!r || !(r.loss > 0)) return null;
  const cond = r.conduction / r.loss;
  return cond >= EVEN[1] ? "conduction" : cond <= EVEN[0] ? "switching" : "even";
}

const CONTROLLER: Record<string, string> = { [MADE_UP]: "standard", [MADE_UP_FAST]: "fast" };

/** The scheme in force and the class of the controller it runs on. */
function controllerFacts(): Filled {
  const ctrl = controllerAnswer().answer;
  return {
    scheme: ctrl?.scheme?.id ?? null,
    controller: ctrl ? (CONTROLLER[ctrl.chosen.id] ?? "other") : null,
  };
}

/** The facts the answers give: the front end's circuit, the supplies' way, the scheme, the controller. */
function answerFacts(a: PathAnswer | null): Filled {
  const front = solved();
  const aux = a?.stages.find((s) => s.id === "aux");
  const rail = aux?.rails?.[0];
  return {
    ...controllerFacts(),
    lead: leadFact(),
    front: either(!!front, !!front?.choices.find((x) => x.id === front.chosen)?.shapes, "pfc", "rectifier"),
    gate: aux?.gate ?? null,
    rail: rail ? (rail.own ? "own" : (rail.kind ?? null)) : null,
  };
}

/** Whether an answer that gives some of the figures is still on its way. */
function waiting(): boolean {
  const ctrl = controllerAnswer();
  const front = app.state.supply === "mains" ? frontEndNow() : null;
  const point = !res.proposal && !res.blocked && !res.fault;
  return !!pathNow()?.asking || res.stale || point || (!ctrl.answer && !ctrl.refused) || front === "asking";
}

/** Everything known of the drive's design, for its blocks' sentences. */
export const driveKnown = (a: PathAnswer | null): Known => ({
  slots: { ...designSlots(), ...askedSlots(), ...partSlots(), ...stageSlots(a), ...controllerSlots() },
  facts: { ...designFacts(), ...answerFacts(a) },
  waiting: waiting(),
});

/** A block's "so what" on the drive as it stands, as HTML; null where its generic reason stands. */
export function driveWhy(block: string, a: PathAnswer | null): string | null {
  return soWhat(app.setup.so_what?.[app.state.application]?.[block], driveKnown(a));
}

/** A block's "so what" with the engine's own reason for this design after it; null with no "so what". */
export const withOwn = (why: string | null, own: string): string | null =>
  why === null ? null : own ? `${why} ${escape(own)}` : why;
