// The battery power unit walked as a drive is: chosen on the application step, its power path
// drawn from its own file, its parts said, its duty (the loads, the battery, the air) under the
// one switch, and its answer worked out on the answer step and only there. What is kept of it is
// the unit's file in the page's state, saved, restored and shared as a drive's figures are.

import { streamed } from "../api/stream";
import { send } from "../api/transport";
import { startWaiting } from "../elapsed";
import { save } from "../state";
import { got, Line } from "../requests";
import { LOAD, MOTOR, RESULTS, SUPPLY } from "../steps";
import { forgetBank } from "./bank";
import { forgetSources } from "./sources";
import { forgetBeside } from "./beside";
import { app, draw, ui } from "../store";
import type { UnitAnswer, UnitFile, UnitKeyFigures } from "./types";

/** The unit is the application on the page. */
export const unitOn = (): boolean => app.state.unit !== null;

/** The application id the unit's tile carries, and the one the page's state keeps for any unit. */
export const UNIT_APP = "unit";

/** The products walked as a unit: each a tile, each with its own usual file. */
export const UNIT_APPS: { id: string; name: string; icon: string }[] = [
  { id: UNIT_APP, name: "Battery power unit", icon: "battery-charging" },
  { id: "home_battery", name: "Home battery with solar", icon: "home" },
  { id: "string_inverter", name: "Solar inverter with battery", icon: "solar-panel" },
  { id: "power_station", name: "Portable power station", icon: "plug" },
];

export const isUnitApp = (id: string): boolean => UNIT_APPS.some((a) => a.id === id);

/** The product a unit's file is. */
export const appOf = (u: UnitFile | null): string => u?.application ?? UNIT_APP;

/** The unit product in view: the one picked among the tiles, else the design's own. */
export const unitAppNow = (): string => {
  // Asked while a kept state is still being read too, before the page has one.
  const held = (app.state as typeof app.state | undefined)?.unit ?? null;
  return isUnitApp(ui.firstPick) ? ui.firstPick : appOf(held);
};

/** Its name. */
export const unitName = (id = unitAppNow()): string => UNIT_APPS.find((a) => a.id === id)?.name ?? UNIT_APPS[0].name;

/** The unit's runs through time as last drawn, and for which unit: kept so that a redraw of
 *  the answer keeps them. Drawn by ./time, fetched only when pressed for. */
export const timeKept = { key: "", html: "" };

/** The runs drawn for this unit, if they were run for it as it stands. */
export const timeShown = (unit: UnitFile): string => (timeKept.key === JSON.stringify(unit) ? timeKept.html : "");

/** The duty's three sections of the unit, as its switch names them. */
export const unitDutyNames = (): [number, string][] => [
  [MOTOR, "Loads"],
  [SUPPLY, "Battery"],
  [LOAD, app.state.unit?.solar ? "Sun and air" : "Air"],
];

/** The unit each product is usually built as, once the engine has said it. */
const usual = new Map<string, UnitFile>();

const asking = new Map<string, Promise<UnitFile>>();

/** A product's usual file, asked once: a second asker waits on the first's answer, and one that
 *  did not come is asked again. */
export async function usualUnit(id = unitAppNow()): Promise<UnitFile> {
  if (!asking.has(id)) {
    const came = send<{ unit: UnitFile }>("/api/unit/usual", { application: id }).then((r) => {
      usual.set(id, r.unit);
      return r.unit;
    });
    came.catch(() => asking.delete(id));
    asking.set(id, came);
  }
  return structuredClone(await asking.get(id)!);
}

/** The usual unit, where it has come: what the application card and a reset read. */
export const usualNow = (id = unitAppNow()): UnitFile | null => usual.get(id) ?? null;

/** The unit shown: the design's own where it is the product in view, else that product's usual one. */
export const shownUnit = (): UnitFile | null =>
  app.state.unit && appOf(app.state.unit) === unitAppNow() ? app.state.unit : usualNow();

/** The unit's answer as it stands: for which file, whether it is being worked out (since when),
 *  and why none came. */
export const held = {
  key: "",
  answer: null as UnitAnswer | null,
  /** The key figures found so far while the answer is worked out. */
  early: null as UnitKeyFigures | null,
  asking: false,
  started: 0,
  fault: "",
  /** The boost as it was, kept while it is out, to put back as it was. */
  boost: null as UnitFile["boost"],
};

/** The unit's answers: the one asked last is the one wanted. */
const asked = new Line();

/** Nothing of an answer before is kept: a whole new state is put in place, or a drive chosen. */
export function forgetUnit(): void {
  asked.letGo();
  Object.assign(held, { key: "", answer: null, early: null, asking: false, started: 0, fault: "" });
  forgetBeside();
  forgetBank();
  forgetSources();
  letPanelGo();
}

const keyOf = (u: UnitFile): string => JSON.stringify(u);

/** The answer is the unit's as it now stands, and nothing is being worked out. */
export function unitFinal(): boolean {
  const u = app.state.unit;
  return !!u && !held.asking && !held.fault && !!held.answer && held.key === keyOf(u);
}

/** The answer for the unit as it stands, asked on the answer step and only there; while it is
 *  worked out, the step says so with the seconds counted. */
export function unitAnswerNow(): void {
  const u = app.state.unit;
  if (!u || app.state.step !== RESULTS) return;
  const key = keyOf(u);
  if (held.key === key && (held.asking || held.answer || held.fault)) return;
  // The seconds are counted where the answer will be, from now.
  Object.assign(held, { key, asking: true, fault: "", early: null, started: startWaiting() });
  // The key figures come first, each as it is found, into the places held for them.
  const onStep = (stop: AbortSignal) => (step: unknown) => {
    const found = (step as { figures?: UnitKeyFigures }).figures;
    if (stop.aborted || !found) return;
    held.early = found;
    draw.panel(true);
  };
  void asked
    .ask((stop) => streamed<UnitAnswer>("/api/unit", u, onStep(stop), stop))
    .then(
      (a) => {
        if (!got(a)) return;
        Object.assign(held, { answer: a, asking: false });
        landed();
      },
      (e: unknown) => {
        Object.assign(held, { asking: false, fault: e instanceof Error ? e.message : String(e) });
        landed();
      },
    );
}

/** The height held while a way taken was worked out (presses.ts holdPanel) is let go. */
function letPanelGo(): void {
  document.querySelector<HTMLElement>("#panel")?.style.removeProperty("min-height");
}

function landed(): void {
  draw.panel(true);
  letPanelGo();
  draw.stage();
  draw.rail();
}

/** The unit chosen as the application: its usual file, an example until a figure is changed. */
export async function takeUnit(): Promise<void> {
  const { state } = app;
  // Another product picked than the one on the page: its usual unit takes the page.
  if (!state.unit || appOf(state.unit) !== unitAppNow()) {
    state.unit = await usualUnit();
    state.unitOwn = false;
    forgetUnit();
  }
  state.application = UNIT_APP;
  // The unit has no drive's front end: a part chosen for one is let go.
  state.conditions.fe_device = "";
  held.boost = state.unit.boost;
  save(state);
}

/** A drive chosen: the unit is put away. */
export function dropUnit(): void {
  app.state.unit = null;
  app.state.unitOwn = false;
  if (app.state.application === UNIT_APP) app.state.application = "";
  forgetUnit();
}

/** A figure written as the engine takes it: a number where it reads as one, else nothing. */
const figure = (text: string): number | null => {
  const v = Number(text.replace(",", ".").trim());
  return text.trim() !== "" && Number.isFinite(v) ? v : null;
};

/** One of the unit's figures or words changed on its step: kept, and the answer is no longer
 *  the one shown. Nothing is asked until the answer step. */
export function setUnitField(el: HTMLInputElement): void {
  const u = app.state.unit;
  if (!u) return;
  const sections = u as unknown as Record<string, Record<string, unknown> | null | number>;
  const choice = el.dataset.unitChoice;
  if (choice === "boost") return boostInOrOut(u, el.value === "on");
  if (choice) {
    const [section, key] = choice.split(".");
    const at = sections[section];
    if (at && typeof at === "object") at[key] = el.value;
  } else if (el.dataset.unitSection && el.dataset.unitKey) {
    const v = figure(el.value);
    if (v === null) return;
    const section = el.dataset.unitSection;
    const at = sections[section];
    if (section === "cells_cold") u.cells_cold = v;
    else if (at && typeof at === "object") at[el.dataset.unitKey] = v;
  } else return;
  kept(!!choice);
}

/** The boost taken out (kept, to put back as it was) or put back. With none kept (a unit
 *  restored with its boost out), the usual boost is put back once the engine has said it. */
function boostInOrOut(u: UnitFile, on: boolean): void {
  if (!on) held.boost = u.boost ?? held.boost;
  const back = held.boost ?? usualNow(appOf(u))?.boost ?? null;
  if (on && !back) {
    void usualUnit().then((x) => {
      if (app.state.unit !== u) return;
      u.boost = structuredClone(x.boost);
      kept(true);
    });
    return;
  }
  u.boost = on ? back : null;
  kept(true);
}

/** A change of the unit kept: saved, and what shows it drawn again (the step itself for a press). */
function kept(redraw: boolean): void {
  app.state.unitOwn = true;
  ui.unsaved = !save(app.state);
  draw.rail();
  if (redraw) draw.panel(true);
  draw.stage();
}
