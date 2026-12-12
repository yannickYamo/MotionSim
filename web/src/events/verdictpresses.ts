// The presses of the verdict at the head of the results and of its comparison: the load taken
// as the user's own, the line under the verdict opening its finding, and the comparison's rows
// of one device opened or shut.

import { deep } from "../engine/deep";
import { save } from "../state";
import { app, draw, ui } from "../store";
import { moreRows } from "../views/comparison";
import { at, reduced, say } from "../views/html";
import { openTo, pressLevel } from "../views/answerlevel";

/** The rows of one device and of the stage around it, opened or shut in the table. */
export function toggleMoreRows(): void {
  moreRows.open = !moreRows.open;
  draw.panel(true);
  at<HTMLElement>("[data-more-rows]")?.focus({ preventScroll: true });
}

/** The load of step 4 taken as the user's own: the verdict is then on their duty, not on an
 *  assumed one. Nothing of the figures moves. */
export function useThisLoad(): void {
  app.state.loadTouched = true;
  save(app.state);
  say("This load is set as your duty.");
  draw.panel(true);
  draw.stage();
  at<HTMLElement>("#panel h2")?.focus({ preventScroll: true });
}

/** From the line under the verdict to its finding on the Verdict tab, opened, with the
 *  keyboard on it. */
export function openFinding(fold: string): void {
  const { state } = app;
  ui.folds.set(fold, true);
  openTo(1);
  if (state.tab !== "proposal") {
    state.tab = "proposal";
    save(state);
  }
  draw.panel(true);
  const row = at<HTMLDetailsElement>(`details[data-fold="${CSS.escape(fold)}"]`);
  if (row) row.open = true;
  // A finding said whole in a line of its own (the motion's) takes the keyboard itself.
  const to = row?.querySelector<HTMLElement>("summary") ?? at<HTMLElement>(`[data-finding="${CSS.escape(fold)}"]`);
  to?.scrollIntoView({ block: "nearest" });
  to?.focus({ preventScroll: true });
}

/** The lab plan, from its line on the verdict: the Limits tab opened at the plan itself. */
export function openLabPlan(): void {
  const { state } = app;
  state.tab = "limits";
  save(state);
  draw.panel(true);
  const head = at<HTMLElement>("#limits-lab");
  if (head) {
    head.tabIndex = -1;
    head.focus({ preventScroll: true });
    head.scrollIntoView({ block: "start" });
  }
  void deep();
}

/** A press of the answer's levels: the next level opened, or the one it opened shut. Shut to
 *  the verdict, the tabs go back to the verdict's. What opens comes in once, plainly. */
export function openLevel(el: HTMLElement): void {
  const asked = Number(el.dataset.answerLevel) === 2 ? 2 : 1;
  const level = pressLevel(asked);
  ui.answerLevel = level;
  if (level < 2 && app.state.tab !== "proposal") {
    app.state.tab = "proposal";
    save(app.state);
  }
  draw.panel(true);
  const opened = at<HTMLElement>(`[data-level-body="${asked}"]:not([hidden])`);
  if (opened && !reduced()) opened.classList.add("is-opening");
  at<HTMLElement>(`[data-answer-level="${asked}"]`)?.focus({ preventScroll: true });
  if (level === 2) void deep();
}

/** To a place of the journey's end (the bench, the Design Pack): brought into view, the
 *  keyboard on it. */
export function toPlace(el: HTMLElement): void {
  const place = at<HTMLElement>(`#${CSS.escape(el.dataset.toPlace ?? "")}`);
  if (!place) return;
  place.scrollIntoView({ block: "start", behavior: reduced() ? "auto" : "smooth" });
  place.focus({ preventScroll: true });
}
