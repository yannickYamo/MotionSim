// Modify's one header over a block's full panel: which block, that the changes apply to the design,
// and the design's blocks a press away. Done (the one way out; Back to ours on the row undoes) stands
// at the panel's foot, where every step's way on stands (rail.ts nextButton).
// It is one opaque bar held under the top bar, and Modify opens with the panel at its top.

import { escape } from "../format";
import { icon } from "../icons";
import { modifying } from "../actions/blockacts";
import { BLOCK_NAMES } from "./blocks";
import type { BlockId } from "./blocks";
import { blocksNow } from "./design";

/** The header, where a block is being modified; nothing otherwise. */
export function modifyHead(): string {
  const id = modifying.block;
  if (!id) return "";
  // Every block of the design, the control included (its Modify is the lab).
  const rail = blocksNow()
    .map(
      (b: BlockId) =>
        `<button type="button" data-modify-to="${b}"${b === id ? ' aria-current="true"' : ""}>` +
        `${escape(BLOCK_NAMES[b])}</button>`,
    )
    .join("");
  return (
    `<div class="modify-head" role="region" tabindex="-1" ` +
    `aria-label="Modifying the ${escape(BLOCK_NAMES[id].toLowerCase())}">` +
    `<div class="modify-top"><p><b>${escape(BLOCK_NAMES[id])}</b> ` +
    `<span class="quiet small">· your changes apply to the design</span></p></div>` +
    `<nav class="modify-rail" aria-label="The design's blocks">${rail}</nav></div>`
  );
}

/** Modify's way out, in the panel's action row: the one orange press, where Next stands on a step. */
export const modifyDone = (): string =>
  `<div class="actions modify-actions"><span></span>` +
  `<button type="button" class="primary" data-modify-done>${icon("check")}Done</button></div>`;

/** The top bar's height on a phone (style.css, `.top` under 900 px): the header is held under it. */
const TOP_BAR = 52;

/** Modify opens at its head, whatever the door list was scrolled to: the panel at its top on a
 *  desk, the page brought to the panel just under the top bar on a phone; the block being
 *  modified in sight on the rail. */
export function toModifyTop(): void {
  const panel = document.querySelector<HTMLElement>("#panel");
  if (!panel) return;
  panel.scrollTop = 0;
  if (matchMedia("(max-width: 900px)").matches) {
    const top = window.scrollY + panel.getBoundingClientRect().top - TOP_BAR;
    window.scrollTo({ top: Math.max(0, top), behavior: "instant" });
  }
  panel
    .querySelector<HTMLElement>('.modify-rail [aria-current="true"]')
    ?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
}
