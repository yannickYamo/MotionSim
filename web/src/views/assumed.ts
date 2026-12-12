// The drive a figure rests on while part of it is still the page's: the motor and its point,
// the load or both, said to be assumed, with the one press to set your own. Said over the
// answer and on the power path, the same way.

import { assumedPart } from "../drive";
import { escape, num, sentence, tied } from "../format";
import { icon } from "../icons";
import { LOAD, MOTOR } from "../steps";
import { app, res } from "../store";
import { askedSaid } from "./restson";

/** The figures of what is assumed: the motor and its point, the load, or both. */
function assumedFigures(what: "drive" | "motor" | "load"): string {
  const { state, setup } = app;
  const k = state.conditions;
  const motor = setup.motors[state.kind]?.label ?? state.kind;
  const preset = res.presets?.list.find((p) => p.id === state.loadKind)?.label;
  const load = (preset ?? res.suggestion?.data?.application?.label ?? "").toLowerCase();
  const said: string[] = [];
  if (what !== "load") said.push(`Motor ${num(k.v_dc)} V ${escape(motor)}`, `${num(k.rpm)} rpm, ${num(k.torque)} N·m`);
  if (what !== "motor" && load) said.push(`${escape(said.length ? load : sentence(load))} load`);
  return said.join(" · ") || "The load";
}

/** The drive the verdict is on, while part of it is assumed: the motor and its point, the load
 *  or both in one line of figures, said to be assumed, with the one press to set your own. */
export function assumedRow(): string {
  const what = assumedPart(app.state);
  // Once what the product must do is kept, the drive is the user's: nothing is said assumed.
  if (!what || askedSaid().length) return "";
  const go =
    `<button type="button" class="ghost set-drive" data-step="${what === "load" ? LOAD : MOTOR}">` +
    `Set your ${what}${icon("arrow-right")}</button>`;
  const how = what === "load" ? "" : ", sized to the part";
  return `<div class="assumed-row"><p>${tied(assumedFigures(what))}: <b>assumed</b>${how}.</p>${go}</div>`;
}
