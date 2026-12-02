// Whose drive a verdict is on. Until the user has set or confirmed the motor and the load,
// what is left of them is assumed (sized to the part, or the example's), and every verdict
// says so: a pass on an invented drive is not a pass on theirs. Opening a step is not consent;
// a figure changed, a kind chosen, a mission brought or "Use this load" pressed is. A figure of
// the supply or the point typed does not make the motor or the load the user's own.

import type { State } from "./state";

/** Whether the motor is the user's own: its kind chosen, or a figure of it typed. */
export const motorSet = (state: State): boolean =>
  state.kindPicked || Object.values(state.motorOwn).some((keys) => keys.length > 0);

/** Whether the kind of motor is held where it is, no longer following the part under test:
 *  the kind chosen (or a figure of it typed), or a figure of the supply or the point typed for
 *  this kind. The last holds the kind without making the motor the user's. */
export const kindHeld = (state: State): boolean =>
  state.kindPicked || Object.keys(state.pointOf[state.kind] ?? {}).length > 0;

/** Whether the load is the user's own: touched, used, or a mission brought. */
export const loadSet = (state: State): boolean => state.loadTouched || !!state.mission;

/** What of the drive is still assumed: all of it, the motor alone, the load alone, or nothing. */
export function assumedPart(state: State): "drive" | "motor" | "load" | null {
  const motor = motorSet(state);
  const load = loadSet(state);
  if (motor && load) return null;
  if (motor) return "load";
  return load ? "motor" : "drive";
}

/** What is still assumed, by the names a design file gives them (`assumed:`): the report and
 *  the command line then say the outcome is on an assumed drive, motor or load, as the page does. */
export function assumedNames(state: State): ("motor" | "load")[] {
  return [...(motorSet(state) ? [] : (["motor"] as const)), ...(loadSet(state) ? [] : (["load"] as const))];
}

/** Whether both the motor and the load are the user's own. */
export const driveSet = (state: State): boolean => assumedPart(state) === null;

/** Part of the drive is assumed: the motor, the load or both are not yet the user's. */
export const driveAssumed = (state: State): boolean => !driveSet(state);
