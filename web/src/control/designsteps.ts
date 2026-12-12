// The figures of the design the lab may point at: each is set in its block's Modify, not in the lab.
// The lab names the block, never a step of the page: the design's blocks are what the user sees.

import { openModify } from "../actions/blockacts";
import type { BlockId } from "../views/blocks";

/** The figures of the design itself a lever may name, each in its block's Modify, at its field. */
export const DESIGN_STEPS: Record<string, { words: string; block: BlockId; field: string }> = {
  f_sw: { words: "Set the switching frequency · Power switch", block: "switch", field: "f-conditions-f_khz" },
  front_end: { words: "Change the front end · Front end", block: "front_end", field: "" },
  fe_link: { words: "The two controls, tied or not · Front end", block: "front_end", field: "f-conditions-fe_tie" },
  c_link: { words: "Set the link capacitance · Power budget", block: "budget", field: "f-sink-c_link_uf" },
};

/** Close the lab and open the block's Modify where a figure of the design is set, at its field. */
export function openDesign(param: string): void {
  const at = DESIGN_STEPS[param];
  if (!at) return;
  document.querySelector<HTMLDialogElement>("dialog.control-lab")?.close();
  openModify(at.block);
  window.requestAnimationFrame(() => {
    const el = at.field ? document.getElementById(at.field) : null;
    if (!el) return;
    // A field under a fold: the fold opens for it.
    for (let fold = el.closest("details"); fold; fold = fold.parentElement?.closest("details") ?? null)
      fold.open = true;
    el.focus();
  });
}
