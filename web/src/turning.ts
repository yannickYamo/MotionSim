// What a load adds as it turns, kept apart from the state it is read from.
import type { State } from "./state";

/** What a load adds as it turns, where it has it: a tumbling wash, a pulse once a turn, a
 *  break-away torque at standstill. */
export function turning(l: State["load"]) {
  return {
    // Left out where it is nought, which is how a load without it says so. A figure below
    // nought is sent as typed: the engine refuses it by name, where leaving it out would
    // change the answer without a word.
    ...(Number(l.tumble_mass) !== 0 && Number(l.tumble_radius) !== 0
      ? { tumble: { mass: l.tumble_mass, radius: l.tumble_radius } }
      : {}),
    ...(Number(l.pulsation_torque) !== 0 ? { pulsation: { torque: l.pulsation_torque, per_turn: 1 } } : {}),
    ...(Number(l.breakaway_torque) !== 0 && Number(l.breakaway_rpm) !== 0
      ? { breakaway: { torque: l.breakaway_torque, rpm: l.breakaway_rpm } }
      : {}),
  };
}
