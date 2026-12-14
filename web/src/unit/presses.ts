// The unit's presses on the walk: its design taken, a finding's fix opened at its box, the
// answer asked again, the unit run through time, and its controllers exported as C.

import { goTo } from "../actions";
import { send } from "../api/transport";
import { DESIGN, REQUIREMENTS } from "../steps";
import { modifying } from "../actions/blockacts";
import { holdOurs, markMade } from "../views/blockacts";
import type { BlockId } from "../views/blocks";
import { board } from "../views/design";
import { app, draw, ui } from "../store";
import { sentence } from "../format";
import { at } from "../views/html";
import { stepOfBox } from "./answer";
import { bankTake } from "./bank";
import { takenName } from "./charts";
import { besideOf, judgedOf } from "./beside";
import { forgetUnit, held, setUnitField, takeUnit, unitAnswerNow } from "./journey";
import { save } from "../state";
import type { UnitBundle } from "./types";
import { exported } from "./views";

/** The unit's design taken from its application card: the walk goes on to its power path. */
export async function useUnit(): Promise<void> {
  await takeUnit();
  ui.firstRun = false;
  ui.yourPart = false;
  ui.firstPick = "";
  ui.tiles = false;
  goTo(REQUIREMENTS);
}

/** A finding's fix: the step its box is on, opened, with the keyboard on the box. Where the
 *  box is gone with its stage (the bus with no boost), the press that puts the stage back. */
export function toUnitBox(el: HTMLElement): void {
  const box = el.dataset.unitGo ?? "";
  const [section, key] = box.split(".");
  const step = stepOfBox(box);
  // On the design the boost's boxes are under the bus's Modify: what holds the bus, and at what.
  if (step === DESIGN) {
    board.open = "bus";
    holdOurs("bus");
    modifying.block = "bus";
  }
  goTo(step);
  const target =
    at<HTMLElement>(`#unit-${section}-${key}`) ??
    at<HTMLElement>(`input[name="${box}"]:checked`) ??
    at<HTMLElement>(`input[name="${section}"]:checked`) ??
    at<HTMLElement>("#panel h2");
  target?.focus({ preventScroll: false });
}

/** The boost switched at another frequency, from its point on the chart: the unit is worked out
 *  again, and what it moved is said with the way back. */
type Stage = "boost" | "inverter" | "charger" | "bus";
type Sections = Record<string, Record<string, unknown> | undefined>;

/** A choice from a stage's chart taken into the unit: each section it sets merged over the
 *  unit's, the sections as they were kept for the way back. */
function took(stage: Stage, what: string, take: Record<string, Record<string, unknown>>): void {
  const unit = app.state.unit as unknown as Sections | undefined;
  if (!unit) return;
  const sections: Record<string, unknown> = {};
  for (const [name, set] of Object.entries(take)) {
    sections[name] = unit[name] === undefined ? undefined : { ...unit[name] };
    unit[name] = { ...(unit[name] ?? {}), ...set };
  }
  ui.unitMoved = {
    what,
    now: JSON.stringify(unit),
    before: held.answer?.figures.efficiency ?? null,
    sections,
    stage,
  };
  ui.unsaved = !save(app.state);
  holdPanel();
  draw.panel(true);
}

/** A way taken, or put back, deep in the answer: the panel keeps the height the answer had
 *  until the new one lands (journey.ts landed), so nothing under it moves in view meanwhile. */
function holdPanel(): void {
  const panel = document.querySelector<HTMLElement>("#panel");
  if (panel) panel.style.minHeight = `${panel.offsetHeight}px`;
}

/** Another way of making a stage, pressed on its chart: what its point says taking it sets. */
export function setUnitTake(el: HTMLElement): void {
  const stage = el.dataset.takeOf as Exclude<Stage, "bus"> | undefined;
  const at = Number(el.dataset.unitTake);
  const point = stage ? besideOf(stage)?.[at] : undefined;
  if (!stage || !point?.take) return;
  const focused = document.activeElement === el;
  // A way offered with the bank that holds its bus is taken with it (D344).
  const fix = judgedOf(stage)?.[at]?.fix;
  const take = fix ? withFix(point.take, fix.take) : point.take;
  took(stage, fix ? `${takenName(stage, point)}, with ${fix.said}` : takenName(stage, point), take);
  // The pressed point is drawn anew: the keyboard goes on from Undo, beside what moved, once
  // the answer that draws it comes (landOnUndo).
  if (focused && ui.unitMoved) ui.unitMoved.focus = true;
  landOnUndo();
}

/** The bus capacitors that hold the stages on one bus, taken from beside that finding. */
export function takeBank(el: HTMLElement): void {
  const fix = bankTake();
  if (!fix) return;
  const focused = document.activeElement === el;
  took("bus", sentence(fix.said), fix.take);
  if (focused && ui.unitMoved) ui.unitMoved.focus = true;
  landOnUndo();
}

/** A way's take and its fix's, each section's figures together. */
const withFix = (take: Record<string, Record<string, unknown>>, more: Record<string, Record<string, unknown>>) =>
  Object.fromEntries(
    [...new Set([...Object.keys(take), ...Object.keys(more)])].map((k) => [k, { ...take[k], ...more[k] }]),
  );

/** Undo takes the focus the first time it is drawn after a keyboard press took a way. */
export function landOnUndo(): void {
  const undo = document.querySelector<HTMLElement>("#panel [data-unit-khz-undo]");
  // Under an answer kept stale while the new one is worked out, it waits to be drawn live.
  if (!undo || !ui.unitMoved?.focus || undo.closest("[inert]")) return;
  ui.unitMoved.focus = false;
  undo.focus({ preventScroll: true });
}

/** The choice taken from a chart put back as it was. */
export function undoUnitKhz(): void {
  const unit = app.state.unit as unknown as Sections | undefined;
  const m = ui.unitMoved;
  if (!unit || !m || m.now !== JSON.stringify(unit)) return;
  for (const [name, was] of Object.entries(m.sections)) {
    if (was === undefined) delete unit[name];
    else unit[name] = was as Record<string, unknown>;
  }
  ui.unitMoved = null;
  ui.unsaved = !save(app.state);
  holdPanel();
  draw.panel(true);
}

/** No answer came: ask again. */
export function retryUnit(): void {
  forgetUnit();
  unitAnswerNow();
  draw.panel(true);
}

/** The unit through time, drawn where the press was. */
export function unitTime(): void {
  const unit = app.state.unit;
  // The charts' code comes with the press: the page does not fetch it for a unit never run.
  if (unit) void import("./time").then((m) => m.throughTime(unit));
}

/** Each stage's controllers as C: a zip, saved, with the replay's word. */
export async function unitExport(el: HTMLElement): Promise<void> {
  const unit = app.state.unit;
  if (!unit) return;
  el.setAttribute("aria-busy", "true");
  el.setAttribute("disabled", "");
  exported.key = JSON.stringify(unit);
  try {
    const made = await send<UnitBundle>("/api/unit/export_c", unit);
    const bytes = Uint8Array.from(atob(made.bundle.base64), (c) => c.charCodeAt(0));
    const link = Object.assign(document.createElement("a"), {
      href: URL.createObjectURL(new Blob([bytes], { type: "application/zip" })),
      download: made.bundle.name,
    });
    link.click();
    URL.revokeObjectURL(link.href);
    exported.said = `Saved ${made.bundle.name}: ${made.files.length} files. ${made.replay.said ?? ""}`;
  } catch (err) {
    exported.said = `Not exported: ${err instanceof Error ? err.message : String(err)}`;
  } finally {
    el.removeAttribute("aria-busy");
    el.removeAttribute("disabled");
    const said = at("#unit-exported");
    if (said && exported.key === JSON.stringify(app.state.unit)) said.textContent = exported.said;
  }
}

/** A kind chosen in a block's open door (its cells, its modules): the block is marked as changed
 *  from ours, with the way back; under Modify the mark is Modify's own. */
export function unitChosen(el: HTMLInputElement): void {
  const id = el.closest<HTMLElement>("#panel [data-block]")?.dataset.block as BlockId | undefined;
  if (!id || modifying.block) return setUnitField(el);
  holdOurs(id);
  setUnitField(el);
  markMade(id, "modified");
  draw.panel(true);
}
