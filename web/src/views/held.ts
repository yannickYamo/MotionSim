// A region that fills later holds its place. One marked `data-holds` keeps, while it is busy
// (aria-busy), the height it had when it was last drawn full on the same view: what stands
// under it does not move up as its content goes and down again as it comes back. Every view
// that waits for an answer marks its region; none sets a height of its own.

/** The height each region had when last drawn full, by view and id. */
const full = new Map<string, number>();

/** After a redraw of a view: each busy region is given the height it last had full, and each
 *  full one is its own height again, which is kept for the next wait. */
export function hold(within: Element, view: string): void {
  within.querySelectorAll<HTMLElement>("[data-holds][id]").forEach((el) => {
    const key = `${view}#${el.id}`;
    if (el.getAttribute("aria-busy") === "true") {
      const was = full.get(key);
      if (was) el.style.minHeight = `${was}px`;
      // Said on the region, for a style that hides it when empty to leave it standing.
      el.toggleAttribute("data-held", !!was);
      return;
    }
    el.style.removeProperty("min-height");
    el.removeAttribute("data-held");
    // One not shown on this step has no height to keep.
    if (el.offsetHeight) full.set(key, el.offsetHeight);
  });
}

/** What a press deep in the page changed keeps its place on the screen through a redraw, where
 *  any of it was in view: what scrolls it is scrolled by as much as it would have moved, the
 *  panel where it scrolls by itself (a desk), the page for the rest (a phone). */
export function keepInView(within: Element, selector: string): () => void {
  const box = within.querySelector(selector)?.getBoundingClientRect();
  const was = box?.top ?? 0;
  const seen = !!box && box.top <= window.innerHeight && box.bottom >= 0;
  return () => {
    const now = within.querySelector(selector)?.getBoundingClientRect().top;
    if (!seen || now === undefined || Math.abs(now - was) < 1) return;
    const from = within.scrollTop;
    if (within.scrollHeight > within.clientHeight) within.scrollTop = from + now - was;
    const rest = now - was - (within.scrollTop - from);
    if (Math.abs(rest) >= 1) window.scrollBy(0, rest);
  };
}

/** The keyboard across a redraw: a step opened afresh puts it on the heading; a kept redraw that took the
 *  focused control away hands it to the heading as well, never to the page. Call before; run after. */
function keepKeyboard(within: Element, keep: boolean): () => void {
  const held = document.activeElement;
  const inside = !!held && within.contains(held);
  return () => {
    if (!keep || (inside && !held.isConnected)) within.querySelector<HTMLElement>("h2")?.focus({ preventScroll: true });
  };
}

/** A redraw keeps both: the place on the screen of what a press changed, and the keyboard. */
export function keepPlace(within: Element, selector: string, keep: boolean): () => void {
  const view = keepInView(within, selector);
  const keys = keepKeyboard(within, keep);
  return () => {
    view();
    keys();
  };
}
