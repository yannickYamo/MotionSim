// The Supply block of the design: its closed row (what is proposed, its state with why, what it
// takes from the other blocks and gives them) and its door, which opens on the control supplies
// first, then the source (a battery, or the mains and its front end) and the DC link below it.

import { choicesKey, kept, pathNow } from "../actions/path";
import { Refused } from "../api";
import type { PathAnswer, PathPiece, PathStage } from "../api";
import { sentence } from "../format";
import { ui } from "../store";
import { linkParts } from "./path";
import { movedLine } from "./supplies";
import { builtRows } from "./supplyparts";
import { supplyRails } from "./supplyrails";
import { ACCEPTS, actsDoor, dropFor } from "./blockacts";
import { readTable } from "./blockimport";
import { driveWhy } from "./whyfigures";

/** The blocks of the design, in their set order. */
export type BlockId = "budget" | "switch" | "motor" | "supply" | "controller" | "control";

/** A block's closed row on the design (see the design view). */
export interface BlockRow {
  said: string;
  tone?: "ok" | "caution" | "fail" | "undecided" | "";
  why?: string;
  takes: { from: BlockId; said: string }[];
  gives: { to: BlockId; said: string }[];
  own?: boolean;
}

/** The path as last worked out: the answer now, else the one kept beside a refusal or while the
 *  next is worked out. */
function answerNow(): PathAnswer | null {
  const a = pathNow()?.answer;
  return a && !(a instanceof Refused) ? a : kept.path;
}

const auxOf = (a: PathAnswer | null): PathStage | undefined => a?.stages.find((s) => s.id === "aux");

const watts = (w: number): string =>
  w >= 10 ? `${w.toFixed(0)} W` : w >= 1 ? `${w.toFixed(1)} W` : `${w.toFixed(2)} W`;
const amps = (a: number): string => (a < 1 ? `${(1e3 * a).toFixed(0)} mA` : `${a.toFixed(2)} A`);

const TONES = new Set(["ok", "caution", "fail", "undecided"]);

/** The worst check of the rails, said: why the block is where it is. */
function whyOf(rails: PathPiece[], level: string): string {
  if (level === "ok") return "Every rail holds.";
  const rank = ["ok", "undecided", "caution", "fail"];
  const worst = rails
    .flatMap((r) => r.checks.map((c) => ({ ...c, rail: r.name ?? "" })))
    .sort((x, y) => rank.indexOf(y.level) - rank.indexOf(x.level))[0];
  return worst ? `${worst.rail}: ${sentence(worst.message)}.` : "";
}

/** The rail that drives the gates, and the controller's: what the block gives the others. */
function railsGiving(rails: PathPiece[]): { gate?: PathPiece; logic?: PathPiece } {
  const gate = rails.find((r) => r.kind !== "bootstrap" && r.kind !== "isolated" && r.feeds?.includes("gate drivers"));
  return { gate, logic: rails.find((r) => r.id === "rail_33") };
}

/** What the block takes from the others and gives them, each with its figure. */
function links(aux: PathStage, rails: PathPiece[]): Pick<BlockRow, "takes" | "gives"> {
  const { gate, logic } = railsGiving(rails);
  const takes: BlockRow["takes"] = [];
  const gives: BlockRow["gives"] = [];
  if (aux.drawn !== undefined) takes.push({ from: "budget", said: `${watts(aux.drawn)} from the bus` });
  if (gate) {
    takes.push({ from: "switch", said: `its gates at ${gate.v_out ?? ""} V` });
    gives.push({ to: "switch", said: `${gate.v_out ?? ""} V gate drive` });
  }
  if (logic?.v_out) {
    takes.push({ from: "controller", said: `${amps(logic.i_out ?? 0)} at ${logic.v_out} V` });
    gives.unshift({ to: "controller", said: `${logic.v_out} V` });
  }
  return { takes, gives };
}

const tone = (level: string | undefined): BlockRow["tone"] =>
  level && TONES.has(level) ? (level as BlockRow["tone"]) : "";

/** Before the design is worked out, the links it will have, their figures to come: the row holds
 *  its room, so nothing under it moves when they come. */
const HELD: Pick<BlockRow, "takes" | "gives"> = {
  takes: [
    { from: "budget", said: "… from the bus" },
    { from: "switch", said: "its gates at … V" },
    { from: "controller", said: "… at … V" },
  ],
  gives: [
    { to: "controller", said: "… V" },
    { to: "switch", said: "… V gate drive" },
  ],
};

/** The Supply block, closed: its proposal in a few words, its state with why, and what it takes
 *  from the other blocks and gives them, each with its figure. */
export function supplyRow(): BlockRow {
  const aux = auxOf(answerNow());
  const rails = aux?.rails ?? [];
  if (!aux || !rails.length) return { said: "Proposed once the design is worked out", tone: "", why: "", ...HELD };
  const high = aux.gate === "isolated" ? "an isolated bias for each high side" : "bootstrapped high sides";
  const first = rails[0];
  const parts = rails.filter((r) => !!r.stage).length;
  const chosen = parts ? `, ${parts === 1 ? "one rail" : `${parts} rails`} from parts you chose` : "";
  const said = `${first.own ? "Your supply" : (first.name ?? "")}, ${high}${chosen}`;
  const level = tone(aux.level);
  return {
    said,
    tone: level,
    why: whyOf(rails, level ?? ""),
    ...links(aux, rails),
    own: rails.some((r) => !!r.own || !!r.stage),
  };
}

/** What the last choice or entry moved, while the design still stands as it left it. */
function movedNow(a: PathAnswer | null): string {
  const m = ui.moved;
  return a && m && m.now === choicesKey() ? movedLine(m.what, m.before, a) : "";
}

/** The DC link: its parts and its capacitors, once the path is worked out. */
function linkPart(a: PathAnswer | null): string {
  const body = a ? linkParts(a) : `<p class="small quiet">Its parts are proposed once the design is worked out.</p>`;
  const head = `<h3 class="supply-head">The DC link</h3>`;
  return `<section class="supply-link" aria-label="The DC link">${head}${body}</section>`;
}

/** The Supply block's door: what it is and why, then the three actions. */
export function supplyDoor(): string {
  const row = supplyRow();
  const ours = {
    what: row.said || "The supplies proposed for this design",
    why: "The control supplies off the bus: the gates' rail, the logic's, and how the high sides are driven.",
    soWhat: driveWhy("supply", answerNow()),
  };
  const said = {
    modify: "Compare each rail's circuits, then set its figures; the DC link's parts under them.",
    import: ACCEPTS.supply.said,
  };
  const built = builtRows(auxOf(answerNow())?.rails ?? []);
  return actsDoor("supply", ours, said, { keep: built, import: dropFor("supply", readTable("supply")) });
}

/** Modify's panel: the control supplies first, each rail proposed with its reason and open to its
 *  ways; then the DC link below it. A change re-solves and says what moved, with Undo. */
export function supplyModify(): string {
  const a = answerNow();
  const rails =
    supplyRails(auxOf(a)) ||
    `<p class="small quiet">The control supplies are proposed once the design is worked out.</p>`;
  return (
    `<div class="supply-door" data-supply-door>` +
    `<section class="supply-control" aria-label="Control supplies"><h3 class="supply-head">Control supplies</h3>` +
    `${rails}${movedNow(a)}</section>${linkPart(a)}</div>`
  );
}
