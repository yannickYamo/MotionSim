// Where a tab opens when the browser kept nothing of its own and the server's session holds a design.
// The step a person stands on is the tab's own and is never shared (session/sync.ts VIEW), so a
// browser that kept nothing would open on the application with the session's design behind it. A
// design that holds a part has been taken past its requirements: the tab opens on the design, the
// step that design was reached at, with the answer one press on.

import { APPLICATION, DESIGN, REQUIREMENTS } from "./steps";
import type { State } from "./state";

/** The view a tab that kept nothing takes up for the design the session gave it; null where it
 *  stays where it is (it kept a step of its own, or the session holds no part). */
export function arrivalFor(
  keptNothing: boolean,
  state: Pick<State, "devices" | "step" | "reached" | "visited">,
): Pick<State, "step" | "reached" | "visited"> | null {
  if (!keptNothing || !state.devices.length || state.step >= DESIGN) return null;
  const visited = [...new Set([...state.visited, APPLICATION, REQUIREMENTS, DESIGN])].sort((a, b) => a - b);
  return { step: DESIGN, reached: Math.max(state.reached, DESIGN), visited };
}
