// The first visit's presses: an application chosen, the part to go on with, and a part of the
// user's own typed into the compact table.

import { addTyped } from "../actions/parts";
import { middleOf } from "../pasted";
import { save } from "../state";
import { MOST } from "../steps";
import { app, draw, picked, ui } from "../store";
import { at } from "../views/html";
import { partsChanged } from "./redraw";

export function bringExample(made: string): void {
  const { state } = app;
  state.devices = [...new Set([...state.devices, made])].slice(-MOST);
  state.added = [...new Set([...state.added, made])];
  save(state);
  partsChanged();
  (at(`[data-drop-device="${made}"]`) ?? at("#panel h2"))?.focus({ preventScroll: true });
}

/** The first visit's own part: the ways to bring it, and the compact table. */
export function openYourPart(): void {
  ui.yourPart = true;
  draw.panel();
  at<HTMLElement>("#drop")?.focus({ preventScroll: true });
}

/** Back to the first visit's question. */
export function firstBack(): void {
  ui.yourPart = false;
  draw.panel();
}

/** The first visit's application, chosen: what its drives are built with is said next. */
export function firstApp(el: HTMLElement): void {
  const made = el.dataset.firstApp;
  if (!made) return;
  ui.firstPick = made;
  draw.panel();
  draw.stage();
  at<HTMLElement>("#panel h2")?.focus({ preventScroll: true });
}

/** Back to the applications. */
export function firstPickBack(): void {
  ui.firstPick = "";
  draw.panel();
  draw.stage();
  at<HTMLElement>("#panel h2")?.focus({ preventScroll: true });
}

/** The application's made-up part taken: it is brought onto step 1 with the motor, point and
 *  load such a drive has, and the steps are walked from there. */
export function firstUse(): void {
  const made = ui.firstPick;
  if (!made) return;
  ui.firstRun = false;
  ui.yourPart = false;
  ui.firstPick = "";
  picked.id = "";
  app.state.application = made;
  // The application's motor and point are what was asked for, not figures that moved under
  // the user: nothing is said of them moving, and nothing offers to put the old ones back.
  ui.firstApp = made;
  bringExample(made);
}

/** A part of the user's own: for the application chosen, or for one that is not listed. */
export function firstOwn(): void {
  app.state.application = ui.firstPick;
  save(app.state);
  openYourPart();
}

/** The figures typed in the compact table: a range in a box is read as its middle, and the part
 *  is built and brought onto step 1, from which the steps lead on to the results. */
export async function quickAdd(): Promise<void> {
  const { state } = app;
  const notes: Record<string, string> = {};
  for (const [key, text] of Object.entries(state.typed)) {
    const mid = typeof text === "string" ? middleOf(text) : null;
    if (mid) {
      state.typed[key] = mid.text;
      notes[key] = mid.note;
    }
  }
  const before = state.devices.length;
  await addTyped();
  Object.assign(ui.typedNotes, notes);
  if (state.devices.length > before && !ui.typedRefused && !Object.keys(ui.typedWrong).length) {
    ui.firstRun = false;
    ui.yourPart = false;
    ui.pasted = "";
  }
  draw.panel(true);
}
