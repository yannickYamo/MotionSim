// The presses of a block's three actions: Keep ours, Modify (the block's full panel under one
// header, Done its one way out) and Import (a file read, shown, then used); Back to ours from the
// row; and a file dropped in a door, marked as the block's once it has changed it.

import { goTo } from "../actions";
import { schedule } from "../engine";
import { save } from "../state";
import { DESIGN, DEVICE, MOTOR } from "../steps";
import { app, draw, ui } from "../store";
import { unitOn } from "../unit/journey";
import { fromRail } from "../control/entry";
import type { BlockId } from "../views/blocks";
import { actNow, backToOurs, holdOurs, madeSince, markMade } from "../views/blockacts";
import type { Act } from "../views/blockacts";
import { figuresRead, takeFile, useRead, imported } from "../views/blockimport";
import { board } from "../views/design";
import { toModifyTop } from "../views/modifyhead";
import { onParts } from "./supplyblock";

/** The block whose full panel is open under Modify's header, and where it is: a step of its own,
 *  or the design's panel in its place. "" when none. */
export const modifying = { block: "" as BlockId | "" };

/** Where each block's full panel is: its own step, else the design's panel shows it in place. The
 *  budget's is its own figures in place, never the load's step. */
const MODIFY_STEP: Partial<Record<BlockId, number>> = { switch: DEVICE, motor: MOTOR };

/** Modify is open on the block's own step: the step's panel is the block's, and the drawing beside
 *  it stays the design's (the product, the block lit, the design's figures), never the old step's. */
export const modifyOnStep = (): boolean => !!modifying.block && MODIFY_STEP[modifying.block] === app.state.step;

/** A file dropped in a block's door, waiting to be marked once it has changed the block. */
const pending: { block: BlockId | ""; file: string } = { block: "", file: "" };

function after(focus: string): void {
  ui.unsaved = !save(app.state);
  draw.panel(true);
  draw.stage();
  const to = document.querySelector<HTMLElement>(focus);
  to?.focus({ preventScroll: true });
  // Its ring is never left above the panel's top: brought into sight where it is out of it.
  to?.scrollIntoView?.({ block: "nearest" });
  schedule();
}

/** Modify or Import pressed in a block's door. */
function actPress(el: HTMLElement): void {
  const id = el.dataset.blockAct as BlockId;
  const act = el.dataset.act as Act;
  if (act === "modify") return openModify(id);
  actNow[id] = act === "import" && actNow[id] === "import" ? "keep" : act;
  after(`[data-block-act="${id}"][data-act="${act}"]`);
}

/** Modify: the block's full panel, filled with ours, under one header; the control's is the lab. */
export function openModify(id: BlockId): void {
  holdOurs(id);
  actNow[id] = "modify";
  if (id === "control") return fromRail();
  modifying.block = id;
  board.open = id;
  // A unit's blocks are modified in the design's place; a drive's switch and motor on
  // their own steps.
  const step = unitOn() ? undefined : MODIFY_STEP[id];
  if (step !== undefined) goTo(step);
  else if (app.state.step !== DESIGN) goTo(DESIGN);
  else draw.panel(true);
  draw.stage();
  toModifyTop();
  // The keyboard starts at the block's head, so Tab walks its rail, its figures, then Done.
  document.querySelector<HTMLElement>("#panel .modify-head")?.focus({ preventScroll: true });
}

/** Done: the changes are kept, the block said to be modified where they moved it, back on its door. */
function modifyDone(): void {
  const id = modifying.block;
  if (!id) return;
  markMade(id, "modified");
  modifying.block = "";
  board.open = id;
  if (app.state.step !== DESIGN) goTo(DESIGN);
  after(`#panel [data-block="${id}"] .block-press`);
}

/** Another block pressed on Modify's header: its full panel in turn, this one's changes kept. */
function modifyTo(el: HTMLElement): void {
  const id = modifying.block;
  if (id) markMade(id, "modified");
  openModify(el.dataset.modifyTo as BlockId);
}

/** Change, beside a rail on the Supply's door: its Modify, open on that rail's parts. */
function railParts(el: HTMLElement): void {
  const rail = el.dataset.supplyParts ?? "";
  onParts(rail);
  openModify("supply");
  const to = document.querySelector<HTMLElement>(`#panel [data-supply-way="parts"][data-rail-of="${rail}"]`);
  to?.focus({ preventScroll: true });
  // Its question in the middle of the panel: the rail above it, its builds under it.
  to?.closest("fieldset")?.scrollIntoView?.({ block: "center" });
}

/** Back to ours, from the row: the block as proposed. */
function oursPress(el: HTMLElement): void {
  const id = el.dataset.blockOurs as BlockId;
  if (!backToOurs(id)) return;
  after(`#panel [data-block="${id}"] .block-press`);
}

/** A motor or supplies file chosen in its door: read here, shown before it is used. */
export async function importFile(el: HTMLInputElement, file: File): Promise<void> {
  const block = el.dataset.blockImport as "motor" | "supply";
  el.value = "";
  await takeFile(block, file);
  draw.panel(true);
}

/** Use these: the figures read put in, the block said to be imported from its file. */
function importUse(el: HTMLElement): void {
  const block = el.dataset.blockImportUse as BlockId;
  const file = imported.file;
  const figures = figuresRead();
  holdOurs(block);
  if (!useRead()) return;
  markMade(block, "imported", file, figures);
  after(`#panel [data-block="${block}"] .block-press`);
}

/** A file dropped in a door that the page's own readers take (a part, a cycle, a datasheet). */
export function droppedIn(el: HTMLElement, file: File | undefined): void {
  const block = el.closest<HTMLElement>("[data-act-of]")?.dataset.actOf as BlockId | undefined;
  if (!block || !file) return;
  holdOurs(block);
  Object.assign(pending, { block, file: file.name });
}

/** Once the dropped file has changed its block, it is said to be imported from it. */
export function settleImport(): void {
  const id = pending.block;
  if (!id || !madeSince(id)) return;
  markMade(id, "imported", pending.file);
  Object.assign(pending, { block: "", file: "" });
}

export const ACT_PRESSES: [string, (el: HTMLElement) => void][] = [
  ["blockAct", actPress],
  ["blockOurs", oursPress],
  ["blockImportUse", importUse],
  ["modifyDone", modifyDone],
  ["modifyTo", modifyTo],
  ["supplyParts", railParts],
];
