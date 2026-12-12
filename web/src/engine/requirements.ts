// What the product must do: its requirements asked of the engine for the application on the
// page, an entry kept in the page's state and sent with every request that builds the load, and
// what a change moved said once the design is worked out again, with Undo.

import { api } from "../api";
import type { LoadPreset, Requirement, RequirementsAnswer } from "../api";
import { numberOr } from "../parse";
import { save } from "../state";
import { requirementsSent as sent } from "../requirementsent";
import { app, draw, res, ui } from "../store";
import { forgetUnit, unitAppNow, unitOn } from "../unit/journey";
import type { UnitFile } from "../unit/types";
import { presetsFor } from "./loads";
import { suggestFor } from "./suggest";

/** A figure as the step writes it: a few significant figures, no trailing zeros. */
export const figure = (v: number, digits = 4): string => String(Number(v.toPrecision(digits)));

/** The application whose requirements are asked: the unit's product, else the drive's
 *  application as the engine named it for the part under test. */
export function requirementsApp(): string {
  if (unitOn()) return unitAppNow();
  return res.suggestion?.data?.application?.id || app.state.loadKind || "";
}

/** The requirements entered, as a request sends them (state.requirementsSent). */
export const requirementsSent = (): Record<string, number> | undefined => sent(app.state);

/** What the engine said of the application's requirements, and for which request. */
export const reqAsked = { key: "", answer: null as RequirementsAnswer | null, fault: "" };

/** A figure typed that is not one the requirement takes: the text kept as typed, and why. */
export const reqWrong = new Map<string, { text: string; why: string }>();

function bodyNow(): Record<string, unknown> | null {
  const application = requirementsApp();
  if (!application) return null;
  const { rpm, torque } = app.state.conditions;
  const unit = unitOn() ? { unit: app.state.unit } : {};
  return { application, rpm, torque, requirements: requirementsSent(), ...unit };
}

/** The requirements of the design as it stands: asked once for it, the step drawn again when
 *  they come. Null while they are on their way, or where there is no application. */
export function requirementsNow(): RequirementsAnswer | null {
  const body = bodyNow();
  if (!body) return null;
  const key = JSON.stringify(body);
  if (reqAsked.key === key) return reqAsked.answer;
  const kept = reqAsked.answer?.application === body.application ? reqAsked.answer : null;
  Object.assign(reqAsked, { key, answer: kept, fault: "" });
  api.requirements(body).then(
    (a) => {
      if (reqAsked.key !== key) return;
      reqAsked.answer = a;
      draw.panel(true);
      draw.stage();
    },
    (e: unknown) => {
      if (reqAsked.key !== key) return;
      reqAsked.fault = e instanceof Error ? e.message : String(e);
      draw.panel(true);
    },
  );
  return kept;
}

/** The figures a requirement can move, as they stand, by name: the load's, its duty's, its
 *  usual motor's point and the supply for a drive; the unit file's fields for a unit. */
type Figures = Record<string, string>;

const words = (key: string): string => key.replace(/[._]/g, " ");

function flat(at: unknown, prefix = "", out: Figures = {}): Figures {
  if (typeof at === "number") out[words(prefix)] = figure(at, 3);
  else if (at && typeof at === "object")
    for (const [k, v] of Object.entries(at)) flat(v, prefix ? `${prefix}.${k}` : k, out);
  return out;
}

function presetFigures(p: LoadPreset): Figures {
  const stretches = p.phases?.length ? p.phases.flatMap((x) => x.segments) : p.segments;
  const top = Math.max(0, ...stretches.map((s) => Math.abs(s.speed_end)));
  const point = p.motor?.point;
  return {
    ...flat(p.load),
    "load's top speed": `${figure(top, 3)} rpm`,
    duty: `${figure((p.duration ?? 0) / 60, 3)} min`,
    ...(point ? { "motor's point": `${figure(point.torque, 3)} N·m at ${figure(point.rpm, 4)} rpm` } : {}),
  };
}

/** A unit file's fields a requirement is, as the moved line names them, with their units. */
const UNIT_FIELDS: Record<string, [string, string]> = {
  "pack.capacity": ["pack", " Ah"],
  "solar.series": ["modules in series", ""],
  "load.kw": ["loads", " kW"],
  "output.rated_kva": ["rating", " kVA"],
  "home.kwh": ["daily use", " kWh"],
  "grid.backup_kw": ["backup", " kW"],
  "grid.outage_hours": ["outage", " h"],
  "chargers.dc_fast_kw": ["DC fast charge", " kW"],
};

function unitFigures(): Figures {
  const rows = reqAsked.answer?.requirements ?? [];
  const u = app.state.unit as unknown as Record<string, Record<string, unknown> | null>;
  return Object.fromEntries(
    rows.map((r) => {
      const [section, key] = r.moves.split(".");
      const [name, unit] = UNIT_FIELDS[r.moves] ?? [words(r.moves), ""];
      return [name, `${figure(Number(u?.[section]?.[key] ?? NaN), 4)}${unit}`];
    }),
  );
}

export function figuresNow(): Figures {
  if (unitOn()) return unitFigures();
  const p = res.presets?.list.find((x) => x.id === requirementsApp());
  const supply = res.suggestion?.data?.v_supply;
  return { ...(p ? presetFigures(p) : {}), ...(supply ? { supply: `${figure(supply, 3)} V` } : {}) };
}

/** The last requirement changed: what it was, what moved, and the inputs to go back to. */
export interface ReqMoved {
  what: string;
  moves: string;
  pending: boolean;
  was: Figures;
  back: { requirements?: Record<string, number>; unit: UnitFile | null };
}
export const reqMoved = { now: null as ReqMoved | null };

/** What moved, against the figures before the change: each that did, with what it was. */
export function movedSaid(m: ReqMoved): string {
  if (m.pending) return "working out what moved.";
  const now = figuresNow();
  const each = Object.entries(now)
    .filter(([k, v]) => k in m.was && m.was[k] !== v)
    .map(([k, v]) => `${k} ${v} (was ${m.was[k]})`);
  return each.length ? `${each.join(", ")}.` : "nothing the design is built from moved.";
}

/** The design worked out again for the requirements as they now stand. */
async function resolve(moves: string, row?: Requirement): Promise<void> {
  if (unitOn()) return unitResolved(row);
  if (moves === "supply") {
    res.suggestion = null;
    await suggestFor();
  }
  await presetsFor();
}

/** A unit's requirements are fields of its file: written in by the engine, the unit kept as
 *  the user's own. A requirement emptied goes back to its proposal. */
async function unitResolved(row?: Requirement): Promise<void> {
  const entered = requirementsSent() ?? {};
  const back = row && !(row.key in entered) ? { [row.key]: row.proposed } : {};
  const body = { application: unitAppNow(), unit: app.state.unit, requirements: { ...entered, ...back } };
  const a = await api.requirements(body);
  if (!a.unit) return;
  app.state.unit = a.unit as unknown as UnitFile;
  app.state.unitOwn = true;
  forgetUnit();
}

/** A requirement's box left after an entry: kept, the design worked out again, and what moved
 *  said. An empty box is the proposal again; a figure out of its bounds is said and not taken. */
export async function requirementChanged(el: HTMLInputElement): Promise<void> {
  const key = el.dataset.req ?? "";
  const row = reqAsked.answer?.requirements.find((r) => r.key === key);
  if (!row) return;
  const text = el.value.trim();
  const value = text === "" ? null : numberOr(text, null, row.unit);
  if (text !== "" && (value === null || value < row.low || value > row.high)) {
    reqWrong.set(key, { text, why: `${row.label} is ${figure(row.low, 6)} to ${figure(row.high, 6)} ${row.unit}.` });
    return draw.panel(true);
  }
  reqWrong.delete(key);
  const was = app.state.requirements ?? {};
  const next: Record<string, number> = { ...was };
  if (value === null) delete next[key];
  else next[key] = value;
  if (JSON.stringify(next) === JSON.stringify(was)) return draw.panel(true);
  const what = value === null ? `${row.label} back to its proposal` : `${row.label} at ${text} ${row.unit}`;
  const back = { requirements: app.state.requirements, unit: structuredClone(app.state.unit) };
  reqMoved.now = { what, moves: row.moves, pending: true, was: figuresNow(), back };
  app.state.requirements = Object.keys(next).length ? next : undefined;
  mainsFrom(row, value);
  ui.unsaved = !save(app.state);
  draw.panel(true);
  await settled(row.moves, row);
}

/** The mains' voltage is one figure: the Mains requirement is the mains the drive is fed from. */
function mainsFrom(row: Requirement, value: number | null): void {
  if (row.key.endsWith(".mains")) app.state.conditions.mains_v = String(value ?? row.proposed);
}

async function settled(moves: string, row?: Requirement): Promise<void> {
  const m = reqMoved.now;
  try {
    await resolve(moves, row);
  } finally {
    if (m) m.pending = false;
    ui.unsaved = !save(app.state);
    draw.panel(true);
    draw.stage();
  }
}

/** The last requirement changed taken back, in one press: the requirements, and a unit's
 *  file, as they stood. */
export async function undoRequirement(): Promise<void> {
  const m = reqMoved.now;
  if (!m) return;
  reqMoved.now = null;
  reqWrong.clear();
  app.state.requirements = m.back.requirements;
  const mains = reqAsked.answer?.requirements.find((r) => r.key.endsWith(".mains"));
  if (mains) app.state.conditions.mains_v = String(m.back.requirements?.[mains.key] ?? mains.proposed);
  if (unitOn() && m.back.unit) {
    app.state.unit = m.back.unit;
    forgetUnit();
  }
  ui.unsaved = !save(app.state);
  draw.panel(true);
  document.querySelector<HTMLElement>("#panel h2")?.focus();
  if (!unitOn()) await resolve(m.moves);
}
