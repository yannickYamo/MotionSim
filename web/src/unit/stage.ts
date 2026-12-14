// The drawing beside the steps while the unit is the application: its power path in the
// standard symbols, from its file on every step, warmed and marked from its answer once that
// is final; on the design, its circuit, closed in on the block whose door is open. The verdict
// strip carries the unit's word on the answer step, once final.

import { DESIGN, RESULTS } from "../steps";
import { app, ui } from "../store";
import { verdictMarkup } from "../verdictwords";
import { board } from "../views/design";
import { $ } from "../views/html";
import { unitTones } from "../views/unitblocks";
import { put } from "../views/morph";
import { unitSaid } from "./answer";
import { held, isUnitApp, shownUnit, unitFinal, unitOn } from "./journey";
import { unitCircuit } from "./circuit";
import { unitPlate } from "./plate";

/** The unit is on the page, or chosen from the tiles and not yet taken. */
export const unitShown = (): boolean => unitOn() || isUnitApp(ui.firstPick);

/** A unit's design and its answer are led by its circuit, in the place of the product's picture. */
export const unitCircuitOn = (): boolean => unitOn() && (app.state.step === DESIGN || app.state.step === RESULTS);

/** Draw the unit beside the steps. False where the unit is not shown: the drive's drawing is. */
export function renderUnitStage(): boolean {
  if (!unitShown()) {
    $("#plate").classList.remove("unit-plate", "circuit-plate");
    return false;
  }
  const u = shownUnit();
  const a = unitFinal() ? held.answer : null;
  const words = app.state.step === RESULTS ? unitSaid() : null;
  // While the answer is worked out the strip holds its place, as a drive's does, with no word.
  const waiting = app.state.step === RESULTS && held.asking;
  const strip = words ? verdictMarkup(words) : waiting ? `<span class="verdict waiting-word">Working out…</span>` : "";
  put($("#verdict-strip"), strip);
  const plate = $("#plate");
  const circuit = unitCircuitOn() && !!u;
  const design = app.state.step === DESIGN;
  plate.classList.toggle("unit-plate", !circuit);
  plate.classList.toggle("circuit-plate", circuit);
  put(plate, !u ? "" : circuit ? unitCircuit(u, a, design ? board.open : "", unitTones()) : unitPlate(a, u));
  put($("#switcher"), "");
  put($("#readouts"), "");
  put($("#pwm"), "");
  return true;
}
