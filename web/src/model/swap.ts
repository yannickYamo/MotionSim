// Another product chosen: the drawing it replaces fades out while the new one draws its lines in
// over it, one morph of about 300 ms instead of a cut (3b, row 21). Under reduced motion the old
// drawing goes at once, as nothing draws in.

import type { Model3 } from "./model3";

/** How long the drawing a new product replaces takes to fade out. */
export const SWAP_MS = 300;

/** Let `old` go from `host`: its drawing fades out (model.css `.is-leaving`), then it is disposed. */
export function swapOut(host: HTMLElement, old: Model3): void {
  const still = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (still) return old.dispose();
  for (const el of host.querySelectorAll(".model-canvas:not(.is-leaving)")) el.classList.add("is-leaving");
  // Counted from the first frame the new drawing is on the page: a product slow to build (a car,
  // on a software GL) would otherwise use up the fade before anything was seen.
  requestAnimationFrame(() => setTimeout(() => old.dispose(), SWAP_MS));
}
