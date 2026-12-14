// The doors into each part's set-up: from its block on the power path, or from anywhere on the
// page (the answer's model among them) by `openPart`. Any order: each opens that part's few
// inputs under its block; an entry there re-solves what depends on it, and one line says what
// moved, with Undo. The control's door is the control lab.

import { openModify } from "../actions/blockacts";
import { noteEntry } from "../actions/path";
import { fromRail } from "../control/entry";
import { app, draw, ui } from "../store";
import type { Entered } from "../store";
import { BLOCKS, UNIT_BLOCKS } from "./blocks";
import type { BlockId } from "./blocks";
import { openBlock } from "./design";

/** The parts a door can be opened on. */
export type PartId = "source" | "front_end" | "link" | "aux" | "inverter" | "motor" | "control";

/** The door open on the power path: the one pressed, else on the mains the front end's, where
 *  the path proposes the circuit first. "" for none. */
export function doorNow(): string {
  if (ui.linkOpen) return "link";
  if (ui.door !== null) return ui.door;
  return app.state.supply === "mains" ? "front_end" : "";
}

/** One door open at a time: the link's is its own flag, kept as it was. */
function setDoor(id: string): void {
  ui.linkOpen = id === "link";
  ui.door = id === "link" ? "" : id;
}

/** The press of a part's block, with the keyboard on it and in sight. */
function focusDoor(id: string): void {
  const press = document.querySelector<HTMLElement>(`#panel [data-path-stage="${id}"] .path-press`);
  if (!press) return void document.querySelector<HTMLElement>("#panel h2")?.focus();
  press.focus({ preventScroll: true });
  press.scrollIntoView?.({ block: "nearest" });
}

/** The design's block each part of the power path is set up in. */
export const BLOCK_OF: Record<PartId, BlockId> = {
  source: "supply",
  front_end: "front_end",
  link: "supply",
  aux: "supply",
  inverter: "switch",
  motor: "motor",
  control: "control",
};

// The drawing's "Set it up" opens the door of the part's block on the design: a drive's parts by
// BLOCK_OF, a unit's stages by the block each is.
const UNIT_BLOCK: Record<string, BlockId> = {
  solar: "solar",
  charger: "charger",
  boost: "dcdc",
  inverter: "inverter",
  pack: "battery",
  aux: "aux",
  control: "control",
};

/** The block a door of the drawing is set up in, or null where it has none (then no "Set it up"
 *  is offered: it never lands on the design with nothing open). */
export function blockOfModelDoor(id: string, unit: boolean): BlockId | null {
  if ((unit ? UNIT_BLOCKS : BLOCKS).includes(id as BlockId)) return id as BlockId;
  if (unit) return UNIT_BLOCK[id] ?? null;
  return (BLOCK_OF as Record<string, BlockId>)[id] ?? null;
}

/** Open a part's set-up from anywhere on the page (the model, a finding): the design's step with
 *  the door of the block it is set up in open, or a block's own door named. */
export function openPart(id: PartId | BlockId): void {
  const block = (BLOCK_OF as Record<string, BlockId>)[id] ?? (id as BlockId);
  setDoor(id === "link" || id === "front_end" ? id : "");
  // The DC link's parts are set up under the supply's Modify.
  if (id === "link") return openModify("supply");
  openBlock(block);
}

/** A block pressed on the line: its set-up opens under it, or shuts where it was open. */
export function doorPress(el: HTMLElement): void {
  const id = el.dataset.door ?? "";
  if (id === "control") return fromRail();
  setDoor(doorNow() === id ? "" : id);
  draw.panel(true);
  focusDoor(id);
}

/** The inputs as they stood when a box of a set-up was taken: what Undo puts back. */
let held: { bind: string; value: string; was: Entered } | null = null;

const snapshot = (): Entered => {
  const { conditions, motors, supply, supplyOwn, pointOf, motorOwn, kindPicked } = app.state;
  const { railWays, rails, railOwn } = app.state;
  return structuredClone({
    conditions,
    motors,
    supply,
    supplyOwn,
    pointOf,
    motorOwn,
    kindPicked,
    railWays,
    rails,
    railOwn,
  });
};

/** The value a box is bound to, as the state holds it. */
function valueAt(bind: string): string {
  let at: unknown = app.state;
  for (const k of bind.split(".")) at = (at as Record<string, unknown> | undefined)?.[k];
  return typeof at === "string" || typeof at === "number" || typeof at === "boolean" ? String(at) : "";
}

/** A box of a set-up taken (by the keyboard or a press): the inputs as they stand are kept. */
export function doorTaken(e: Event): void {
  const el = (e.target as HTMLElement).closest?.<HTMLInputElement>(".door-body [data-bind]");
  if (!el) return;
  const bind = el.dataset.bind!;
  if (held?.bind === bind && document.activeElement === el) return;
  held = { bind, value: valueAt(bind), was: snapshot() };
}

const text = (el: Element | null | undefined): string => el?.textContent?.trim() ?? "";

/** What an entry is said as: the box's name and the figure with its unit, or the choice taken. */
function entryWords(el: HTMLInputElement): string {
  const box = el.closest(".field, fieldset");
  if (el.type === "radio") return `${text(box?.querySelector("legend")) || "It"} as ${text(el.closest("label"))}`;
  const unit = text(box?.querySelector(".unit"));
  return `${text(box?.querySelector("label"))} at ${el.value.trim()}${unit ? ` ${unit}` : ""}`;
}

/** An entry made in a set-up: once it has changed the design, the line under the path says what
 *  moved, against the answer before it, with Undo putting the inputs back as they were. */
export function doorChanged(e: Event): void {
  const el = (e.target as HTMLElement).closest?.<HTMLInputElement>(".door-body [data-bind]");
  if (!el || !held || held.bind !== el.dataset.bind) return;
  const was = held;
  held = null;
  if (valueAt(was.bind) === was.value) return;
  noteEntry(entryWords(el), was.was);
  draw.panel(true);
}
