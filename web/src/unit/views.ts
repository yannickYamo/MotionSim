// The battery power unit on each step of the walk, as a drive is: its practice card on the
// application step, its line on the power path, its parts, its duty under the one switch (its
// loads, its battery, its air), and its answer. Only the answer step asks the engine.

import "./unit.css";
import { escape } from "../format";
import { icon } from "../icons";
import { LOAD, MOTOR, DESIGN, RESULTS, SUPPLY } from "../steps";
import { unitPackRequest } from "../actions/designpack";
import { loadResults, resultsNow } from "../views/resultsload";
import { app, draw } from "../store";
import { waiting } from "../views/html";
import { nextButton } from "../views/rail";
import { stagePanel } from "../views/stageparts";
import { unitAnswer } from "./answer";
import { dutyFields } from "./fields";
import { held, shownUnit, UNIT_APPS, unitAnswerNow, unitFinal, unitName, usualUnit } from "./journey";
import { APPLICATIONS_BACK, goOn } from "../views/firstrun";
import { unitReasons } from "./line";
import type { UnitFile } from "./types";

/** The unit on the page, or the usual one while it is being chosen. */
const shown = (): UnitFile | null => shownUnit();

/** The unit products' tiles among the drives. Each product's usual unit is asked for with its
 *  tile, so its card opens whole when the tile is pressed. */
export function unitTiles(): string {
  for (const a of UNIT_APPS) void usualUnit(a.id).catch(() => null);
  return UNIT_APPS.map(
    (a) =>
      `<button type="button" class="app-tile" data-first-app="${a.id}">` +
      `<span class="app-mark">${icon(a.icon)}</span>` +
      `<span class="app-name">${escape(a.name)}</span></button>`,
  ).join("");
}

/** The unit chosen on the application step: what such units are built with, each stage with why. */
export function unitPractice(walking: boolean): string {
  const u = shown();
  if (!u) {
    void usualUnit().then(() => {
      draw.panel(true);
      draw.stage();
    });
    return waiting("Opening the unit such products are usually built as.");
  }
  return (
    `${walking ? APPLICATIONS_BACK : ""}<h2 tabindex="-1" class="first-title">${escape(unitName())}</h2>` +
    `<p class="lead">Common practice for this application.</p>` +
    `${unitReasons(u)}${walking ? "" : goOn("data-unit-use")}`
  );
}

/** The parts each stage uses, a chip a stage: each ranked on its own duty, the proposed first. */
export function unitPartsPanel(): string {
  return stagePanel(`<p class="quiet small">Each in its own file: <code>motionsim unit init</code>.</p>`);
}

const DUTY_OF: Record<number, ["loads" | "battery" | "air", string, string]> = {
  [MOTOR]: ["loads", "Loads", "What it runs and the output it makes."],
  [SUPPLY]: ["battery", "Battery", "The cells, their charging and the unit's own 12 V."],
  [LOAD]: ["air", "Air", "The air it works in, and the coldest its cells get."],
};
/** With an array, the last section is the sun's too. */
const SUN_AND_AIR: [string, string] = ["Sun and air", "The array, where it stands, and the air the unit works in."];

/** One section of the unit's duty. */
export function unitDutyPanel(): string {
  const k = app.state.step;
  const [which, ...words] = DUTY_OF[k];
  const [title, lead] = which === "air" && app.state.unit!.solar ? SUN_AND_AIR : words;
  return (
    `<h2 tabindex="-1">${title}</h2><p class="lead">${lead}</p>` +
    `<form class="unit-form" novalidate>${dutyFields(which, app.state.unit!)}</form>${nextButton(k)}`
  );
}

/** What was said of the last export of the controllers, and for which unit: never shown under
 *  the answer of a unit changed since. */
export const exported = { said: "", key: "" };

/** The unit's answer, asked here and only here: its box, the rest a press under it, then the
 *  Design Pack (the unit has no bench plan on the page). */
export function unitResultsPanel(): string {
  unitAnswerNow();
  const back = `<button type="button" class="ghost" data-step="${DESIGN}">${icon("arrow-left")}Back</button>`;
  const said = exported.key === JSON.stringify(app.state.unit) ? exported.said : "";
  const { top, rest } = unitAnswer(said);
  const results = resultsNow();
  if (!results) void loadResults().then(() => app.state.step === RESULTS && draw.panel(true));
  const final = unitFinal() && !!held.answer;
  const pack = results && !held.fault ? results.packPlace(final, unitPackRequest(app.state.unit), false) : "";
  return (
    `<div class="answer-top"><h2 tabindex="-1">The answer</h2>${top}</div>` +
    `<div class="answer-rest is-short">${rest}${pack}` +
    `<div class="actions results-actions">${back}<span></span></div></div>`
  );
}
