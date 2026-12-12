// What suits the device under test: the motor and the point start there, where the user has
// not typed their own.

import type { Suggest } from "../api";
import { leaveMains, settle } from "../follow";
import { latest } from "../guard";
import { presetsFor } from "./loads";
import { releaseHeld } from "../actions/frontend";
import { save, usualLoad } from "../state";
import { suggestion } from "../requirementsent";
import { MOTOR, DESIGN, SUPPLY } from "../steps";
import { app, draw, res, ui, underTest } from "../store";

/** Put what the user has not typed where the device under test starts it. Says what moved,
 *  once the user has seen the figures that moved. Returns whether anything did. */
function startFrom(id: string, suggest: Suggest): boolean {
  const { state, setup } = app;
  // A part put under test while the drive is on the mains, which it cannot stand: off the mains first.
  const left = leaveMains(state, suggest);
  const changes = [...(left ? [left] : []), ...settle(state, setup, suggest)];
  usualLoad.swings = suggest?.application?.swings === true;
  const start = suggest?.application?.start;
  // Sealed in its shell, a compressor's motor has no sensor: the made-up part's application
  // brings how such products start, until the user picks a load of their own.
  if (start && !state.loadPicked && ["pmsm", "bldc", "synrm"].includes(state.kind)) state.start.method = start;
  if (!changes.length) return false;
  const device = setup.devices.find((d) => d.id === id)?.name ?? "the device under test";
  // An application opened from the first screen asked for these figures: nothing moved under the user.
  // The load as it stood goes with the note: the usual one for the new part replaces it after this.
  const load = structuredClone({
    kind: state.loadKind,
    figures: state.load,
    segments: state.segments,
    phases: state.phases,
    inertiaOwn: state.inertiaOwn,
  });
  ui.followed = state.reached >= MOTOR && ui.firstApp !== id ? { device, changes, load } : null;
  ui.firstApp = "";
  res.fit = null;
  ui.notes.clear();
  save(state);
  return true;
}

/**
 * Ask what suits the device under test, and start the motor and the point there: the
 * recommended kind of motor, its example wound for the supply the device suits, and that
 * supply, each only where the user has not typed their own. An answer for a device that is
 * no longer the one under test is dropped. Returns whether any figure moved.
 */
/** The part whose suggestion is being asked: until it lands, the drive's supply and point are still
 *  the last part's, and nothing is asked of the engine on them for this part. */
let settling = "";
export const settlingFor = (): string => settling;

export async function suggestFor(): Promise<boolean> {
  const moved = await settleFor();
  // What waited for the part's own supply and point (the front end, and the drive behind it) goes on.
  releaseHeld();
  return moved;
}

/** Nothing is known of what suits the part: the figures stay as they are, and what waited on them goes on. */
function unknown(id: string): void {
  if (settling === id) settling = "";
  if (ui.firstApp !== id) return;
  ui.firstApp = "";
  if (app.state.step === DESIGN) draw.panel(true);
}

async function settleFor(): Promise<boolean> {
  const { state } = app;
  const id = underTest();
  const current = latest("suggest");
  if (!id) {
    res.suggestion = null;
    return false;
  }
  if (res.suggestion?.id === id) return false;
  let data: Suggest;
  try {
    settling = id;
    data = await suggestion(id, state);
  } catch {
    unknown(id);
    return false;
  }
  if (settling === id) settling = "";
  if (!current() || underTest() !== id) return false; // the choice moved on while this was asked
  if (res.suggestion?.id === id) return false; // another asking of the same has already been taken
  res.suggestion = { id, data };
  const moved = startFrom(id, data);
  // Loads that were sized before this was known are sized again, for the application it names.
  if (state.step >= DESIGN) void presetsFor();
  if (state.step === MOTOR || state.step === SUPPLY || state.step === DESIGN) draw.panel(true);
  draw.stage();
  return moved;
}
