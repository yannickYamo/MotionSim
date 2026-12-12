// What the user sets going that takes more than a redraw: moving between steps, a mission
// profile brought for the load, and one more value tried. Parts, reports and setup files
// have their own modules beside this one.

import { Refused } from "./api";
import { compute, schedule } from "./engine";
import { deep } from "./engine/deep";
import { fitFor } from "./engine/fit";
import { presetsFor } from "./engine/loads";
import { suggestFor } from "./engine/suggest";
import { readMission } from "./mission";
import { save } from "./state";
import { DESIGN, DEVICE, MOTOR, RESULTS, STEPS, WALK } from "./steps";
import { app, draw, invalidate, pointJudged, res, ui } from "./store";
import { $, reduced } from "./views/html";
import { unitOn } from "./unit/journey";

/** Take a mission profile from a file. What cannot be a mission is refused here, where the
 *  file was given, and what was done to the file on the way in is said under it. */
export async function addMission(file: File): Promise<void> {
  const { state } = app;
  ui.missionFault = null;
  ui.missionNotes = [];
  const read = readMission(await file.text(), file.name);
  if (!read.ok) {
    ui.missionFault = new Refused(read.why, read.fix, "mission");
  } else {
    if (!state.mission) state.loadTouchedBefore = state.loadTouched;
    state.mission = read.mission;
    ui.missionNotes = read.notes;
    state.loadTouched = true;
    invalidate("motion");
  }
  draw.panel(true);
  schedule();
}

/** A part's "added" is said once, on the visit it was added in: not on every return to the step. */
function addedSaid(to: number): void {
  if (app.state.step === DEVICE && to !== DEVICE && ui.reading?.outcome) ui.reading = null;
}

export function goTo(step: number, fromHistory = false): void {
  const { state } = app;
  ui.missionFault = null; // a file refused is said where it was refused, not for ever after
  addedSaid(step);
  if (!fromHistory && step !== state.step) history.pushState({ walk: WALK, step }, "");
  const way = Math.sign(step - state.step); // forward from the right, back from the left
  askAhead(step);
  state.step = Math.max(0, Math.min(STEPS.length - 1, step));
  state.reached = Math.max(state.reached, state.step);
  if (!state.visited.includes(state.step)) state.visited = [...state.visited, state.step].sort();
  save(state);
  const show = () => {
    draw.panel();
    draw.rail();
    draw.stage();
    // On a phone the answer leads the step, over the drawing, and the strip that names the
    // verdict elsewhere is hidden there: arriving at the results brings the answer's own head
    // just under the bar at the top, whatever was scrolled on the step before.
    const phone = matchMedia("(max-width: 900px)").matches;
    const to = state.step === RESULTS && phone ? $("#panel") : $("#panel").querySelector("h2");
    to?.scrollIntoView({ block: "start" });
  };
  // The new step is drawn at once, in the frame of the press, and eases in from the side it
  // comes from: nothing waits for a snapshot of the page.
  show();
  const panel = $("#panel");
  if (way && !reduced() && typeof panel.animate === "function") {
    // A press before the last one has ended starts a new entrance over it, from where it is.
    const entrance = panel.animate(
      [
        { opacity: 0.4, transform: `translateX(${way * 12}px)` },
        { opacity: 1, transform: "none" },
      ],
      { duration: 200, easing: "cubic-bezier(0.2, 0, 0, 1)" }, // --dur-2 on --ease-out,
    );
    entrance.finished?.catch(() => undefined);
  }
  workOut();
}

/** What a step to come will want, asked ahead: the part's suggestion, the loads to pick. */
function askAhead(step: number): void {
  if (unitOn()) return;
  void suggestFor();
  if (step >= DESIGN) void presetsFor();
}

/** The design worked out for the step opened. The unit asks the engine on its answer step only,
 *  from its own panel: no drive is worked out for it. */
function workOut(): void {
  if (unitOn()) return;
  if (pointJudged() && !res.proposal && !res.blocked) void compute();
  else void deep();
  if (app.state.step === MOTOR) fitFor(true);
}
