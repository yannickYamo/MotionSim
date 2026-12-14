// The design's blocks, in the order an engineer decides them: the power budget, the power switch,
// the motor, the supply, the controller and the control; a power product's are its own, in the
// order its power flows (its array, its battery, its stages, its bus, its outlets). Each is one row, closed: what is
// proposed, its state with why, and what it takes from the other blocks and gives them, said in
// words with figures, each a press that opens that block. Open, it is a door (7b's): proposed with
// ours with its reason (Keep ours), Modify and Import beside it (blockacts.ts).

import { escape } from "../format";
import { icon } from "../icons";
import { app } from "../store";
import { STATE_ICON } from "../verdictwords";
import { symbol } from "./pathline";

export type DriveBlock = "budget" | "front_end" | "switch" | "motor" | "supply" | "controller" | "control";
/** A power product's own blocks; its controller and its control are named as a drive's. */
export type UnitBlock = "solar" | "battery" | "charger" | "dcdc" | "bus" | "inverter" | "output" | "aux";
export type BlockId = DriveBlock | UnitBlock;

/** The closed row of a block: what the owner of each block gives the design view. */
export interface BlockRow {
  /** The proposal in a few words ("Made-up 600 V IGBT · 16 kHz"). */
  said: string;
  /** Its state, with why: never colour alone. */
  /** "soon": not judged yet by what decides it (the motion, a unit's answer); its word says what is
   *  known so far. "" holds the line blank while it is worked out; left out, the row has no state. */
  tone?: "ok" | "caution" | "fail" | "undecided" | "soon" | "";
  why?: string;
  /** Its state's word where it is not its tone's: a pass with a design action. */
  stateWord?: string;
  takes: { from: BlockId; said: string }[];
  gives: { to: BlockId; said: string }[];
  /** The user's figures or part: said "your figures, judged with our checks". */
  own?: boolean;
  /** The row's state word, where it is not ours: "modified" or "from your file" (blockacts.ts rowWord). */
  word?: string;
}

/** The blocks in their set order. The front end stands between the budget and the switch, on a
 *  drive fed from the mains only (driveBlocks). */
export const BLOCKS: DriveBlock[] = ["budget", "front_end", "switch", "motor", "supply", "controller", "control"];

/** A drive's blocks: the front end only where it is fed from the mains. */
export const driveBlocks = (mains: boolean): BlockId[] => BLOCKS.filter((b) => mains || b !== "front_end");

/** A power product's blocks in the order its power flows, the controller and the control last;
 *  which of them a product has is its file's (unitblocks.ts). */
export const UNIT_BLOCKS: BlockId[] = [
  "solar",
  "battery",
  "charger",
  "dcdc",
  "bus",
  "inverter",
  "output",
  "aux",
  "controller",
  "control",
];

export const BLOCK_NAMES: Record<BlockId, string> = {
  budget: "Power budget",
  front_end: "Front end",
  switch: "Power switch",
  motor: "Motor",
  supply: "Supply",
  controller: "Controller",
  control: "Control",
  solar: "Solar array",
  battery: "Battery",
  charger: "Chargers",
  dcdc: "DC/DC",
  bus: "DC bus",
  inverter: "AC inverter",
  output: "Filter and outlets",
  aux: "12 V side",
};

/** A block's name on this design: a product on the grid has no outlets of its own to name. */
export const nameOf = (id: BlockId): string =>
  id === "output" && app.state.unit?.grid ? "Filter, home and grid" : BLOCK_NAMES[id];

/** Each block's symbol, drawn as the plate draws: the budget a gauge, the controller a chip. */
const OWN_SYMBOL: Partial<Record<BlockId, string>> = {
  budget:
    '<svg class="path-symbol" viewBox="0 0 24 24" aria-hidden="true"><g fill="none" stroke="currentColor" ' +
    'stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M4 16a8 8 0 0 1 16 0"/>' +
    '<path d="M12 16l4-5M4 19h16"/></g></svg>',
  controller:
    '<svg class="path-symbol" viewBox="0 0 24 24" aria-hidden="true"><g fill="none" stroke="currentColor" ' +
    'stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><rect x="7" y="7" width="10" height="10" ' +
    'rx="1"/><path d="M10 7V4M14 7V4M10 20v-3M14 20v-3M7 10H4M7 14H4M20 10h-3M20 14h-3"/></g></svg>',
};
const PATH_SYMBOL: Partial<Record<BlockId, string>> = {
  front_end: "front_end",
  switch: "inverter",
  motor: "motor",
  supply: "aux",
  control: "control",
  solar: "solar",
  battery: "battery",
  charger: "charger",
  dcdc: "dcdc",
  inverter: "inverter",
  output: "outlet",
  aux: "aux",
};
export const blockSymbol = (id: BlockId): string => OWN_SYMBOL[id] ?? symbol(PATH_SYMBOL[id] ?? "link");

/** A press to a block's full set-up on its own panel, and back from there to the design. */
export const fullSetup = (step: number, words = "Its full set-up", fold = ""): string =>
  `<p class="door-more"><button type="button" class="link" data-step="${step}"` +
  `${fold ? ` data-open-fold="${fold}"` : ""}>${escape(words)}${icon("arrow-right")}</button></p>`;

const WORD: Record<string, string> = {
  ok: "Passes",
  caution: "Needs a change",
  fail: "Ruled out",
  undecided: "Undecided",
};

/** A block's state on its row: the word with its icon, and why. */
function stateSaid(row: BlockRow): string {
  const tone = row.tone;
  // A row nothing judges (a unit's control) has no state line at all.
  if (tone === undefined) return "";
  const said = row.stateWord ?? WORD[tone];
  // Being worked out: its line held in the same shape, so the rows under it never move when it comes.
  if (!tone || !said)
    return `<span class="door-state is-held" aria-hidden="true"><span class="door-word">&nbsp;</span></span>`;
  const mark = icon(STATE_ICON[tone]);
  // Undecided is the data's, never "not worked out yet" (D401): it says why, what would decide it.
  const why = row.why ? `<span class="door-why">${escape(row.why)}</span>` : "";
  const word = escape(said);
  return `<span class="door-state"><span class="door-word">${mark}${word}</span>${why}</span>`;
}

/** Each block's name on a closed row's chip, after the figure it takes or gives. */
const SHORT: Record<BlockId, string> = {
  budget: "budget",
  front_end: "front end",
  switch: "switch",
  motor: "motor",
  supply: "supply",
  controller: "controller",
  control: "control",
  solar: "solar",
  battery: "battery",
  charger: "chargers",
  dcdc: "DC/DC",
  bus: "bus",
  inverter: "inverter",
  output: "outlets",
  aux: "12 V",
};
/** A block's short name on this design: a product on the grid gives the grid, not outlets. */
const shortOf = (id: BlockId): string => (id === "output" && app.state.unit?.grid ? "grid" : SHORT[id]);

/** What a block takes and gives, on one line: "In 48 V, 33.1 A ← budget · Out 20 kHz → motor".
 *  Each chip opens the other block; its name is what it shows, the whole sentence on its title. */
export function flowOf(row: BlockRow, lit: BlockId[] = []): string {
  const go = (id: BlockId, said: string, way: "from" | "to") => {
    const long = `${said} ${way} the ${nameOf(id).toLowerCase()}`;
    return (
      `<button type="button" class="block-go${way === "from" && lit.includes(id) ? " is-fresh" : ""}" ` +
      `data-block-go="${id}" title="${escape(long)}">` +
      `${escape(said)} <span class="go-short">${way === "from" ? "←" : "→"} ${shortOf(id)}</span></button>`
    );
  };
  const takes = row.takes.map((t) => go(t.from, t.said, "from"));
  const gives = row.gives.map((g) => go(g.to, g.said, "to"));
  const part = (head: string, items: string[], cls = "") =>
    items.length
      ? `<span class="block-flow-part${cls}"><span class="block-flow-head">${head}</span>` +
        `<span class="block-flow-chips">${items.join("")}</span></span>`
      : "";
  // Every link is one block's give and another's take: closed, a row shows what it takes only,
  // so each link is said once down the board; open or focused, both.
  const both = part("In", takes) + part("Out", gives, " is-gives");
  return both ? `<p class="block-flow">${both}</p>` : "";
}

/** What a row is drawn from, to tell when a change moved it. */
export const rowKey = (row: BlockRow): string =>
  [row.said, row.tone ?? "", row.why ?? "", ...row.takes.map((t) => t.said), ...row.gives.map((g) => g.said)].join("|");

/** One block: its row (a press that opens its door), its flow, and its door when open. `moved`:
 *  a change just moved it, so it pulses once and says so. */
export function blockItem(
  id: BlockId,
  row: BlockRow,
  door: string | null,
  moved: boolean,
  mark = "",
  lit: BlockId[] = [],
): string {
  const open = door !== null;
  const name = nameOf(id);
  const own = row.word ? `<span class="block-own">${escape(row.word)}</span>` : "";
  // One line: a long part name ends in an ellipsis on the row, whole on its title and in Modify.
  const said = `<span class="path-class" title="${escape(row.said)}">${escape(row.said) || "&nbsp;"}</span>`;
  const go = `<span class="path-open">${open ? "Close" : "Open"}${icon("chevron-down")}</span>`;
  const word = moved ? `<span class="block-moved">moved</span>` : "";
  const press =
    `<button type="button" class="path-press block-press" data-block-door="${id}" aria-expanded="${open}"` +
    `${open ? ` aria-controls="block-${id}"` : ""}><span class="path-mark">${blockSymbol(id)}</span>` +
    `<span class="door-text"><span class="path-head"><span class="path-name">${escape(name)}</span>` +
    `${own}${word}</span>` +
    `${said}</span>${go}` +
    `${stateSaid(row)}</button>`;
  const body = open
    ? `<div class="door-body block-body" id="block-${id}" role="group" aria-label="${escape(name)}: how it is made">` +
      `${door}</div>`
    : "";
  const tone = row.tone ? ` tone-${row.tone}` : "";
  const cls = `path-stage door block${tone}${open ? " is-open" : ""}${moved ? " is-moved" : ""}`;
  // Closed, a door is its one row: what it takes and gives, and what it was made with, are said open.
  const inside = open ? `${flowOf(row, lit)}${mark}` : "";
  return `<li class="${cls}" data-block="${id}">${press}${inside}${body}</li>`;
}
