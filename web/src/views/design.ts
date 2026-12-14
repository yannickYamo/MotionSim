// The design: the board view that replaced the power path (finding 10). Six blocks in the order an
// engineer decides them, one door each, the product drawn beside them: the block opened lights its
// part on the model. Every block takes from the others and gives to them, said in words with
// figures; a change anywhere is worked out again around it, says what moved with Undo, and each
// block it moved pulses once. One press at the foot: "See the answer".

import "./design.css";
import { goTo } from "../actions";
import { Refused } from "../api";
import type { PathAnswer } from "../api";
import { escape, sentence } from "../format";
import { kept, pathNow } from "../actions/path";
import { fromRail } from "../control/entry";
import { DESIGN } from "../steps";
import { app, designNow, draw, underTest } from "../store";
import { unitOn } from "../unit/journey";
import { waiting } from "./html";
import { pathRefusalSaid } from "./pathanswer";
import { named, under } from "./path";
import { nextButton } from "./rail";
import { BLOCK_NAMES, blockItem, driveBlocks, rowKey } from "./blocks";
import type { BlockId, BlockRow, DriveBlock } from "./blocks";
import {
  budgetDoor,
  budgetModify,
  budgetRow,
  controlDoor,
  controlRow,
  motorDoor,
  motorRow,
  switchDoor,
  switchRow,
} from "./blockdoors";
import { controllerDoor, controllerRow } from "./controller";
import { supplyDoor, supplyRow } from "./supplyblock";
import { frontEndDoor, frontEndModify, frontEndRow } from "./frontblock";
import { modifyOnStep, modifying, settleImport } from "../actions/blockacts";
import { modifyHead } from "./modifyhead";
import { markLine, markMade, marks, rowWord } from "./blockacts";
import { consequences, settled, snapOf } from "./consequences";
import { supplyModify } from "./supplyblock";
import { controllerModify } from "./controller";
import { unitBlocks, unitRows } from "./unitblocks";
import { unitDoor, unitModify } from "./unitdoors";
import { focusBlock as lightBlock, hotLink, showLinks } from "../model/view";
import type { Chip } from "../model/links3";
import { refreshJourneyLine } from "./journeyline";

/** The block whose door is open: one at a time, any order. "" for none. */
export const board = { open: "" as BlockId | "" };

/** The blocks this design has: a unit has no motor; a drive has a front end on the mains alone. */
export const blocksNow = (): BlockId[] => (unitOn() ? unitBlocks() : driveBlocks(app.state.supply === "mains"));

function driveRows(a: PathAnswer | null): Record<DriveBlock, BlockRow> {
  return {
    budget: budgetRow(a),
    front_end: frontEndRow(a),
    switch: switchRow(a),
    motor: motorRow(a),
    supply: supplyRow(),
    controller: controllerRow(),
    control: controlRow(!!a),
  };
}

export const rowsNow = (a: PathAnswer | null): Partial<Record<BlockId, BlockRow>> =>
  unitOn() ? unitRows() : driveRows(a);

function doorOf(id: BlockId, a: PathAnswer | null): string {
  if (unitOn()) return unitDoor(id);
  if (id === "budget") return budgetDoor(a);
  if (id === "front_end") return frontEndDoor(a);
  if (id === "switch") return switchDoor(a);
  if (id === "motor") return motorDoor(a);
  if (id === "supply") return supplyDoor();
  if (id === "controller") return controllerDoor();
  return controlDoor(a);
}

/** What the design is made of, to tell a change from an answer landing. */
const inputsKey = (): string => {
  if (unitOn()) return JSON.stringify(app.state.unit);
  const { link, railWays, rails, supply, conditions } = app.state;
  const design = JSON.parse(designNow()) as { conditions: Record<string, unknown> };
  // On the mains the link's voltage is the front end's answer, not an input: its landing moves nothing.
  if (supply === "mains" && !conditions.link_own) design.conditions.v_dc = "";
  // The circuit the front end answered with is its answer too; the one the user chose is the input.
  design.conditions.fe_used = "";
  return `${JSON.stringify(design)}|${underTest()}|${JSON.stringify({ link, railWays, rails })}`;
};

/** Each block's row as last drawn settled, the inputs it was drawn for, and the blocks the last
 *  change moved: these pulse once, and say "moved". */
const seen = new Map<BlockId, string>();
let settledOn = "";
let moved = new Set<BlockId>();
/** What each block takes, chip by chip, as last settled; the chips the last change gave anew. */
const chipSeen = new Map<string, string>();
let fresh = new Set<string>();
/** A chip given a new figure stays lit through the redraws of its highlight's own time. */
let freshAt = 0;
const FRESH_MS = 1500;

/** Once the design is worked out again for new inputs, the blocks whose row moved. An answer
 *  landing for the same inputs moves nothing. */
function markMoved(rows: Partial<Record<BlockId, BlockRow>>, settled: boolean): void {
  if (!settled) return;
  const inputs = inputsKey();
  const ids = Object.keys(rows) as BlockId[];
  const chips = ids.flatMap((id) => rows[id]!.takes.map((t) => [`${id}<${t.from}`, t.said] as const));
  if (settledOn && inputs !== settledOn) {
    moved = new Set(ids.filter((id) => seen.has(id) && seen.get(id) !== rowKey(rows[id]!)));
    fresh = new Set(chips.filter(([k, v]) => chipSeen.has(k) && chipSeen.get(k) !== v).map(([k]) => k));
    freshAt = Date.now();
  } else if (inputs === settledOn && Date.now() - freshAt > FRESH_MS) fresh = new Set();
  settledOn = inputs;
  for (const id of ids) seen.set(id, rowKey(rows[id]!));
  for (const [k, v] of chips) chipSeen.set(k, v);
}

/** The blocks the last change moved: for a test, and for the model. */
export const movedBlocks = (): BlockId[] => [...moved];

/** The path as it can be drawn now: its answer, the last one beside a refusal, and what to say. */
function pathOf(): { a: PathAnswer | null; said: string; asking: boolean } {
  if (unitOn()) return { a: null, said: "", asking: false };
  const view = pathNow();
  if (!view) return { a: null, said: "", asking: false };
  const missed = view.fault
    ? `<p class="quiet small path-fault" role="status">Not worked out: ${escape(sentence(view.fault))}. ` +
      "Asked again on the next change.</p>"
    : "";
  if (view.answer instanceof Refused) {
    // With no design before the refusal, the one part it names is drawn with its figures open.
    const part = kept.path ? "" : named(view.answer);
    return { a: kept.path, said: pathRefusalSaid(view.answer) + part, asking: view.asking };
  }
  return { a: view.answer, said: missed, asking: view.asking };
}

/** The design worked out as the board stands, for the figures under the drawing. */
export const boardAnswer = (): PathAnswer | null => pathOf().a;

/** The board view's panel. */
/** Modify's panel shown in the design's place, for a block with no step of its own. */
function modifyBody(id: BlockId, a: PathAnswer | null): string {
  if (unitOn()) return unitModify(id);
  if (id === "controller") return controllerModify();
  if (id === "budget") return budgetModify(a);
  if (id === "front_end") return frontEndModify();
  if (id === "supply") return supplyModify();
  return "";
}

/** Modify in the design's place: the header, the block's panel, a refusal where there is one, and
 *  while a change is worked out the panel says so. */
function modifyPanel(m: BlockId): string {
  document.body.dataset.block = m;
  // A refusal is said where the change is made, with the part it names drawn open.
  const { a, asking, said } = pathOf();
  const busy = asking ? ` is-stale" aria-busy="true` : "";
  const note = asking ? waiting("Working out") : "";
  return `${modifyHead()}<section class="modify-body${busy}">${said}${modifyBody(m, a)}${note}</section>`;
}

export function designPanel(): string {
  settleImport();
  const m = modifying.block;
  if (m && (unitOn() || !["switch", "motor"].includes(m))) return modifyPanel(m);
  // Left for the design by another way than Done: the block's panel is closed, its changes kept.
  if (m) {
    markMade(m, "modified");
    modifying.block = "";
  }
  const { a, said, asking } = pathOf();
  const rows = rowsNow(a);
  markMoved(rows, !asking);
  const ids = blocksNow();
  const open = ids.includes(board.open as BlockId) ? board.open : "";
  document.body.dataset.block = open;
  const lit = (id: BlockId) => rows[id]!.takes.filter((t) => fresh.has(`${id}<${t.from}`)).map((t) => t.from);
  const snap = snapOf(rows, a);
  if (!asking) settled.snap = snap;
  // Under a block changed from ours: what it was made with, and what that moved downstream.
  const markOf = (id: BlockId) =>
    markLine(id) + consequences(id, marks[id]?.before, snap, asking, ids.includes("control"));
  const items = ids
    .map((id) =>
      blockItem(
        id,
        { ...rows[id]!, word: rowWord(id, rows[id]!.own) || rows[id]!.word },
        open === id ? doorOf(id, a) : null,
        moved.has(id),
        markOf(id),
        lit(id),
      ),
    )
    .join("");
  // The heading alone: the blocks say what they are, and the footer is the one way on (D402).
  const head = `<h2 tabindex="-1">The design</h2>`;
  const note = asking ? waiting("Working out") : "";
  const busy = asking ? ' aria-busy="true"' : "";
  const list = `<ol class="path-line is-doors blocks" aria-label="The design, block by block">${items}</ol>`;
  // What the last change moved is said in the door it was made in, or under the blocks.
  const none = !unitOn() && !app.state.devices.length;
  const after = a
    ? // The DC link's reason is said in the supply's block, which holds the link.
      under(a, !open, false, false)
    : none
      ? `<p class="path-why">The DC link's parts are proposed once there is a part for the power switch.</p>`
      : "";
  const cls = `power-path board-view${asking && a ? " is-stale" : ""}`;
  const section = `<section class="${cls}"${busy}>${list}${said}${after}${note}</section>`;
  // The system's figures under the drawing follow the design as it is worked out.
  queueMicrotask(refreshJourneyLine);
  return `${head}${section}${nextButton(DESIGN)}`;
}

const blockOf = (el: Element | null): BlockId | null =>
  ((el?.closest?.("[data-block]") as HTMLElement | null)?.dataset.block as BlockId | undefined) ?? null;

/** A chip of an open door's In or Out, as the drawing keys its link. */
function chipOf(el: Element | null): string | null {
  const chip = el?.closest?.<HTMLElement>(".block-flow [data-block-go]");
  const id = blockOf(chip ?? null);
  if (!chip || !id) return null;
  return `${id}:${chip.closest(".is-gives") ? "out" : "in"}:${chip.dataset.blockGo}`;
}

/** The keyboard on a block lights its part on the drawing; on a takes or gives chip, its link
 *  too. Off the rows, the block open. */
export function blockFocus(e: Event): void {
  if (app.state.step !== DESIGN || unitOn()) return;
  const el = e.target as HTMLElement | null;
  // Only a block of the panel lights its part: focus moved onto the drawing's own doors (which
  // the drawing puts back after it is drawn again) is the drawing's, or each would draw the next.
  if (el?.closest?.("#model")) return;
  const id = blockOf(el);
  // A closed row the keyboard is on lights its part; the camera stays with the open door.
  lightBlock(id ?? ((board.open as BlockId) || null), !id || id === board.open);
  hotLink(chipOf(el));
}

/** A pointer over a takes or gives chip lights its link on the drawing; off the chips, none. */
export function chipHover(e: Event): void {
  if (app.state.step !== DESIGN) return;
  hotLink(chipOf(e.target as HTMLElement | null));
}

/** A link of the drawing under the pointer lights its chip in the door (null: none). */
export function lightChip(key: string | null): void {
  for (const c of document.querySelectorAll("#panel .block-go.is-linked")) c.classList.remove("is-linked");
  if (!key) return;
  const [id, way, other] = key.split(":");
  const part = way === "out" ? ".is-gives" : ":not(.is-gives)";
  document
    .querySelector(`#panel li[data-block="${id}"] .block-flow-part${part} [data-block-go="${other}"]`)
    ?.classList.add("is-linked");
}

/** The open door's In and Out chips, to be drawn as links. */
function chipsOf(id: BlockId): Chip[] {
  const row = rowsNow(boardAnswer())[id];
  if (!row) return [];
  return [
    ...row.takes.map((t): Chip => ({ block: id, other: t.from, way: "in", said: t.said })),
    ...row.gives.map((g): Chip => ({ block: id, other: g.to, way: "out", said: g.said })),
  ];
}

/** The block open lit on the drawing on the design, with its door's links; nothing lit on the
 *  other steps. */
export function lightOpen(): void {
  // On the design with no block open nothing is lit: the whole product at its full weight.
  // Under Modify on the block's own step, that block stays lit.
  const design = app.state.step === DESIGN && !modifyOnStep();
  // A unit's design is led by its circuit, which lights the open block itself: its picture, on
  // the other steps, lights nothing and draws no links.
  if (unitOn()) {
    lightBlock(null);
    return showLinks([]);
  }
  const on = modifyOnStep() ? (modifying.block as BlockId) : design ? (board.open as BlockId) || null : null;
  lightBlock(on);
  const open = design && blocksNow().includes(board.open as BlockId) ? (board.open as BlockId) : null;
  showLinks(open ? chipsOf(open) : []);
}

/** The design walked in the engineer's order: entered from what it must do, its
 *  first block stands open, the power stage first. */
export function walkIn(): void {
  board.open = blocksNow()[0] ?? "";
}

/** The press on a block's row: its door opens under it, or shuts where it was open. */
export function blockPress(el: HTMLElement): void {
  const id = el.dataset.blockDoor as BlockId;
  board.open = board.open === id ? "" : id;
  draw.panel(true);
  draw.stage();
  const press = document.querySelector<HTMLElement>(`#panel [data-block="${id}"] .block-press`);
  press?.focus({ preventScroll: true });
  if (board.open !== id) return;
  // A door opened low on the board comes into sight whole, its reason and its actions with it;
  // one taller than the panel from its head down.
  document.querySelector(`#panel [data-block="${id}"]`)?.scrollIntoView?.({ block: "nearest" });
  press?.scrollIntoView?.({ block: "nearest" });
}

/** Open a block's door from anywhere on the page (a takes/gives press, the model's "Set it up", a
 *  finding): the design's step with that door open and in sight, lit on the model. */
export function openBlock(id: BlockId): void {
  board.open = id;
  if (app.state.step !== DESIGN) goTo(DESIGN);
  else {
    draw.panel(true);
    draw.stage();
  }
  focusBlock(id);
}

/** A door opened at its part on the drawing: the panel shows the same block, open and in sight,
 *  while the keyboard stays on the drawing. Off the design the panel is another step's: left be. */
export function followBlock(id: BlockId): void {
  if (app.state.step !== DESIGN || !blocksNow().includes(id)) return;
  if (board.open !== id) {
    board.open = id;
    draw.panel(true);
  }
  document.querySelector<HTMLElement>(`#panel [data-block="${id}"]`)?.scrollIntoView?.({ block: "nearest" });
}

function focusBlock(id: BlockId): void {
  const press = document.querySelector<HTMLElement>(`#panel [data-block="${id}"] .block-press`);
  press?.focus({ preventScroll: true });
  press?.scrollIntoView?.({ block: "nearest" });
}

/** A takes/gives press: the other block's door. */
export const blockGo = (el: HTMLElement): void => openBlock(el.dataset.blockGo as BlockId);

/** The control block's door leads on to the lab: kept here for the model's "Set it up". */
export const openLab = fromRail;

/** A block's name, for the model's strip and card. */
export const blockName = (id: string): string => BLOCK_NAMES[id as BlockId] ?? id;
