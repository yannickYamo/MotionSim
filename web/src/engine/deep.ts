// The slower results: the motion, the map, what to build and what the device can drive,
// worked out only for the tab that is open, and for each thing compared.

import { api, NotWorkedOut, Refused } from "../api";
import { requestOf, series } from "../compare";
import type { Series } from "../compare";
import { startWaiting } from "../elapsed";
import { got, Lines } from "../requests";
import type { Got } from "../requests";
import { motionRequest, request } from "../state";
import { RESULTS } from "../steps";
import { shown } from "../shown";
import { app, designNow, draw, focused, invalidate, res, ui } from "../store";
import { refusalOf } from "../wording";
import { equipment } from "../bench/set";
import { searchSettled } from "./searching";

/** The answers asked for again by a later pass while an earlier asking was still out. */
const askedAgain = new Set<string>();

/** Counts the states put in place whole (Reset, Open setup): an answer asked for under an
 *  earlier count is for a state that is no longer on the page, whatever its inputs. */
let generation = 0;

/** What is out now, side by side. The answers still out for a design that is gone are let
 *  go together, so that the engine stops working them out and the answer for the design
 *  that is here is not kept waiting. */
const out = new Lines();
const letGo = (): void => out.letGo();

/** A whole new state is put in place: no answer asked for under the one before is kept, and
 *  none of it is owed. */
export function newState(): void {
  generation++;
  askedAgain.clear();
  letGo();
}

/** One pass of the slower results: it is for the inputs and the device it began with. Once
 *  either has moved on it asks for nothing more: what it would ask with (the device, the
 *  request) is no longer what is wanted. */
function passOf() {
  const begun = { inputs: designNow(), focus: app.state.focus, at: generation };
  const still = (key: string) =>
    begun.at === generation &&
    designNow() === begun.inputs &&
    ((app.state.compare === "devices" && key.includes(":")) || app.state.focus === begun.focus);
  return async <T>(
    key: string,
    call: (stop: AbortSignal) => Promise<T>,
    store: (v: T | Refused) => void,
  ): Promise<void> => {
    // Only the results are redrawn by a slow answer: if the user has moved to another
    // step meanwhile, that step is theirs and is left as it is.
    if (app.state.step !== RESULTS || !still(key)) return;
    if (res.loading.has(key)) {
      askedAgain.add(key);
      return;
    }
    res.loading.add(key);
    res.started.set(key, startWaiting());
    draw.busy(true);
    draw.panel(true);
    // In a comparison of devices each answer is one device's own; anywhere else it is
    // the answer for the device on the drawing.
    let answer: Got<T | Refused>;
    try {
      answer = await out.ask(call);
    } catch (e) {
      answer = refusalOf(e, (message) => new NotWorkedOut(message));
    }
    // Asked for a state no longer on the page: nothing of it is the page's any more.
    if (begun.at !== generation) return;
    if (got(answer) && still(key)) store(answer);
    res.loading.delete(key);
    res.started.delete(key);
    if (!res.loading.size) draw.busy(false);
    // The readouts and the verdict above the drawing read the motion too: they are redrawn
    // with the panel, or they keep what they said before it came.
    if (app.state.step === RESULTS) {
      draw.panel(true);
      draw.stage();
    }
    // An answer that came back for inputs since changed is not shown, and one asked for
    // again while this was out is owed. The pass is made once more after every answer: it
    // works out only what is still missing, and so cannot leave something out for good.
    askedAgain.delete(key);
    void deep();
  };
}

type Run = ReturnType<typeof passOf>;

/** The top of the map: the user's own, or twice the design point. */
function mapRange(n: number) {
  const { state } = app;
  const c = state.conditions;
  return {
    rpm_max: Number(state.map.rpm_max) || c.rpm * 2,
    torque_max: Number(state.map.torque_max) || c.torque * 2,
    n,
  };
}

/** The motion of one thing compared: its own load, or the page's with what differs laid over. */
function motionOf(x: Series) {
  const { state } = app;
  // A heatsink temperature being tried is also where that column's heatsink starts from.
  const tried = x.over?.conditions?.t_sink;
  const as = tried != null ? { ...state, conditions: { ...state.conditions, t_sink: Number(tried) } } : state;
  if (!x.item) return motionRequest(as);
  return motionRequest({
    ...state,
    load: x.item.load,
    segments: x.item.segments,
    phases: x.item.phases ?? null,
    mission: x.item.mission ?? null,
  });
}

/** Each thing compared through its motion. Returns false when the user has left the results. */
async function comparedCycles(run: Run, list: Series[], shownId: string): Promise<boolean> {
  const { state } = app;
  for (const x of list) {
    if (state.step !== RESULTS) return false;
    if (res.cycles.has(x.key) || !x.candidate) continue;
    const ask = (stop: AbortSignal) => api.cycle({ ...requestOf(x), device: x.candidate!.id, ...motionOf(x) }, stop);
    await run(`cycle:${x.key}`, ask, (v) => {
      res.cycles.set(x.key, v);
    });
    if (state.compare === "loads") draw.stage();
  }
  // The device on the drawing as it is now: it may have changed while the motions were asked for,
  // and the motion of the one it was must not be shown under the one it is.
  const onDrawing = focused()?.id ?? shownId;
  const mine = res.cycles.get(state.compare === "devices" ? onDrawing : state.compare === "sweep" ? "" : "now");
  if (mine && res.cycle !== mine) {
    res.cycle = mine;
    // The readouts say the motion's hottest junction beside the design point's: they are
    // drawn again with it, as a reload would draw them.
    draw.stage();
    if (state.step === RESULTS) draw.panel(true);
  }
  return true;
}

/** What the part can drive, then the bench tests the verdict asks for, the motion's checks
 *  counted where it was followed. */
async function labResults(run: Run, req: ReturnType<typeof request> & { device: string }): Promise<void> {
  if (res.capable === null) {
    await run(
      "capability",
      (stop) => api.capability(req, stop),
      (v) => (res.capable = v),
    );
  }
  // Asked once the motion is in, so that its checks are counted: a plan asked while the motion
  // was on its way would stand without them.
  if (res.lab !== null || res.cycle === null) return;
  const moved = !(res.cycle instanceof Refused) ? { checks: res.cycle.checks } : undefined;
  await run(
    "labplan",
    (stop) => api.labPlan({ ...req, motion: moved }, stop),
    (v) => (res.lab = v),
  );
}

/** The bench day twinned on the user's bench: asked only with the Limits tab open or the bench's
 *  place on the answer in view, where it is shown, for it runs the control lab through every test. */
async function benchResults(run: Run, req: ReturnType<typeof request> & { device: string }): Promise<void> {
  if ((app.state.tab !== "limits" && !ui.benchWanted) || res.bench !== null) return;
  const body = { ...req, load: motionRequest(app.state).load, equipment: equipment() };
  // After the search for the load it carries: on the one engine the two would each take both's time.
  await run(
    "benchplan",
    (stop) =>
      searchSettled(stop).then(() => {
        res.started.set("benchplan", Date.now()); // its time is its own, not the wait's
        if (app.state.step === RESULTS) draw.panel(true);
        return api.benchPlan(body, stop);
      }),
    (v) => (res.bench = v),
  );
}

/** The results of the open tab for the device on the drawing alone. */
async function tabResults(
  run: Run,
  req: ReturnType<typeof request> & { device: string },
  ownMap = true,
): Promise<void> {
  const { state } = app;
  const cycle = (stop: AbortSignal) => api.cycle({ ...req, ...motionRequest(state) }, stop);
  // The motion is followed whatever tab is open: the verdict on the device rests on it too.
  if (res.cycle === null) await run("cycle", cycle, (v) => (res.cycle = v));
  if (ownMap && state.tab === "losses" && shown.map && res.grid === null) {
    await run(
      "map",
      (stop) => api.map({ ...req, ...mapRange(8) }, stop),
      (v) => (res.grid = v),
    );
  }
  // What to build and what the part can drive are asked for as soon as the verdict's motion
  // is in, whatever tab is open, so the Limits tab is ready when it is pressed.
  const limits = state.tab === "limits" || (res.cycle !== null && !res.loading.size);
  if (limits && res.advised === null) {
    const air = state.sink.t_ambient;
    const t_ambient = air === "" || Number.isNaN(Number(air)) ? 40 : Number(air);
    const ask = (stop: AbortSignal) => api.recommend({ ...req, t_ambient }, stop).then((x) => x.items);
    await run("recommend", ask, (v) => (res.advised = v));
  }
  if (limits) await labResults(run, req);
  if (limits) await benchResults(run, req);
}

/** The map of each device compared is shown: under the losses, once the map is asked for. */
const mapsCompared = (): boolean => app.state.compare === "devices" && app.state.tab === "losses" && shown.map;

/** Whether the slower results can be asked for: on the results, nothing refused, and the
 *  front end not being asked for these inputs. Its answer may move the link's voltage, and a
 *  motion followed before it is in would be followed again. */
const ready = (): boolean => app.state.step === RESULTS && !res.blocked && !res.frontEnd?.asking;

/** The slower results, worked out only for the tab that is open. */
export async function deep(): Promise<void> {
  const { state } = app;
  const c = focused();
  if (!c?.result || !ready()) return;
  const req = { ...request(state), device: c.id };
  // Whatever was worked out for other inputs is not an answer for these.
  // What is compared beside the design is not one of its inputs: changing only that keeps
  // the design's own results, its map among them, and works out only what is compared.
  if (designNow() !== res.resultsOf) {
    letGo();
    invalidate("deep");
    res.resultsOf = designNow();
  }
  const run = passOf();
  // What is compared: each one's motion, and for devices each one's map.
  const list = series();
  const wide = list.length > 1;
  if (wide && !(await comparedVariants(run, list, c.id))) return;
  if (wide && (state.compare === "loads" || state.tab === "motion")) {
    if (!(await comparedCycles(run, list, c.id))) return;
  }
  // The maps of what is compared stand beside the design's own results, not in their place:
  // its motion is still asked for, or its verdict would wait for ever.
  const maps = wide && mapsCompared();
  await tabResults(run, req, !maps);
  if (maps) await comparedMaps(run, list);
}

/** The design point of each thing compared that changes an input. Returns false when the user
 *  has left the results. */
async function comparedVariants(run: Run, list: Series[], device: string): Promise<boolean> {
  for (const x of list) {
    if (!x.over || res.variants.has(x.key)) continue;
    if (app.state.step !== RESULTS) return false;
    const ask = (stop: AbortSignal) =>
      api.proposal({ ...requestOf(x), devices: [device] }, stop).then((p) => p.candidates[0]);
    await run(`variant:${x.key}`, ask, (v) => {
      res.variants.set(x.key, v);
    });
    draw.stage();
  }
  return true;
}

/** The map of each device compared, until the user leaves the results. */
async function comparedMaps(run: Run, list: Series[]): Promise<void> {
  const { state } = app;
  for (const x of list) {
    if (state.step !== RESULTS) return;
    if (res.grids.has(x.key)) continue;
    const ask = (stop: AbortSignal) => api.map({ ...request(state), device: x.key, ...mapRange(6) }, stop);
    await run(`map:${x.key}`, ask, (v) => {
      res.grids.set(x.key, v);
    });
  }
}
