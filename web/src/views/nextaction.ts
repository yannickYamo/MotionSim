// The answer unburied: each key figure opens the analysis it comes from, and one next action
// stands under the verdict, chosen from the checks the engine already made. Nothing is worked out
// here; every press is one the page already has (a tab, the switching event, a figure's box, the lab).

import type { Candidate, Check } from "../api";
import { escape, sentence } from "../format";
import { icon } from "../icons";
import { app } from "../store";
import { isAction, toFigure } from "./html";

/** Where each key figure's analysis is: the loss period by period, the junction's temperature
 *  over the motion, the load margin against the operating limits. */
export const FIGURE_OPENS = {
  loss: ['data-tab="losses"', "Loss by period"],
  tj: ['data-tab="motion"', "Its temperature"],
  margin: ['data-tab="limits"', "Its operating limits"],
} as const;

/** A key figure's cell with the press to its analysis under its note. */
export function opening(cell: string, which: keyof typeof FIGURE_OPENS): string {
  const [attrs, words] = FIGURE_OPENS[which];
  // On its own tab the analysis is what is shown: no press to it.
  if (attrs === `data-tab="${app.state.tab}"`) return cell;
  const press = `<button type="button" class="link figure-open" ${attrs}>${words}${icon("arrow-right")}</button>`;
  return cell.replace(/<\/dd><\/div>$/, `${press}</dd></div>`);
}

/** A check's topic and the analysis that shows it: the switching event for what happens on an
 *  edge, the temperature for heat, the limits for a current or a trip. */
const TOPIC_OPENS: Record<string, [string, string]> = {
  voltage: ['data-event-show=""', "See the switching event"],
  "dead time": ['data-event-show=""', "See the switching event"],
  temperature: ['data-tab="motion"', "See its temperature"],
  current: ['data-tab="limits"', "See the operating limits"],
  trip: ['data-tab="limits"', "See the operating limits"],
};

/** The one thing to do next, under the verdict: for the first check that asks for a change (a fail
 *  before a caution), the box of the figure it is about, else the analysis that shows it. "" where
 *  there is none: every check passes, and the foot's primary leads on to the lab. */
export function nextAction(c: Candidate): string {
  const asks = [
    ...c.checks.filter((x) => x.level === "fail"),
    ...c.checks.filter((x) => x.level !== "fail" && isAction(x)),
  ];
  const first: Check | undefined = asks[0];
  if (first?.field) return said(first, toFigure(first).trim());
  const opens = first ? TOPIC_OPENS[first.topic] : undefined;
  if (first && opens) return said(first, `<button type="button" class="link" ${opens[0]}>${opens[1]}</button>`);
  // Where every check passes the next place is the control lab, and the answer's foot is its one
  // way in: no line here says it a second time.
  return "";
}

const said = (x: Check, press: string) =>
  `<p class="next-action">${icon("arrow-right")}<span>Next, for ${escape(sentence(x.topic).toLowerCase())}:</span>` +
  `${press}</p>`;
