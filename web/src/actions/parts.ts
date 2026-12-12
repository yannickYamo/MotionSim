// Bringing a part: from a file dropped or chosen, typed in from its datasheet, or laid open
// to be checked against it.

import { api, Refused } from "../api";
import type { ReadOutcome } from "../api";
import { startWaiting } from "../elapsed";
import { schedule } from "../engine";
import { suggestFor } from "../engine/suggest";
import { latest, once } from "../guard";
import { typedFigures } from "../parse";
import { DEVICE, MOST, RESULTS } from "../steps";
import { fieldsOf, kindOf, sentFigures } from "../typedkind";
import { app, draw, invalidate, ownDevices, res, ui } from "../store";
import { reduced } from "../views/html";
import { wrongWords } from "../views/typed";
import { refusalOf } from "../wording";
import { partsMoved } from "./reports";
import { importFor, joinStage } from "../stageparts";

/** Lay a device's model open beside its datasheet reading, or fold it away again. An answer
 *  for a model that has been folded away, or given way to another, is dropped. */
export async function openReview(id: string): Promise<void> {
  const current = latest("review");
  if (ui.review?.id === id) {
    ui.review = null;
    draw.panel(true);
    return;
  }
  ui.review = { id };
  draw.panel(true);
  let review: NonNullable<typeof ui.review>;
  try {
    review = { id, data: await once(`reading:${id}`, () => api.reading(id)) };
  } catch (e) {
    review = { id, failed: `The model could not be opened: ${(e as Error).message}` };
  }
  if (!current()) return;
  ui.review = review;
  draw.panel(true);
  document.querySelector("#review")?.scrollIntoView({ block: "nearest", behavior: reduced() ? "auto" : "smooth" });
}

/** Put a part just brought among the parts under test, in place of a made-up one. */
function takeIn(id: string, replaceMadeUp: boolean): void {
  const { state, setup } = app;
  const made = replaceMadeUp ? new Set(setup.devices.filter((d) => d.example).map((d) => d.id)) : new Set<string>();
  state.devices = [...new Set([...state.devices.filter((d) => !made.has(d)), id])].slice(-MOST);
  state.added = [...new Set([...state.added.filter((d) => !made.has(d)), id])];
}

/** Take the keyboard to the first box of the typed part that is wrong, in the form's order. */
function toFirstWrong(): void {
  const to =
    document.querySelector<HTMLElement>("details.typed .field.is-wrong input, details.typed .field.is-wrong select") ??
    document.querySelector<HTMLElement>("table.quick tr.is-wrong input") ??
    document.querySelector<HTMLElement>("details.typed .refusal");
  if (!to) return;
  // A wrong box among the optional figures is inside a fold: it is opened to be seen.
  const fold = to.closest("details:not(.typed)");
  if (fold instanceof HTMLDetailsElement) fold.open = true;
  to.scrollIntoView({ block: "center" });
  to.focus();
}

/** The part a typed one was, before it was typed again under another name: off the list. */
function leave(id: string): void {
  const { state } = app;
  state.added = state.added.filter((d) => d !== id);
  state.devices = state.devices.filter((d) => d !== id);
  state.typedOf = Object.fromEntries(Object.entries(state.typedOf).filter(([k]) => k !== id));
  api.forget(id);
}

/** A typed part put on the page: in the place of the part it was typed again from, or beside
 *  the parts there. */
function place(id: string, from: string | null): void {
  const { state } = app;
  if (from && state.devices.includes(from)) {
    // Given again with a figure the tool took, the part takes the place of the one before it,
    // where it stood: the design stays the design, the drawing stays on it, and a column
    // keeps its place, with nothing else in the table moved or dropped.
    state.devices = [...new Set(state.devices.map((d) => (d === from ? id : d)))];
    state.added = [...new Set([...state.added, id])];
    if (state.lead === from) state.lead = id;
    if (state.focus === from) state.focus = id;
  } else {
    // Typed in on the results, to compare, it stands beside the parts there, made-up or not.
    takeIn(id, !(state.step === RESULTS || state.reached > DEVICE));
  }
  if (from && from !== id) leave(from);
  // Under the name it had, every answer worked out for it was for the figures before.
  if (from === id) invalidate("all");
}

/** Add the part typed in from its datasheet figures. What the page can check itself is
 *  checked at once, every box together, before the engine is asked: in the browser the
 *  engine may still be starting, and that is said while it is waited for. */
export async function addTyped(): Promise<void> {
  const { state } = app;
  ui.typedRefused = null;
  ui.typedOpen = true;
  const kind = kindOf(state.typed, app.setup.typed);
  // A GaN transistor has no reverse recovery: its charge may be nought, or left empty.
  const nought = new Set(kind === "gan" ? ["q_rr"] : []);
  const checked = typedFigures(state.typed, fieldsOf(kind, app.setup.typed), nought);
  ui.typedWrong = checked.wrong;
  ui.typedNotes = checked.notes;
  if (Object.keys(checked.wrong).length) {
    draw.panel(true);
    toFirstWrong();
    return;
  }
  ui.typedBusy = true;
  draw.panel(true);
  try {
    const figures = sentFigures(kind, checked.figures, app.setup.typed);
    // Typed again with a figure the tool took, it is the same part, and keeps its name.
    const from = ui.typedFrom;
    // Typed in under a stage's "Try your own part", it is that stage's: it joins its ranking.
    const forStage = importFor();
    const answer = await api.addTyped(figures, forStage ? null : from);
    const read = { values: 0, curves: 0, flagged: [] };
    ui.reading = { name: answer.name, outcome: { device: answer.device, read }, file: answer.text };
    partsMoved();
    app.setup = await api.setup();
    const id = answer.device.id;
    // Its figures as typed are kept with it, for a figure the tool took to be given later.
    state.typedOf = { ...state.typedOf, [id]: { ...state.typed, kind } };
    if (forStage) joinStage(forStage, id);
    else place(id, from);
    ui.typedFrom = null;
    state.typed = {};
    ui.typedNotes = {};
    ui.typedOpen = false;
    if (!forStage) {
      void suggestFor();
      schedule();
    }
  } catch (e) {
    const refused = refusalOf(e, (message) => new Refused(message, "check the figures and try again", ""));
    ui.typedRefused = refused;
    // A figure the engine refused is said at its box, as one the page refused itself is: on the
    // first-run table too, which reads the page's own list alone.
    const words = refused.field && fieldsOf(kind, app.setup.typed).some((f) => f.key === refused.field);
    if (words) ui.typedWrong = { ...ui.typedWrong, [refused.field]: wrongWords(refused.field) ?? refused.reason };
  }
  ui.typedBusy = false;
  draw.panel(true);
  draw.rail();
  draw.stage();
  if (ui.typedRefused) return toFirstWrong();
  const done = document.querySelector<HTMLElement>(".read-result");
  done?.scrollIntoView({ block: "center" });
  done?.focus();
}

/** A file that is none of the three kinds a part is brought as: said as what it is, with
 *  where it belongs when it belongs somewhere else on the page. */
function notAPart(name: string): Refused {
  // A datasheet is offered only where this page can read one.
  const reads = api.mode() !== "browser" && app.setup.can_read;
  const kinds = reads ? "a .yaml, .json or .pdf file" : "a .yaml or .json file";
  if (/\.(csv|tsv|txt)$/i.test(name)) {
    const fix = `a mission profile is brought with the load; a part is ${kinds}`;
    return new Refused("that looks like a table of figures, not a part", fix, "");
  }
  const fix = reads
    ? "bring a device file (.yaml), your measurements (.json) or the datasheet (.pdf)"
    : "bring a device file (.yaml) or your measurements (.json)";
  return new Refused("that file is not one this page can take a part from", fix, "");
}

/** Hand the file to whatever reads its kind: measurements, a device file, or a datasheet. */
async function readPart(file: File): Promise<ReadOutcome> {
  const { state, setup } = app;
  const none = { values: 0, curves: 0, flagged: [] };
  if (/\.json$/i.test(file.name)) {
    // Measurements belong to the device on the drawing where the user chose one, else to the first ticked.
    const picked = [state.focusPicked ? state.focus : null, ...state.devices];
    const target = picked.find((id) => id && !id.endsWith("-measured")) ?? ownDevices()[0]?.id;
    if (!target) {
      const fix = "add the device's datasheet or device file first, then drop the measurements";
      throw new Refused("measurements need the device they were taken on", fix, "");
    }
    return { ...(await api.addMeasurement(target, file)), read: none };
  }
  if (/\.ya?ml$/i.test(file.name)) return { ...(await api.addDevice(file)), read: none };
  if (!/\.pdf$/i.test(file.name)) throw notAPart(file.name);
  if (api.mode() === "browser") {
    const fix = "see below for how to turn it into a device file on your own machine";
    throw new Refused("a datasheet PDF cannot be read on this page", fix, "");
  }
  if (!setup.can_read) {
    const fix = "see below for the key to set before starting motionsim again";
    throw new Refused("reading a datasheet PDF needs a language model's key, and none is set", fix, "");
  }
  return api.read(file);
}

/** A part brought on the first visit's own screen leaves it for step 1, where the part is said
 *  and the steps lead on from it. */
function leaveFirstVisit(): void {
  if (!ui.yourPart || !ui.reading?.outcome) return;
  ui.firstRun = false;
  ui.yourPart = false;
}

/** Take in whatever the user dropped: a datasheet, a device file, or their own measurements. */
export async function addPart(file: File): Promise<void> {
  const { state } = app;
  // Brought under a stage's "Try your own part", it is that stage's: it joins its ranking.
  const forStage = importFor();
  ui.reading = { name: file.name, at: startWaiting() };
  draw.panel(true);
  try {
    const outcome = await readPart(file);
    partsMoved();
    ui.reading = { name: file.name, outcome };
    app.setup = await api.setup();
    if (res.suggestion?.id === outcome.device.id) res.suggestion = null;
    if (ui.review?.id === outcome.device.id) {
      ui.review = null;
      void openReview(outcome.device.id);
    }
    if (forStage) {
      joinStage(forStage, outcome.device.id);
    } else {
      // On the first step the part just brought is the part under test, in place of a made-up
      // one. Added on the results, it stands beside whatever is there, to be compared with it.
      takeIn(outcome.device.id, !(state.step === RESULTS || state.reached > DEVICE));
      void suggestFor();
      schedule();
    }
    if (!api.keeps()) ui.unsaved = true;
  } catch (e) {
    const fix =
      api.mode() === "server" ? "check the terminal that runs motionsim serve" : "check the file and try again";
    ui.reading = {
      name: file.name,
      refused: refusalOf(e, (message) => new Refused(message, fix, "")),
    };
  }
  leaveFirstVisit();
  draw.panel(true);
  draw.rail();
  draw.stage();
  // What was added is said where the keyboard now is: the place it was dropped on lets go.
  if (ui.reading?.outcome) document.querySelector<HTMLElement>("#panel .read-result")?.focus({ preventScroll: true });
}
