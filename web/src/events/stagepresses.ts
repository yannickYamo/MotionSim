// The presses of the stages' parts: a stage's chip (or its block on the line, or a finding's
// press on the answer) opens it on the Parts step; a part used; one's own part tried.

import { goTo } from "../actions";
import { DEVICE } from "../steps";
import { app, draw, ui } from "../store";
import { retryRankings, useStagePart } from "../stageparts";
import { at } from "../views/html";

/** A stage opened on the Parts step: from its chip the keyboard stays on the chip; from
 *  elsewhere the step opens on it, its heading taking the keyboard. */
export function toPartsStage(el: HTMLElement): void {
  const stage = el.dataset.partsStage ?? "";
  const fromChip = !!el.closest(".stage-chips");
  if (ui.partsStage !== stage) ui.stageOwnFor = "";
  ui.partsStage = stage;
  if (app.state.step !== DEVICE) return goTo(DEVICE);
  draw.panel(true);
  at<HTMLElement>(fromChip ? `.stage-chips [data-parts-stage="${CSS.escape(stage)}"]` : "#panel h2")?.focus();
}

/** "Use this part": the stage's part is the one pressed; the keyboard goes to it, now in use. */
export function usePart(el: HTMLElement): void {
  const id = el.dataset.usePart ?? "";
  const list = el.dataset.forStage ?? "";
  if (!id || !list) return;
  useStagePart(list, id);
  at<HTMLElement>(`[data-stage-parts="${CSS.escape(list)}"] [data-stage-part="${CSS.escape(id)}"]`)?.focus();
}

/** "Use the inverter's part": the front end runs on the inverter's part again. Its chip stays
 *  while its circuit switches; else, the inverter alone left with no chips, the keyboard goes to
 *  the panel's heading. */
export function useInverterPart(): void {
  useStagePart("front_end", "");
  const chip = at<HTMLElement>('.stage-chips [data-parts-stage="front_end"]');
  (chip ?? at<HTMLElement>("#panel h2"))?.focus();
}

/** "Try your own part": the ways to bring one open under the stage, or fold away. */
export function tryOwnPart(el: HTMLElement): void {
  const list = el.dataset.stageOwn ?? "";
  ui.stageOwnFor = ui.stageOwnFor === list ? "" : list;
  draw.panel(true);
  at<HTMLElement>(`[data-stage-own="${CSS.escape(list)}"]`)?.focus();
}

export const retryStageParts = (): void => retryRankings();
