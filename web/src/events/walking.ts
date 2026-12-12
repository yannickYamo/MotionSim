// Presses that move along the walk to a place inside a step: a segment of the duty's switch,
// and a finding of the power path on the answer to the part it is of.

import { modifying } from "../actions/blockacts";
import { holdOurs } from "../views/blockacts";
import { goTo } from "../actions";
import { LINK_PARTS } from "../link";
import { DESIGN } from "../steps";
import { draw, ui } from "../store";
import { BLOCK_OF } from "../views/doors";
import { board } from "../views/design";
import type { BlockId } from "../views/blocks";

/** One of the duty's three panels opened from its switch: the keyboard goes to its heading,
 *  so a screen reader says where it now is. */
export function dutyPress(el: HTMLElement): void {
  goTo(Number(el.dataset.duty));
  document.querySelector<HTMLElement>("#panel h2")?.focus();
}

/** Where a finding of the path is put right: a part's row in the opened link, the link's
 *  capacitance, or the block the stage is set up in. */
function placeOf(target: string): string {
  if ((LINK_PARTS as readonly string[]).includes(target)) return `[data-link-row="${target}"]`;
  if (target === "capacitance") return '[data-fold="link-capacitance"]';
  const block = (BLOCK_OF as Record<string, string>)[target];
  return block ? `[data-block="${block}"] .block-press` : "h2";
}

/** From a finding on the answer to the part it is of, in its block on the design, with the keyboard there. */
export function toPathPart(el: HTMLElement): void {
  const target = el.dataset.toPathPart ?? "";
  const part = (LINK_PARTS as readonly string[]).includes(target);
  if (part || target === "capacitance") ui.linkOpen = true;
  // The part's figures (its rating, its time) open with it, so the box the finding names shows.
  if (part || target === "capacitance") ui.folds.set(`link-${target}`, true);
  const block = part || target === "capacitance" ? "supply" : (BLOCK_OF as Record<string, BlockId>)[target];
  if (block) board.open = block;
  // The link's parts and the control supplies' rails are set up under the Supply's Modify.
  if (block === "supply") {
    holdOurs("supply");
    modifying.block = "supply";
  }
  goTo(DESIGN);
  const place = document.querySelector<HTMLElement>(`#panel ${placeOf(target)}`);
  place?.focus();
  place?.scrollIntoView({ block: "center" });
}

/** The recommendation shown or put away, with the keyboard kept on its press. */
export function toggleRecommend(): void {
  ui.recommend = !ui.recommend;
  draw.panel(true);
  document.querySelector<HTMLElement>("[data-recommend]")?.focus();
}
