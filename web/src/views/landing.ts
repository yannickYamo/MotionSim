// The answer's landing happens once a visit: the figures come up when they first take the
// skeleton's place, the headline when the verdict is first said. The page is drawn again
// while that goes on (the next answer lands a moment later), so a part drawn again inside its
// landing carries on from where it was, and one drawn after it never comes in again. The first
// screen's applications rise in by the same rule: once a visit, never again on a return to them.

type Part = "verdict" | "figures" | "tiles";

/** ms: every part of the landing is over by then (the longest motion a tool makes). */
const LASTS = 450;

const began = new Map<Part, number>();

/** A new visit, for the tests: the next answer lands again. */
export const newVisit = (): void => began.clear();

/** The class a part of the answer carries while it lands, with how far in it is said to the
 *  style sheet (`--landed-…`), which starts each motion that much earlier. */
export function landing(part: Part): string {
  const now = Date.now();
  const since = began.get(part) ?? now;
  began.set(part, since);
  if (now - since >= LASTS) return "";
  if (typeof document !== "undefined")
    document.documentElement.style.setProperty(`--landed-${part}`, `${now - since}ms`);
  return " enters";
}
