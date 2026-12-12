// The drawing beside the steps while the unit is the application: its power path in the
// standard symbols, from its file on every step, warmed and marked from its answer once that
// is final. The verdict strip carries the unit's word on the answer step, once final.

import { RESULTS } from "../steps";
import { app, ui } from "../store";
import { verdictMarkup } from "../verdictwords";
import { $ } from "../views/html";
import { put } from "../views/morph";
import { unitSaid } from "./answer";
import { held, isUnitApp, shownUnit, unitFinal, unitOn } from "./journey";
import { unitPlate } from "./plate";

/** The unit is on the page, or chosen from the tiles and not yet taken. */
export const unitShown = (): boolean => unitOn() || isUnitApp(ui.firstPick);

/** Draw the unit beside the steps. False where the unit is not shown: the drive's drawing is. */
export function renderUnitStage(): boolean {
  if (!unitShown()) {
    $("#plate").classList.remove("unit-plate");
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
  plate.classList.add("unit-plate");
  put(plate, u ? unitPlate(a, u) : "");
  put($("#switcher"), "");
  put($("#readouts"), "");
  put($("#pwm"), "");
  return true;
}
